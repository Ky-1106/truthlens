"""Learned pasted-face detector with its own heat map ("PasteNet").

Input: the head-and-neck crop (224x224, same recipe as ``app.forensics.seam.head_neck_crop``). Outputs: a paste logit and a 28x28 map of WHERE the
blend seam is. It is trained on pastes generated on the fly from real frames (train identities only): simple pastes, Poisson pastes and the
"seamless" generator of ``training/paste_gen.py``, with the exact blend boundary as the target of the map. Real frames get the same JPEG/resize
treatment so compression cannot be used as a shortcut. It does NOT replace the deepfake model; it is an additional check.

Usage:  python -m training.paste_net pool | train | threshold | eval | all
"""

from __future__ import annotations

import csv
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, Dataset

from app.forensics.paste_net import SIZE, PasteNet, crop_box, crop_to, to_tensor

DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[3] / "datasets")))
POOL = DATA / "pasted" / "pool"
OUT_DIR = Path(__file__).resolve().parents[1] / "models_paste"


# model and crop geometry live in app/forensics/paste_net.py (shared with the AI service)


def degrade(bgr, rng: random.Random):
    """Identical treatment for real and pasted frames: random down/up-scaling and JPEG."""
    if rng.random() < 0.4:
        s = rng.uniform(0.5, 0.95)
        small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        bgr = cv2.resize(small, (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.85:
        ok, enc = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(55, 95)])
        bgr = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return bgr


def boundary_target(mask: np.ndarray, box) -> np.ndarray:
    """Where the blend seam is: a band around the pasted region's outline (thicker below, where jaw and neck meet the paste)."""
    h = max(int(box[3] * 0.07), 3)
    m = (mask > 0.5).astype(np.uint8)
    lower_only = (np.arange(m.shape[0])[:, None] > box[1] + 0.55 * box[3]).astype(np.float32)  # the jawline, chin and neck part of the seam
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * h + 1, 2 * h + 1))
    band = cv2.dilate(m, k) - cv2.erode(m, k)
    low = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3 * h + 1, 3 * h + 1)))
    ys = np.arange(m.shape[0])[:, None]
    lower = ((ys > box[1] + 0.6 * box[3]) & (low > 0)).astype(np.uint8)  # extra width on the lower face outline
    return np.clip(band + lower * (low - m), 0, 1).astype(np.float32) * lower_only


# ---------------------------------------------------------------- real-frame pool
def build_pool() -> None:
    """Real frames (several per video) with face box, for the train and val splits. The test split is the existing test set of paste_eval."""
    from app.media.faces import HaarFaceDetector, largest_face
    from training.paste_gen import pose_signature

    det = HaarFaceDetector()
    sources = [("celeb", DATA / "celeb-df-v2" / "crops" / "frames.csv", DATA / "celeb-df-v2" / "extracted"),
               ("rtfs", DATA / "stress-rtfs" / "crops" / "frames.csv", DATA / "stress-rtfs" / "videos")]
    rows = []
    for src, csv_path, root in sources:
        vids = {}
        for r in csv.DictReader(open(csv_path, encoding="utf-8")):
            if int(r["label"]) == 0 and r["split"] in ("train", "val"):
                vids.setdefault(r["split"], set()).add(r["video"])
        for split, vs in vids.items():
            (POOL / split).mkdir(parents=True, exist_ok=True)
            per = 5 if split == "train" else 3
            for vi, rel in enumerate(sorted(vs)):
                cap = cv2.VideoCapture(str(root / rel))
                n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                for k in range(per):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 0.5) / per))
                    ok, frame = cap.read()
                    if not ok:
                        continue
                    b = largest_face(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), det)
                    if b is None or min(b.w, b.h) < 90:
                        continue
                    path = POOL / split / f"{src}_{vi}_{k}.jpg"
                    cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                    ident = Path(rel).stem.split("_")[0] if rel.startswith("Celeb-real") else rel
                    rows.append({"path": str(path), "split": split, "identity": ident, "x": int(b.x), "y": int(b.y), "w": int(b.w), "h": int(b.h)})
                cap.release()
    with open(POOL / "pool.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "split", "identity", "x", "y", "w", "h"])
        w.writeheader()
        w.writerows(rows)
    print({s: sum(1 for r in rows if r["split"] == s) for s in ("train", "val")})


def load_pool(split):
    rows = [r for r in csv.DictReader(open(POOL / "pool.csv", encoding="utf-8")) if r["split"] == split]
    return [{**r, "box": (int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"]))} for r in rows]


# ---------------------------------------------------------------- data
class PasteData(Dataset):
    """Online sampling: half real frames, half pastes (simple, Poisson and seamless generators), same degradation for both."""

    def __init__(self, split: str, n: int, seed: int, train: bool) -> None:
        from training.paste_gen import pose_signature
        self.rows, self.n, self.seed, self.train = load_pool(split), n, seed, train
        self.cache: dict = {}
        self.sig = {}
        self._pose = pose_signature

    def __len__(self):
        return self.n

    def img(self, r):
        if r["path"] not in self.cache:
            if len(self.cache) > 400:
                self.cache.clear()
            self.cache[r["path"]] = cv2.imread(r["path"])
        return self.cache[r["path"]]

    def __getitem__(self, i):
        from training.paste_eval import paste as simple_paste
        from training.paste_gen import seamless_paste

        rng = random.Random(self.seed * 100003 + i if not self.train else None)
        t = rng.choice(self.rows)
        target, tb = self.img(t), t["box"]
        fake = (i % 2 == 1) if not self.train else rng.random() < 0.5
        mask = np.zeros(target.shape[:2], np.float32)
        img = target
        if fake:
            donors = [r for r in self.rows if r["identity"] != t["identity"]]
            d = rng.choice(donors)
            donor, db = self.img(d), d["box"]
            kind = rng.random()
            if kind < 0.55:
                img, mask = seamless_paste(donor, db, target, tb, rng)
            else:
                tier = rng.choice(["hard", "feathered", "colour_matched", "poisson"])
                img = simple_paste(donor, db, target, tb, tier)
                x, y, w, h = tb
                m = np.zeros((h, w), np.uint8)
                cv2.ellipse(m, (w // 2, h // 2), (int(w * 0.46), int(h * 0.5)), 0, 0, 360, 1, -1)
                mask = np.zeros(target.shape[:2], np.float32)
                mask[y:y + h, x:x + w] = m
        img = degrade(img, rng)
        left, top, side = crop_box(tb, img.shape, rng if self.train else None)
        crop = crop_to(img, left, top, side)
        gt = crop_to(boundary_target(mask, tb), left, top, side, cv2.INTER_LINEAR) if fake else np.zeros((SIZE, SIZE), np.float32)
        if self.train and rng.random() < 0.5:
            crop, gt = crop[:, ::-1], gt[:, ::-1]
        crop = cv2.cvtColor(np.ascontiguousarray(crop), cv2.COLOR_BGR2RGB)
        gt = cv2.resize(np.ascontiguousarray(gt), (28, 28), interpolation=cv2.INTER_AREA)
        return to_tensor(crop), torch.tensor(float(fake)), torch.from_numpy(gt)[None]


# ---------------------------------------------------------------- training
def train(epochs: int = 3, per_epoch: int = 6000) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net = PasteNet().to(dev)
    init = OUT_DIR.parent / "models_paste_v1_ring" / "paste_net.pt"  # start from the first detector's backbone and seam head
    if init.is_file():
        net.load_state_dict({k: v for k, v in torch.load(init, map_location="cpu", weights_only=True).items() if not k.startswith("cls")}, strict=False)
    opt = torch.optim.AdamW([{"params": net.backbone.parameters(), "lr": 5e-5}, {"params": [p for n, p in net.named_parameters() if not n.startswith("backbone")], "lr": 3e-4}], weight_decay=1e-2)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[5e-5, 3e-4], total_steps=epochs * (per_epoch // 24), pct_start=0.15)
    val = DataLoader(PasteData("val", 1200, seed=7, train=False), batch_size=48, num_workers=3)
    best, log = -1.0, open(OUT_DIR / "train_log.jsonl", "a", encoding="utf-8")
    for ep in range(1, epochs + 1):
        net.train()
        t0, tot = time.time(), 0.0
        loader = DataLoader(PasteData("train", per_epoch, seed=ep, train=True), batch_size=24, num_workers=4, drop_last=True, persistent_workers=False)
        for x, y, g in loader:
            x, y, g = x.to(dev), y.to(dev), g.to(dev)
            logit, seg = net(x)
            loss = F.binary_cross_entropy_with_logits(logit, y) + 2.0 * F.binary_cross_entropy_with_logits(seg, g, pos_weight=torch.tensor(4.0, device=dev))
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            tot += float(loss)
        net.eval()
        ys, ps = [], []
        with torch.no_grad():
            for x, y, g in val:
                ys += y.tolist(); ps += torch.sigmoid(net(x.to(dev))[0]).cpu().tolist()
        auc = roc_auc_score(ys, ps)
        entry = {"epoch": ep, "train_loss": tot / (per_epoch // 24), "val_auc": auc, "seconds": round(time.time() - t0)}
        print(json.dumps(entry), flush=True); log.write(json.dumps(entry) + "\n"); log.flush()
        if auc > best:
            best = auc
            torch.save(net.state_dict(), OUT_DIR / "paste_net.pt")
    print("best val AUC", best)


def load_net(dev):
    net = PasteNet(pretrained=False)
    net.load_state_dict(torch.load(OUT_DIR / "paste_net.pt", map_location="cpu", weights_only=True))
    return net.to(dev).eval()


@torch.no_grad()
def fit_threshold() -> float:
    """Decision threshold: at most about 5% of validation REAL frames flagged."""
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net = load_net(dev)
    scores = []
    for x, y, g in DataLoader(PasteData("val", 1600, seed=11, train=False), batch_size=48, num_workers=3):
        p = torch.sigmoid(net(x.to(dev))[0]).cpu().numpy()
        scores += [float(v) for v, lab in zip(p, y.tolist()) if lab == 0]
    thr = float(np.percentile(scores, 95))
    (OUT_DIR / "paste_net.json").write_text(json.dumps({"version": "paste-net-v2", "threshold": thr, "manipulated_threshold": 0.9, "validation_real_frames": len(scores)}, indent=1), encoding="utf-8")
    print("threshold", round(thr, 4), "from", len(scores), "validation real frames")
    return thr


@torch.no_grad()
def evaluate() -> dict:
    """Per image type on the TEST people (paste_eval manifest): share flagged, AUC against real frames, and where the heat map points."""
    from app.media.faces import HaarFaceDetector, largest_face
    from training.paste_eval import load_rows, zone_share

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net, det = load_net(dev), HaarFaceDetector()
    thr = json.loads((OUT_DIR / "paste_net.json").read_text())["threshold"]
    rows = [r for r in load_rows() if r["split"] == "test"]
    tiers = ["real", "real_jpeg", "hard", "feathered", "colour_matched", "poisson", "varied", "seamless", "ai_swap"]
    res, real_scores = {}, []
    for tier in tiers:
        scores, shares, peaks = [], [], []
        for r in [x for x in rows if x["tier"] == tier]:
            img = cv2.imread(r["path"])
            b = largest_face(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), det)
            if b is None:
                continue
            box = (int(b.x), int(b.y), int(b.w), int(b.h))
            left, top, side = crop_box(box, img.shape)
            crop = cv2.cvtColor(crop_to(img, left, top, side), cv2.COLOR_BGR2RGB)
            logit, seg = net(to_tensor(crop)[None].to(dev))
            p = float(torch.sigmoid(logit)[0])
            scores.append(p)
            if tier in ("hard", "feathered", "colour_matched", "poisson", "varied", "seamless") and p >= thr:
                heat = F.interpolate(torch.sigmoid(seg), size=(SIZE, SIZE), mode="bilinear")[0, 0].cpu().numpy()
                s, pk = zone_share(heat, (left, top, side), b, img.shape)
                if s is not None:
                    shares.append(s); peaks.append(pk)
        if tier == "real":
            real_scores = scores
        entry = {"images": len(scores), "flagged": float(np.mean(np.array(scores) >= thr))}
        if tier in tiers[2:8]:
            entry["auc_vs_real"] = float(roc_auc_score([0] * len(real_scores) + [1] * len(scores), real_scores + scores))
            if shares:
                entry["heat_in_neck_jaw_zone"] = float(np.mean(shares)); entry["peak_in_zone"] = float(np.mean(peaks))
        res[tier] = entry
        print(tier.ljust(15), json.dumps({k: round(v, 3) for k, v in entry.items()}), flush=True)
    (DATA / "pasted" / "paste_net_report.json").write_text(json.dumps({"threshold": thr, "tiers": res}, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("pool", "all"):
        build_pool()
    if step in ("train", "all"):
        train()
    if step in ("threshold", "all"):
        fit_threshold()
    if step in ("eval", "all"):
        evaluate()
