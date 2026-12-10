"""Domain-aware sampling and frames merging for the second training run."""

from __future__ import annotations

import csv
from collections import Counter

import pytest

pytest.importorskip("torch")

from training.data import balanced_sampler  # noqa: E402
from training.merge_frames import merge  # noqa: E402


def rows(domain, real, fake):
    return [{"crop": f"{domain}{i}", "label": str(int(i >= real)), "split": "train", "video": f"{domain}v{i}", "domain": domain}
            for i in range(real + fake)]


def test_without_domain_column_it_is_plain_class_balancing():
    data = [{"label": "0"}] * 100 + [{"label": "1"}] * 900
    idx = list(iter(balanced_sampler(data, 20000)))
    frac_fake = sum(int(data[i]["label"]) for i in idx) / len(idx)
    assert frac_fake == pytest.approx(0.5, abs=0.03)


def test_each_domain_and_class_cell_gets_equal_mass():
    data = rows("celebdf", 500, 5000) + rows("rtfs", 150, 300)  # RTFS is 5x smaller than Celeb-DF
    idx = list(iter(balanced_sampler(data, 40000)))
    cells = Counter((data[i]["domain"], data[i]["label"]) for i in idx)
    for cell, n in cells.items():
        assert n / len(idx) == pytest.approx(0.25, abs=0.02), cell


def test_merge_tags_domains_and_prefixes_video_ids(tmp_path):
    def write(path, name):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["crop", "label", "split", "video"])
            w.writeheader()
            w.writerow({"crop": f"{name}1.png", "label": "1", "split": "train", "video": "same_id"})
            w.writerow({"crop": f"{name}2.png", "label": "0", "split": "val", "video": "other"})

    a, b, out = tmp_path / "a.csv", tmp_path / "b.csv", tmp_path / "m.csv"
    write(a, "a"); write(b, "b")
    stats = merge({"celebdf": a, "rtfs": b}, out)
    merged = list(csv.DictReader(open(out)))
    assert [r["domain"] for r in merged] == ["celebdf", "celebdf", "rtfs", "rtfs"]
    assert len({r["video"] for r in merged}) == 4  # identical source ids no longer collide
    assert stats["rtfs"] == {"train/fake": 1, "val/real": 1}
