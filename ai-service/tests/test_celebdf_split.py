"""The Celeb-DF splitter must never leak an identity across splits (PRD 7.2). Uses SYNTHETIC file names only."""

from __future__ import annotations

from pathlib import Path

import pytest

from training.celebdf import build_manifest, discover


@pytest.fixture
def fake_root(tmp_path: Path) -> Path:
    for folder in ("Celeb-real", "Celeb-synthesis", "YouTube-real"):
        (tmp_path / folder).mkdir()
    ids = [f"id{i}" for i in range(20)]
    for a in ids:
        for k in range(2):
            (tmp_path / "Celeb-real" / f"{a}_{k:04d}.mp4").touch()
        for b in ids:
            if a != b and (int(a[2:]) + int(b[2:])) % 3 == 0:
                (tmp_path / "Celeb-synthesis" / f"{a}_{b}_0000.mp4").touch()
    for n in range(30):
        (tmp_path / "YouTube-real" / f"{n:05d}.mp4").touch()
    (tmp_path / "Celeb-real" / "notes.txt").touch()
    (tmp_path / "Celeb-real" / "weird_name.mp4").touch()
    return tmp_path


def test_discover_labels_and_ignores_unexpected_files(fake_root):
    videos = discover(fake_root)
    assert all(v["path"].endswith(".mp4") for v in videos)
    assert not any("weird_name" in v["path"] for v in videos)
    fakes = [v for v in videos if v["label"] == 1]
    assert fakes and all(len(v["identities"]) == 2 for v in fakes)
    assert all(v["label"] == 0 for v in videos if v["group"] != "Celeb-synthesis")


def test_no_identity_appears_in_two_splits(fake_root):
    m = build_manifest(fake_root, seed=7)
    owner: dict[str, str] = {}
    for v in m["videos"]:
        for ident in v["identities"]:
            assert owner.setdefault(ident, v["split"]) == v["split"], f"{ident} leaked"


def test_split_is_deterministic_and_seed_dependent(fake_root):
    a = build_manifest(fake_root, seed=1)
    b = build_manifest(fake_root, seed=1)
    c = build_manifest(fake_root, seed=2)
    assert a["manifest_sha256"] == b["manifest_sha256"]
    assert a["manifest_sha256"] != c["manifest_sha256"]


def test_cross_split_videos_are_dropped_and_counted(fake_root):
    m = build_manifest(fake_root, seed=3)
    assert m["videos_dropped_cross_split"] > 0
    kept = sum(c["real"] + c["fake"] for c in m["counts"].values())
    assert kept == len(m["videos"]) == m["videos_found"] - m["videos_dropped_cross_split"]


def test_all_three_splits_are_populated(fake_root):
    m = build_manifest(fake_root, seed=3)
    for split in ("train", "val", "test"):
        assert m["counts"][split]["real"] > 0


def test_empty_directory_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        build_manifest(tmp_path)
