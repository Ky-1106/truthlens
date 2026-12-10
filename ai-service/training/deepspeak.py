"""Leak-aware training / evaluation manifest for DeepSpeak (Barrington, Bohacek, Farid; Hugging Face faridlab/deepspeak_v2 or v1).

DeepSpeak has real webcam recordings and fakes made with several video-synthesis engines. The point of using it is to measure and improve
generalisation to GENERATORS the model has never seen, so this builder holds whole engines out:

  * ``--holdout-engines`` (for example ``memo liveportrait``): every fake made with these engines goes to the TEST split only, never to
    train or validation. Test then answers "does the detector catch a generator it was not trained on?".
  * Identities are assigned to train / val / test. A video whose identities span two splits is dropped (as for Celeb-DF), so no person appears
    in two splits. Test fakes (held-out engines) and test reals both come from test identities only.
  * Fakes from the remaining engines in test identities are kept as test as well (``seen-engine`` test), so results can be split into
    "seen generator, unseen person" and "unseen generator, unseen person".
  * ``--max-real`` / ``--max-fake-per-engine`` cap the subset (so the download can stay small), chosen with a fixed seed.

The metadata schema of the gated dataset could not be read before access was granted, so columns are detected by common names and can be
overridden: run ``--inspect`` first and, if needed, pass ``--col path=<name> --col label=<name> --col engine=<name> --col identity=<name>``.

Output is the same manifest format as training/celebdf.py and training/rtfs.py (consumed by training/extract_frames.py), with extra fields
``generator`` and ``identities`` per video.

Usage:
  python -m training.deepspeak --metadata <metadata.csv|json|jsonl> --inspect
  python -m training.deepspeak --metadata <metadata> --holdout-engines memo liveportrait --max-real 400 --max-fake-per-engine 80 \\
          --out <deepspeak_manifest.json>
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

SPLITS = ("train", "val", "test")
ID_RATIOS = (0.70, 0.10, 0.20)  # identities; test is larger than usual because held-out engines need identities too

CANDIDATES = {
    "path": ["video_path", "video", "path", "file_path", "filepath", "file_name", "filename", "file", "name"],
    "label": ["type", "label", "is_fake", "fake", "class", "category", "real_or_fake", "authenticity"],
    "engine": ["engine", "deepfake_engine", "generator", "method", "model", "video_engine", "synthesis_engine", "deepfake_method"],
    "identity": ["identities", "identity", "identity_id", "subject", "subject_id", "participant", "participant_id", "person", "person_id",
                 "source_identity", "target_identity", "id", "recording_id"],
}
REAL_WORDS = {"real", "authentic", "genuine", "0", "false", "no", "original"}
FAKE_WORDS = {"fake", "deepfake", "synthetic", "manipulated", "1", "true", "yes"}


def read_metadata(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    if suffix in (".json", ".jsonl"):
        text = path.read_text(encoding="utf-8")
        if suffix == ".jsonl":
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        data = json.loads(text)
        if isinstance(data, dict):  # {"data": [...]} / {"train": [...], "test": [...]}
            rows: list[dict] = []
            for v in data.values():
                if isinstance(v, list):
                    rows += [r for r in v if isinstance(r, dict)]
            return rows
        return [r for r in data if isinstance(r, dict)]
    raise SystemExit(f"Unsupported metadata format {suffix!r}: convert it to CSV, JSON or JSONL first (a parquet file can be exported with pandas).")


def detect_columns(rows: list[dict], overrides: dict[str, str]) -> dict[str, str | None]:
    present = {k for r in rows[:500] for k in r} | {k for r in rows[-500:] for k in r}  # real and fake files may have different columns
    cols = {c.lower(): c for c in present}
    out: dict[str, str | None] = {}
    for key, names in CANDIDATES.items():
        if key in overrides:
            if overrides[key] not in present:
                raise SystemExit(f"--col {key}={overrides[key]}: no such column. Columns: {sorted(present)}")
            out[key] = overrides[key]
            continue
        out[key] = next((cols[n] for n in names if n in cols), None)
    return out


def normalise_label(value) -> int:
    v = str(value).strip().lower()
    if v in REAL_WORDS:
        return 0
    if v in FAKE_WORDS:
        return 1
    raise ValueError(f"cannot interpret label {value!r} (expected real/fake)")


def split_identities(value) -> list[str]:
    """Identity fields may hold one id, a list, or a delimiter-separated string (source and target person)."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return sorted(str(x) for x in value if str(x).strip())
    return sorted(x.strip() for x in re.split(r"[;,|]|\s+and\s+", str(value).strip("[]()")) if x.strip().strip("'\""))


def normalise(rows: list[dict], cols: dict[str, str | None]) -> list[dict]:
    if cols["path"] is None or (cols["label"] is None and not all("__label__" in r for r in rows)):
        raise SystemExit(f"Could not find the path and label columns. Detected: {cols}. Pass --col path=... --col label=...")
    out = []
    for r in rows:
        label = normalise_label(r["__label__"] if "__label__" in r else r[cols["label"]])
        engine = str(r[cols["engine"]]).strip().lower() if (cols["engine"] and label == 1 and r.get(cols["engine"]) not in (None, "")) else ("real" if label == 0 else "unknown")
        ids = split_identities(r.get(cols["identity"])) if cols["identity"] else []
        out.append({"path": str(r[cols["path"]]).replace("\\", "/"), "label": label, "engine": engine, "identities": ids})
    return out


def inspect(rows: list[dict], cols: dict[str, str | None], norm: list[dict]) -> None:
    print(f"rows: {len(rows)}\ncolumns: {sorted({k for r in rows for k in r if k != '__label__'})}\ndetected: {cols}")
    print("first row:", json.dumps(rows[0], default=str)[:400])
    print("label counts:", dict(Counter(n["label"] for n in norm)))
    print("fakes per engine:", dict(Counter(n["engine"] for n in norm if n["label"] == 1)))
    ids = {i for n in norm for i in n["identities"]}
    print(f"distinct identities: {len(ids)}; videos without any identity: {sum(1 for n in norm if not n['identities'])}")


def assign_identities(ids: list[str], seed: int) -> dict[str, str]:
    ids = sorted(ids)
    random.Random(seed).shuffle(ids)
    n = len(ids)
    a, b = round(n * ID_RATIOS[0]), round(n * (ID_RATIOS[0] + ID_RATIOS[1]))
    return {k: ("train" if i < a else "val" if i < b else "test") for i, k in enumerate(ids)}


def build(norm: list[dict], holdout: list[str], max_real: int, max_fake_per_engine: int, seed: int = 21, dataset_name: str = "DeepSpeak subset") -> dict:
    holdout = [h.lower() for h in holdout]
    engines = sorted({n["engine"] for n in norm if n["label"] == 1})
    missing = [h for h in holdout if h not in engines]
    if missing:
        raise SystemExit(f"--holdout-engines {missing} not found. Engines in the metadata: {engines}")
    no_ids = sum(1 for n in norm if not n["identities"])
    identity_safe = no_ids == 0
    if not identity_safe:
        # fall back to one pseudo-identity per video: still leak-free per video, but the same person can recur across splits
        for n in norm:
            if not n["identities"]:
                n["identities"] = [f"video:{n['path']}"]

    kept, dropped_span = [], 0
    if all("split" in n for n in norm):  # the dataset ships its own splits (e.g. FaceForensics++): keep them
        kept = [dict(n) for n in norm]
    else:
        id_split = assign_identities(sorted({i for n in norm for i in n["identities"]}), seed)
        for n in norm:
            splits = {id_split[i] for i in n["identities"]}
            if len(splits) != 1:
                dropped_span += 1
                continue
            kept.append({**n, "split": splits.pop()})

    pool: list[dict] = []
    for v in kept:
        if v["label"] == 1 and v["engine"] in holdout:
            if v["split"] == "test":  # held-out engines only ever appear in test, and only for test identities
                pool.append(v)
        else:
            pool.append(v)

    rng = random.Random(seed + 1)
    chosen: list[dict] = []
    by_cell: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for v in pool:
        by_cell[(v["split"], v["engine"])].append(v)
    for (split, engine), items in sorted(by_cell.items()):
        items = sorted(items, key=lambda x: x["path"])
        rng.shuffle(items)
        cap = max_real if engine == "real" else max_fake_per_engine
        # the cap is per split-share so that train keeps most of the subset
        share = 1 if (not cap or engine in holdout) else {"train": ID_RATIOS[0], "val": ID_RATIOS[1], "test": ID_RATIOS[2]}[split]
        limit = len(items) if not cap else max(1, round(cap * share))
        chosen += items[:limit]

    # self-checks (these are what makes the unseen-generator test meaningful)
    for v in chosen:
        if v["label"] == 1 and v["engine"] in holdout:
            assert v["split"] == "test", "held-out engine leaked into train/val"
    seen_id: dict[str, str] = {}
    for v in chosen:
        for i in v["identities"]:
            assert seen_id.setdefault(i, v["split"]) == v["split"], "identity in two splits"

    counts: dict[str, dict[str, int]] = {s: defaultdict(int) for s in SPLITS}
    for v in chosen:
        counts[v["split"]][v["engine"]] += 1
    videos = [{"path": v["path"], "label": v["label"], "split": v["split"], "generator": v["engine"], "group": ";".join(v["identities"]),
               "identities": v["identities"], "held_out_engine": bool(v["label"] == 1 and v["engine"] in holdout)} for v in chosen]
    digest = hashlib.sha256(json.dumps([(v["path"], v["split"]) for v in videos]).encode()).hexdigest()
    return {"dataset": dataset_name, "seed": seed, "holdout_engines": holdout, "engines": engines, "identity_safe": identity_safe,
            "videos_without_identity": no_ids, "dropped_spanning_splits": dropped_span,
            "counts": {s: dict(c) for s, c in counts.items()}, "manifest_sha256": digest, "videos": videos}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--metadata", type=Path, action="append", default=[], help="one metadata file with both real and fake rows")
    ap.add_argument("--real-csv", type=Path, help="DeepSpeak annotations-real.csv (every row is real)")
    ap.add_argument("--fake-csv", type=Path, help="DeepSpeak annotations-fake.csv (every row is fake)")
    ap.add_argument("--col", action="append", default=[], metavar="KEY=COLUMN", help="override a detected column (path, label, engine, identity)")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--holdout-engines", nargs="+", default=[])
    ap.add_argument("--max-real", type=int, default=0, help="cap on real videos in the subset (0 = all)")
    ap.add_argument("--max-fake-per-engine", type=int, default=0, help="cap per engine (0 = all)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    rows = [r for m in args.metadata for r in read_metadata(m)]
    for path, tag in ((args.real_csv, "real"), (args.fake_csv, "fake")):
        if path:
            rows += [{**r, "__label__": tag} for r in read_metadata(path)]
    if not args.metadata and not (args.real_csv or args.fake_csv):
        raise SystemExit("give --metadata <file> or --real-csv and --fake-csv")
    if not rows:
        raise SystemExit("metadata is empty")
    overrides = dict(kv.split("=", 1) for kv in args.col)
    cols = detect_columns(rows, overrides)
    norm = normalise(rows, cols)
    if args.inspect or not args.out:
        inspect(rows, cols, norm)
        if not args.out:
            return
    if not args.holdout_engines:
        raise SystemExit("--holdout-engines is required: name the generators to keep entirely out of training (see --inspect for the list).")
    manifest = build(norm, args.holdout_engines, args.max_real, args.max_fake_per_engine)
    args.out.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "videos"}, indent=1))
    if not manifest["identity_safe"]:
        print("WARNING: some videos have no identity information, so the same person may appear in several splits for those videos.")


if __name__ == "__main__":
    main()
