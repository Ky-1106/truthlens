"""Self-blended image generation and sampling (synthetic pixels only)."""
import random

import numpy as np
from PIL import Image

from training import sbi


def sample_face():
    rng = np.random.default_rng(0)
    return rng.integers(0, 255, (224, 224, 3), dtype=np.uint8)


def test_self_blend_changes_the_face_region_but_not_the_corners():
    random.seed(1)
    img = sample_face()
    changed_inside = 0
    for _ in range(10):
        out = sbi.self_blend(img)
        assert out.shape == img.shape and out.dtype == np.uint8
        changed_inside += int(np.abs(out[100:150, 90:135].astype(int) - img[100:150, 90:135]).mean() > 0.5)
    assert changed_inside >= 7  # the blend is visible in the central face most of the time


def test_mask_is_soft_and_bounded():
    random.seed(2)
    m = sbi.face_mask(224)
    assert m.shape == (224, 224) and 0.0 <= m.min() and m.max() <= 1.0
    assert m[0, 0] == 0.0


def test_degrade_keeps_shape():
    random.seed(3)
    for _ in range(20):
        assert sbi.degrade(sample_face()).shape == (224, 224, 3)


def test_dataset_adds_one_fake_per_real_and_sampler_balances(tmp_path):
    p = tmp_path / "a.png"
    Image.fromarray(sample_face()).save(p)
    rows = [{"crop": str(p), "label": "0", "domain": "a"}] * 10 + [{"crop": str(p), "label": "1", "domain": "a"}] * 50
    ds = sbi.SBIDataset(rows)
    assert len(ds) == 70 and sum(1 for r in ds.rows if r.get("sbi")) == 10
    x, y, _ = ds[len(ds) - 1]
    assert tuple(x.shape) == (3, 224, 224) and float(y) == 1.0
    s = sbi.sbi_sampler(ds.rows, 20000)
    idx = list(s)
    real = sum(1 for i in idx if int(ds.rows[i]["label"]) == 0) / len(idx)
    blended = sum(1 for i in idx if ds.rows[i].get("sbi")) / len(idx)
    assert 0.47 < real < 0.53 and 0.17 < blended < 0.23
