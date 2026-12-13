"""Learned pasted-face detector with its own heat map ("PasteNet").

Input: the head-and-neck crop (224x224, same recipe as ``app.forensics.seam.head_neck_crop``). Outputs: a paste logit and a 28x28 map of WHERE the
blend seam is. It is trained on pastes generated on the fly from real frames (train identities only): simple pastes, Poisson pastes and the
"seamless" generator of ``training/paste_gen.py``, with the exact blend boundary as the target of the map. Real frames get the same JPEG/resize
treatment so compression cannot be used as a shortcut. It does NOT replace the deepfake model; it is an additional check.

Usage:  python -m training.paste_net pool | train | eval | all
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
import timm
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from sklearn.metrics import roc_auc_score
from torch.utils.data import DataLoader, Dataset

DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[3] / "datasets")))
POOL = DATA / "pasted" / "pool"
OUT_DIR = Path(__file__).resolve().parents[1] / "models_paste"
SIZE = 224
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


# ---------------------------------------------------------------- model
class PasteNet(nn.Module):
    def __init__(self, pretrained: bool = True) -> None:
        super().__init__()
        self.backbone = timm.create_model("efficientnet_b0", pretrained=pretrained, features_only=True, out_indices=(2, 3, 4))
        ch = self.backbone.feature_info.channels()  # 40, 112, 320 at strides 8, 16, 32
        self.lat = nn.ModuleList([nn.Conv2d(c, 64, 1) for c in ch])
        self.seg = nn.Sequential(nn.Conv2d(64, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(), nn.Conv2d(64, 1, 1))
        self.cls = nn.Sequential(nn.Dropout(0.3), nn.Linear(ch[-1] + 1, 1))

    def forward(self, x):
        f1, f2, f3 = self.backbone(x)
        p = self.lat[2](f3)
        p = F.interpolate(p, size=f2.shape[-2:], mode="bilinear", align_corners=False) + self.lat[1](f2)
        p = F.interpolate(p, size=f1.shape[-2:], mode="bilinear", align_corners=False) + self.lat[0](f1)
        seg = self.seg(p)  # (B,1,28,28)
        pooled = torch.cat([f3.mean((2, 3)), seg.amax((1, 2, 3)).unsqueeze(1)], dim=1)
        return self.cls(pooled).squeeze(1), seg


def to_tensor(rgb_u8: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(((rgb_u8.astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1))


# ---------------------------------------------------------------- crops
def crop_box(box, shape, jitter: random.Random | None = None):
    """Head-and-neck crop box (left, top, side), the same geometry as app.forensics.seam.head_neck_crop, with optional jitter for training."""
    x, y, w, h = box
    if jitter:
        x, y = x + jitter.uniform(-0.05, 0.05) * w, y + jitter.uniform(-0.05, 0.05) * h
        w, h = w * jitter.uniform(0.93, 1.07), h * jitter.uniform(0.93, 1.07)
    H, W = shape[:2]
    side = min(2.1 * max(w, h), float(min(W, H)))
    cx, cy = x + w / 2, y + h * 0.8
    return min(max(cx - side / 2, 0.0), W - side), min(max(cy - side / 2, 0.0), H - side), side


def crop_to(img, left, top, side, interp=cv2.INTER_AREA):
    l, t, s = int(round(left)), int(round(top)), int(round(side))
    return cv2.resize(img[t:t + s, l:l + s], (SIZE, SIZE), interpolation=interp)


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
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * h + 1, 2 * h + 1))
    band = cv2.dilate(m, k) - cv2.erode(m, k)
    low = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3 * h + 1, 3 * h + 1)))
    ys = np.arange(m.shape[0])[:, None]
    lower = ((ys > box[1] + 0.6 * box[3]) & (low > 0)).astype(np.uint8)  # extra width on the lower face outline
    return np.clip(band + lower * (low - m), 0, 1).astype(np.float32)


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
def train(epochs: int = 6, per_epoch: int = 6000) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net = PasteNet().to(dev)
    opt = torch.optim.AdamW([{"params": net.backbone.parameters(), "lr": 1e-4}, {"params": [p for n, p in net.named_parameters() if not n.startswith("backbone")], "lr": 5e-4}], weight_decay=1e-2)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[1e-4, 5e-4], total_steps=epochs * (per_epoch // 24), pct_start=0.15)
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


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("pool", "all"):
        build_pool()
    if step in ("train", "all"):
        train()
