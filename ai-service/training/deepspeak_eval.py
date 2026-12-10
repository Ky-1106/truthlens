"""Per-generator evaluation on the DeepSpeak test split: the measurement that says whether a model generalises to generators it never trained on.

For each model (for example the current v2 and the retrained v3) it reports, at video level (mean calibrated frame probability):
  * ROC-AUC of real vs ALL fakes, real vs fakes from HELD-OUT engines, and real vs fakes from SEEN engines (with bootstrap 95% intervals);
  * for every engine: number of test videos, share flagged at the calibrated decision threshold t_high, and share flagged at 0.5;
  * the false-alarm rate on real videos.
Nothing is tuned on this split. A model that never saw DeepSpeak (v2) is a valid comparison: for it, every engine is unseen.

Usage:  python -m training.deepspeak_eval --manifest <deepspeak_manifest.json> --frames-csv <merged.csv> --domain deepspeak \\
            --model v2=<ai-service/models_v2> --model v3=<ai-service/models_v3> --out <report.json>
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import roc_auc_score

from app.models.calibration import Calibration
from app.models.hybrid import HybridDeepfakeNet
from training.data import read_rows
from training.evaluate import collect_logits


def boot_auc(y: np.ndarray, p: np.ndarray, n: int = 2000, seed: int = 0) -> list[float] | None:
    if len(np.unique(y)) < 2:
        return None
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(np.unique(y[i])) == 2:
            vals.append(roc_auc_score(y[i], p[i]))
    return [float(x) for x in np.percentile(vals, [2.5, 97.5])]


def video_scores(net, rows: list[dict], cal: Calibration, device) -> dict[str, float]:
    logits = collect_logits(net, rows, device)
    probs = 1.0 / (1.0 + np.exp(-np.clip(logits / cal.temperature, -50, 50)))
    by: dict[str, list[float]] = defaultdict(list)
    for r, p in zip(rows, probs):
        by[r["video"]].append(float(p))
    return {v: float(np.mean(ps)) for v, ps in by.items()}


def auc_block(items: list[tuple[int, float]]) -> dict:
    y = np.array([i[0] for i in items])
    p = np.array([i[1] for i in items])
    if len(np.unique(y)) < 2:
        return {"n": len(y), "roc_auc": None, "ci95": None}
    return {"n": int(len(y)), "roc_auc": float(roc_auc_score(y, p)), "ci95": boot_auc(y, p)}


def evaluate(model_dir: Path, manifest: dict, rows: list[dict], domain: str, device) -> dict:
    meta = {f"{domain}:{v['path']}": v for v in manifest["videos"]}
    ckpt = torch.load(model_dir / "hybrid_best.pt", map_location="cpu", weights_only=True)
    net = HybridDeepfakeNet(pretrained=False)
    net.load_state_dict(ckpt["state_dict"])
    net.to(device).eval()
    cal = Calibration.load(model_dir / "calibration.json")
    scores = video_scores(net, rows, cal, device)

    real = [(0, p) for v, p in scores.items() if meta[v]["label"] == 0]
    held = [(1, p) for v, p in scores.items() if meta[v]["label"] == 1 and meta[v]["held_out_engine"]]
    seen = [(1, p) for v, p in scores.items() if meta[v]["label"] == 1 and not meta[v]["held_out_engine"]]
    per_engine = {}
    for engine in sorted({m["generator"] for m in meta.values() if m["label"] == 1}):
        ps = np.array([p for v, p in scores.items() if meta[v]["label"] == 1 and meta[v]["generator"] == engine])
        if len(ps):
            per_engine[engine] = {"videos": int(len(ps)), "held_out": engine in manifest["holdout_engines"],
                                  "flagged_at_t_high": float((ps >= cal.t_high).mean()), "flagged_at_0.5": float((ps >= 0.5).mean()),
                                  "mean_p": float(ps.mean())}
    rp = np.array([p for _, p in real])
    return {
        "model_dir": str(model_dir), "trained_on": ckpt["metadata"].get("dataset"), "t_high": cal.t_high, "t_low": cal.t_low,
        "real_videos": int(len(real)),
        "real_flagged_at_t_high": float((rp >= cal.t_high).mean()) if len(rp) else None,
        "real_flagged_at_0.5": float((rp >= 0.5).mean()) if len(rp) else None,
        "auc_real_vs_all_fakes": auc_block(real + held + seen),
        "auc_real_vs_heldout_engine_fakes": auc_block(real + held),
        "auc_real_vs_seen_engine_fakes": auc_block(real + seen),
        "per_engine": per_engine,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--frames-csv", type=Path, required=True)
    ap.add_argument("--domain", default="deepspeak")
    ap.add_argument("--model", action="append", required=True, metavar="NAME=DIR")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    rows = [r for r in read_rows(args.frames_csv, "test") if r.get("domain") == args.domain]
    if not rows:
        raise SystemExit(f"no test rows with domain {args.domain!r} in {args.frames_csv}")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    report = {"dataset": manifest["dataset"], "holdout_engines": manifest["holdout_engines"], "test_frames": len(rows),
              "manifest_sha256": manifest["manifest_sha256"], "models": {}}
    for item in args.model:
        name, _, d = item.partition("=")
        report["models"][name] = evaluate(Path(d), manifest, rows, args.domain, device)
    args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")

    def fmt(b):
        return "n/a" if b["roc_auc"] is None else f"{b['roc_auc']:.3f} [{b['ci95'][0]:.3f}, {b['ci95'][1]:.3f}] (n={b['n']})"

    for name, m in report["models"].items():
        print(f"\n== {name} (trained on {m['trained_on']}) ==")
        print("AUC real vs all fakes        :", fmt(m["auc_real_vs_all_fakes"]))
        print("AUC real vs HELD-OUT engines :", fmt(m["auc_real_vs_heldout_engine_fakes"]))
        print("AUC real vs seen engines     :", fmt(m["auc_real_vs_seen_engine_fakes"]))
        print(f"real flagged at t_high: {m['real_flagged_at_t_high']:.3f}")
        for e, s in m["per_engine"].items():
            print(f"  {e:12s} {'HELD-OUT' if s['held_out'] else 'seen    '} videos={s['videos']:4d} flagged@t_high={s['flagged_at_t_high']:.2f} mean_p={s['mean_p']:.3f}")


if __name__ == "__main__":
    main()
