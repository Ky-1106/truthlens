"""The DeepSpeak manifest builder must keep held-out generators and identities out of training (synthetic metadata only)."""
import json

import pytest

from training import deepspeak as ds

ENGINES = ["facefusion", "diff2lip", "hellomeme", "latentsync", "liveportrait", "memo"]


def synthetic(n_ids: int = 80):
    rows = []
    for i in range(n_ids):
        rows.append({"video_path": f"real/id{i}_r0.mp4", "type": "real", "engine": "", "identity": f"id{i}"})
        rows.append({"video_path": f"real/id{i}_r1.mp4", "type": "real", "engine": "", "identity": f"id{i}"})
        for k, e in enumerate(ENGINES):
            other = f"id{(i + k + 1) % n_ids}"
            rows.append({"video_path": f"fake/{e}_id{i}.mp4", "type": "fake", "engine": e, "identity": f"id{i};{other}"})
    return rows


def prepared(rows=None):
    rows = rows or synthetic()
    cols = ds.detect_columns(rows, {})
    return ds.normalise(rows, cols), cols


def test_columns_and_labels_are_detected():
    norm, cols = prepared()
    assert cols == {"path": "video_path", "label": "type", "engine": "engine", "identity": "identity"}
    assert {n["label"] for n in norm} == {0, 1}
    assert {n["engine"] for n in norm if n["label"] == 1} == set(ENGINES)
    assert next(n for n in norm if n["engine"] == "memo")["identities"][0].startswith("id")


def test_label_words_and_column_override():
    assert ds.normalise_label("Deepfake") == 1 and ds.normalise_label("Authentic") == 0 and ds.normalise_label(True) == 1
    with pytest.raises(ValueError):
        ds.normalise_label("maybe")
    rows = [{"f": "a.mp4", "y": "real"}]
    assert ds.detect_columns(rows, {"path": "f", "label": "y"})["path"] == "f"
    with pytest.raises(SystemExit):
        ds.detect_columns(rows, {"path": "missing"})


def test_held_out_engines_only_in_test_and_identities_never_shared():
    norm, _ = prepared()
    m = ds.build(norm, ["memo", "liveportrait"], 0, 0)
    held = [v for v in m["videos"] if v["generator"] in ("memo", "liveportrait")]
    assert held and all(v["split"] == "test" and v["held_out_engine"] for v in held)
    seen: dict[str, str] = {}
    for v in m["videos"]:
        for i in v["identities"]:
            assert seen.setdefault(i, v["split"]) == v["split"]
    assert {v["split"] for v in m["videos"]} == {"train", "val", "test"}
    assert m["identity_safe"] is True and m["dropped_spanning_splits"] > 0  # videos mixing identities of two splits are dropped
    assert not any(v["generator"] in ("memo", "liveportrait") for v in m["videos"] if v["split"] != "test")


def test_seen_engines_also_appear_in_test_for_the_seen_generator_comparison():
    norm, _ = prepared()
    m = ds.build(norm, ["memo"], 0, 0)
    test_seen = [v for v in m["videos"] if v["split"] == "test" and v["label"] == 1 and v["generator"] != "memo"]
    assert test_seen


def test_caps_limit_the_subset_and_are_reproducible():
    norm, _ = prepared()
    a = ds.build(norm, ["memo"], 40, 15)
    b = ds.build(norm, ["memo"], 40, 15)
    assert a["manifest_sha256"] == b["manifest_sha256"]
    reals = [v for v in a["videos"] if v["label"] == 0]
    assert len(reals) <= 40 + 3
    memo = [v for v in a["videos"] if v["generator"] == "memo"]
    assert 0 < len(memo) <= 15


def test_unknown_holdout_engine_is_rejected_with_the_list():
    norm, _ = prepared()
    with pytest.raises(SystemExit) as e:
        ds.build(norm, ["nope"], 0, 0)
    assert "memo" in str(e.value)


def test_missing_identity_falls_back_per_video_and_is_flagged():
    rows = [{"video_path": f"v{i}.mp4", "type": "real" if i % 2 else "fake", "engine": "memo" if i % 2 == 0 else ""} for i in range(40)]
    norm, _ = prepared(rows)
    m = ds.build(norm, ["memo"], 0, 0)
    assert m["identity_safe"] is False and m["videos_without_identity"] == 40


def test_metadata_readers(tmp_path):
    rows = synthetic(3)
    (tmp_path / "m.json").write_text(json.dumps({"train": rows[:5], "test": rows[5:]}), encoding="utf-8")
    assert len(ds.read_metadata(tmp_path / "m.json")) == len(rows)
    (tmp_path / "m.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert len(ds.read_metadata(tmp_path / "m.jsonl")) == len(rows)
    (tmp_path / "m.parquet").write_bytes(b"x")
    with pytest.raises(SystemExit):
        ds.read_metadata(tmp_path / "m.parquet")


def test_separate_real_and_fake_annotation_files_are_labelled_by_file():
    real = [{"video": f"real/a{i}.mp4", "speaker": f"p{i}"} for i in range(6)]
    fake = [{"video": f"fake/b{i}.mp4", "engine": "memo", "speaker": f"p{i}"} for i in range(6)]
    rows = [{**r, "__label__": "real"} for r in real] + [{**r, "__label__": "fake"} for r in fake]
    cols = ds.detect_columns(rows, {"identity": "speaker"})
    assert cols["label"] is None and cols["engine"] == "engine"
    norm = ds.normalise(rows, cols)
    assert [n["label"] for n in norm] == [0] * 6 + [1] * 6
    assert norm[-1]["engine"] == "memo" and norm[0]["engine"] == "real"


def test_zip_member_resolution_matches_exact_suffix_and_unique_basename():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("dsd", Path(__file__).resolve().parents[2] / "scripts" / "deepspeak_download.py")
    dsd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dsd)
    index = {"batch1/fake/memo/a.mp4": {"zip": "z1.zip", "size": 10, "csize": 8}, "batch1/real/b.mp4": {"zip": "z1.zip", "size": 5, "csize": 5},
             "batch2/real/b.mp4": {"zip": "z2.zip", "size": 5, "csize": 5}}
    found, missing = dsd.resolve_members(["batch1/fake/memo/a.mp4", "fake/memo/a.mp4", "a.mp4", "real/b.mp4", "nothing.mp4"], index)
    names = [n for n, _ in found]
    assert names[:3] == ["batch1/fake/memo/a.mp4"] * 3  # exact, suffix and unique basename all resolve to the same member
    assert "nothing.mp4" in missing
    assert "real/b.mp4" in missing or names[3] in ("batch1/real/b.mp4", "batch2/real/b.mp4")  # ambiguous names resolve by suffix only


def test_faceforensics_manifest_uses_official_splits_and_holds_methods_out(tmp_path):
    import json

    from training import faceforensics as ff

    splits = tmp_path / "splits"
    splits.mkdir()
    ids = [f"{i:03d}" for i in range(60)]
    pairs = [[ids[i], ids[i + 1]] for i in range(0, 60, 2)]
    for name, chunk in (("train", pairs[:20]), ("val", pairs[20:25]), ("test", pairs[25:])):
        (splits / f"{name}.json").write_text(json.dumps(chunk), encoding="utf-8")
    root = tmp_path / "ff"
    real = root / "original_sequences" / "youtube" / "c23" / "videos"
    real.mkdir(parents=True)
    for i in ids:
        (real / f"{i}.mp4").write_bytes(b"x")
    for m in ff.METHODS:
        d = root / "manipulated_sequences" / m / "c23" / "videos"
        d.mkdir(parents=True)
        for a, b in pairs:
            (d / f"{a}_{b}.mp4").write_bytes(b"x")
            (d / f"{b}_{a}.mp4").write_bytes(b"x")
        (d / f"{ids[0]}_{ids[59]}.mp4").write_bytes(b"x")  # ids from different official splits: must be skipped
    rows = ff.collect(root, ff.load_splits(splits))
    assert not any(r["identities"] == [ids[0], ids[59]] for r in rows)
    m = ds.build(rows, ["neuraltextures", "faceshifter"], 0, 0, dataset_name="FF test")
    held = [v for v in m["videos"] if v["generator"] in ("neuraltextures", "faceshifter")]
    assert held and all(v["split"] == "test" for v in held)
    assert {v["split"] for v in m["videos"] if v["generator"] in ("deepfakes", "face2face", "faceswap")} == {"train", "val", "test"}
    seen = {}
    for v in m["videos"]:
        for i in v["identities"]:
            assert seen.setdefault(i, v["split"]) == v["split"]
    assert m["dataset"] == "FF test" and m["dropped_spanning_splits"] == 0
