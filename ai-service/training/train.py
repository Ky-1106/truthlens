"""Train the hybrid EfficientNet-B0 + ViT-B/16 classifier, calibrate it, and evaluate it.

Two-stage transfer learning (PRD section 7.2):
  1. ``head``    : backbones frozen, train projections + MLP head.
  2. ``partial`` : unfreeze the last EfficientNet blocks and last 2 ViT blocks, lower learning rate.
The best checkpoint (by validation ROC-AUC) is kept. Calibration (temperature + thresholds) is fitted
on the VALIDATION split only; the TEST split is touched once, at the end, for the report.

Usage:
    python -m training.train --frames-csv crops/celebdf_v2/frames.csv --out-dir models \
        --epochs-head 3 --epochs-partial 5 --batch-size 16 --accum 2
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import timm
import torch
from sklearn.metrics import roc_auc_score
from torch import nn
from torch.utils.data import DataLoader

from app.models.calibration import fit_calibration
from app.models.hybrid import HybridDeepfakeNet
from app.models.hybrid_model import CALIBRATION_NAME, CHECKPOINT_NAME
from app.models.precision import use_fp16
from training.data import FrameDataset, balanced_sampler, read_rows
from training.evaluate import collect_logits, evaluate_rows
from training.sbi import SBIDataset, sbi_sampler


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def val_metrics(net, rows, device, amp: bool = False) -> tuple[float, float, np.ndarray]:
    logits = collect_logits(net, rows, device, amp=amp)
    labels = np.array([int(r["label"]) for r in rows])
    loss = float(nn.functional.binary_cross_entropy_with_logits(
        torch.tensor(logits), torch.tensor(labels, dtype=torch.float32)))
    auc = float(roc_auc_score(labels, logits)) if len(np.unique(labels)) == 2 else float("nan")
    return auc, loss, logits


def run_stage(net, stage, epochs, lr_head, lr_backbone, train_rows, val_rows, device, args, state, log):
    net.set_stage(stage)
    groups = [{"params": net.head_parameters(), "lr": lr_head}]
    backbone = net.backbone_parameters()
    if backbone:
        groups.append({"params": backbone, "lr": lr_backbone})
    opt = torch.optim.AdamW(groups, weight_decay=args.weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(epochs, 1))
    scaler = torch.amp.GradScaler("cuda", enabled=state["amp"])
    loss_fn = nn.BCEWithLogitsLoss()
    if getattr(args, "sbi", False):  # self-blended images + stronger degradation (training/sbi.py)
        dataset = SBIDataset(train_rows)
        sampler = sbi_sampler(dataset.rows, args.samples_per_epoch)
    else:
        dataset = FrameDataset(train_rows, train=True)
        sampler = balanced_sampler(train_rows, args.samples_per_epoch)
    loader = DataLoader(dataset, batch_size=args.batch_size, sampler=sampler, num_workers=args.workers,
                        drop_last=True, persistent_workers=args.workers > 0)
    stale = 0
    for epoch in range(1, epochs + 1):
        net.train()
        t0, total, steps = time.time(), 0.0, 0
        opt.zero_grad(set_to_none=True)
        for step, (x, y, _) in enumerate(loader, 1):
            if args.max_steps and step > args.max_steps:
                break
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast(device_type=device.type, enabled=state["amp"]):
                loss = loss_fn(net(x).float(), y) / args.accum
            scaler.scale(loss).backward()
            if step % args.accum == 0:
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
            total += loss.item() * args.accum
            steps += 1
        sched.step()

        auc, vloss, _ = val_metrics(net, val_rows, device, state["amp"])
        entry = {"stage": stage, "epoch": epoch, "train_loss": total / max(steps, 1), "val_auc": auc,
                 "val_loss": vloss, "seconds": round(time.time() - t0, 1)}
        log(entry)
        score = auc if not np.isnan(auc) else -vloss
        if score > state["best"]:
            state.update(best=score, stage=stage, epoch=epoch, val_auc=auc)
            save_checkpoint(net, args, state)
            stale = 0
        else:
            stale += 1
            if stale >= args.patience:
                log({"event": "early_stop", "stage": stage, "epoch": epoch})
                break


def save_checkpoint(net, args, state) -> None:
    meta = {
        "arch": {"cnn": "efficientnet_b0", "vit": "vit_base_patch16_224", "fusion": "proj512+concat+mlp"},
        "stage": state["stage"], "epoch": state["epoch"], "val_auc": state["val_auc"],
        "preprocessing_version": state["preprocessing_version"],
        "manifest_sha256": state["manifest_sha256"], "dataset": args.dataset_name, "seed": args.seed,
        # str(): torch.__version__ is a TorchVersion object, which weights_only loading rejects.
        "torch": str(torch.__version__), "timm": str(timm.__version__),
        "created": datetime.now(timezone.utc).isoformat(), "synthetic": bool(args.synthetic), "trial": bool(args.trial),
        "config": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": net.state_dict(), "metadata": meta}, args.out_dir / CHECKPOINT_NAME)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-csv", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=Path("models"))
    ap.add_argument("--dataset-name", default="celebdf-v2")
    ap.add_argument("--epochs-head", type=int, default=3)
    ap.add_argument("--epochs-partial", type=int, default=5)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--accum", type=int, default=2, help="gradient accumulation steps")
    ap.add_argument("--lr-head", type=float, default=5e-4)
    ap.add_argument("--lr-backbone", type=float, default=2e-5)
    ap.add_argument("--weight-decay", type=float, default=1e-2)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--samples-per-epoch", type=int, default=0, help="frames drawn per epoch (0 = all)")
    ap.add_argument("--precision", default="auto", choices=["auto", "fp16", "fp32"])
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--sbi", action="store_true", help="add self-blended fakes and stronger degradation to training")
    ap.add_argument("--max-steps", type=int, default=0, help="limit steps per epoch (smoke tests)")
    ap.add_argument("--no-pretrained", action="store_true", help="random init (offline smoke tests only)")
    ap.add_argument("--synthetic", action="store_true", help="mark outputs as synthetic smoke-test data")
    ap.add_argument("--trial", action="store_true", help="truncated timing run: reports are marked not claimable")
    args = ap.parse_args()

    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_rows = read_rows(args.frames_csv, "train")
    val_rows = read_rows(args.frames_csv, "val")
    test_rows = read_rows(args.frames_csv, "test")
    if not train_rows or not val_rows:
        raise SystemExit("frames.csv needs non-empty train and val splits")

    summary_path = args.frames_csv.parent / "extract_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    amp = use_fp16(device, args.precision)
    state = {"amp": amp, "best": -1e9, "stage": "", "epoch": 0, "val_auc": float("nan"),
             "preprocessing_version": summary.get("preprocessing_version", "unknown"),
             "manifest_sha256": summary.get("manifest_sha256", "unknown")}

    args.out_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(args.out_dir / "train_log.jsonl", "a", encoding="utf-8")

    def log(entry: dict) -> None:
        print(json.dumps(entry), flush=True)
        log_file.write(json.dumps(entry) + "\n")
        log_file.flush()

    log({"event": "start", "device": str(device), "fp16": amp, "train_frames": len(train_rows), "val_frames": len(val_rows),
         "test_frames": len(test_rows), "synthetic": args.synthetic})
    net = HybridDeepfakeNet(pretrained=not args.no_pretrained).to(device)

    run_stage(net, "head", args.epochs_head, args.lr_head, 0.0, train_rows, val_rows, device, args, state, log)
    run_stage(net, "partial", args.epochs_partial, args.lr_head / 5, args.lr_backbone, train_rows, val_rows,
              device, args, state, log)

    # Reload the best checkpoint, calibrate on VALIDATION data, evaluate once on TEST.
    best = torch.load(args.out_dir / CHECKPOINT_NAME, map_location="cpu", weights_only=True)
    net.load_state_dict(best["state_dict"])
    net.to(device).eval()
    _, _, val_logits = val_metrics(net, val_rows, device, amp)
    val_labels = np.array([int(r["label"]) for r in val_rows])
    calibration = fit_calibration(val_logits, val_labels)
    calibration.save(args.out_dir / CALIBRATION_NAME)
    log({"event": "calibration", **json.loads((args.out_dir / CALIBRATION_NAME).read_text())})

    if test_rows:
        report = evaluate_rows(net, test_rows, device, calibration.temperature, calibration.t_low,
                               calibration.t_high, f"{args.dataset_name}-test", args.synthetic, args.trial, amp)
        report["best_epoch"] = {"stage": state["stage"], "epoch": state["epoch"], "val_auc": state["val_auc"]}
        (args.out_dir / "test_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        log({"event": "test_report_written", "claim_allowed": report["claim_allowed"]})
    log_file.close()


if __name__ == "__main__":
    main()
