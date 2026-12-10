"""Third training run: Celeb-DF + RTFS-10K + a DeepSpeak subset with whole generators held out, then evaluation against model v2.

Stages (resumable: a stage is skipped when its output exists):
  manifest -> download -> extract -> merge -> train -> evaluate
Progress goes to <datasets>/deepspeak/deepspeak.log; raw output of each stage to <datasets>/deepspeak/logs/<stage>.log.
The existing models (ai-service/models = v1, models_v2 = v2) are never modified; the new model goes to ai-service/models_v3.

Safety: the download stage stops after printing the size unless --confirm-download is given AND the size is within --cap-gb.
Run it with the AI service virtual environment's Python (needs huggingface_hub; log in to Hugging Face yourself first).

Usage:
  1. python scripts/deepspeak_download.py --metadata-only --out <datasets>\\deepspeak\\meta --confirm      # annotations-*.csv (about 2 MB)
  2. python scripts/deepspeak_pipeline.py --real-csv <meta>\\annotations-real.csv --fake-csv <meta>\\annotations-fake.csv \\
        --holdout-engines memo liveportrait --max-real 400 --max-fake-per-engine 80 --cap-gb 2
     (indexes the zips, builds the manifest, prints the transfer size and STOPS before downloading)
  3. same command plus --confirm-download                  # downloads only the chosen videos, extracts, trains, evaluates
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AI = REPO / "ai-service"
PY = AI / ".venv" / "Scripts" / "python.exe"
DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[2] / "datasets")))
DS = DATA / "deepspeak"
CELEB, RTFS = DATA / "celeb-df-v2", DATA / "stress-rtfs"
USER_VIDEO = __import__("os").environ.get("TRUTHLENS_EXTRA_VIDEO", "")  # optional extra clip to score separately
T0 = time.time()


def say(stage: str, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {stage}: {msg}"
    print(line, flush=True)
    with open(DS / "deepspeak.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(stage: str, cmd: list, cwd: Path = AI) -> None:
    say(stage, "started")
    t = time.time()
    env = {**__import__("os").environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1", "PYTHONIOENCODING": "utf-8"}
    with open(DS / "logs" / f"{stage}.log", "w", encoding="utf-8") as out:
        rc = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env).returncode
    if rc != 0:
        say(stage, f"FAILED (exit code {rc}); see logs/{stage}.log")
        sys.exit(rc)
    say(stage, f"done in {(time.time() - t) / 60:.1f} min")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--metadata", type=Path, action="append", default=[], help="one metadata file with real and fake rows")
    ap.add_argument("--real-csv", type=Path, help="annotations-real.csv")
    ap.add_argument("--fake-csv", type=Path, help="annotations-fake.csv")
    ap.add_argument("--holdout-engines", nargs="+", required=True)
    ap.add_argument("--max-real", type=int, default=400)
    ap.add_argument("--max-fake-per-engine", type=int, default=80)
    ap.add_argument("--cap-gb", type=float, default=2.0)
    ap.add_argument("--col", action="append", default=[], help="column override KEY=COLUMN for training.deepspeak")
    ap.add_argument("--confirm-download", action="store_true")
    args = ap.parse_args()

    (DS / "logs").mkdir(parents=True, exist_ok=True)
    manifest, videos, crops, merged, v3 = DS / "deepspeak_manifest.json", DS / "videos", DS / "crops", DS / "merged", AI / "models_v3"
    v2 = AI / "models_v2"
    say("pipeline", "started")

    if not manifest.exists():
        cmd = [PY, "-m", "training.deepspeak", "--holdout-engines", *args.holdout_engines,
               "--max-real", args.max_real, "--max-fake-per-engine", args.max_fake_per_engine, "--out", manifest]
        for m in args.metadata:
            cmd += ["--metadata", m]
        if args.real_csv:
            cmd += ["--real-csv", args.real_csv]
        if args.fake_csv:
            cmd += ["--fake-csv", args.fake_csv]
        for c in args.col:
            cmd += ["--col", c]
        run("manifest", cmd)

    dl = [PY, REPO / "scripts" / "deepspeak_download.py", "--manifest", manifest, "--out", videos, "--cap-gb", args.cap_gb]
    if not (crops / "frames.csv").exists():
        if not (DS / "zip_index.json").exists():
            run("zip_index", [PY, REPO / "scripts" / "deepspeak_download.py", "--zip-index", "--out", DS])  # reads only the zip tables of contents
        if not args.confirm_download:
            run("download_size", dl)  # dry run: prints the size, downloads nothing
            say("pipeline", "STOPPED before downloading. Check logs/download_size.log, then re-run with --confirm-download.")
            return
        run("download", dl + ["--confirm"])
        run("extract", [PY, "-m", "training.extract_frames", "--manifest", manifest, "--root", videos, "--out", crops, "--frames", "8", "--workers", "6"])
        s = json.loads((crops / "extract_summary.json").read_text())
        say("extract", f"{s['crops']} crops, {s['frames_without_face']} frames without a face, {s['videos_failed']} videos failed")

    celeb_csv, rtfs_csv, ds_csv = CELEB / "crops" / "frames.csv", RTFS / "crops" / "frames.csv", crops / "frames.csv"
    if not (merged / "frames_v3.csv").exists():
        merged.mkdir(exist_ok=True)
        run("merge", [PY, "-m", "training.merge_frames", "--inputs", f"celebdf={celeb_csv}", f"rtfs={rtfs_csv}", f"deepspeak={ds_csv}", "--out", merged / "frames_v3.csv"])
        versions = {json.loads(p.read_text())["preprocessing_version"] for p in (CELEB / "crops" / "extract_summary.json", RTFS / "crops" / "extract_summary.json", crops / "extract_summary.json")}
        assert len(versions) == 1, f"preprocessing versions differ: {versions}"
        (merged / "extract_summary.json").write_text(json.dumps({"preprocessing_version": versions.pop(), "manifest_sha256": "celebdf+rtfs+deepspeak"}))

    if not (v3 / "test_report.json").exists():
        run("train", [PY, "-u", "-m", "training.train", "--frames-csv", merged / "frames_v3.csv", "--out-dir", v3, "--dataset-name", "celebdf+rtfs+deepspeak",
                      "--epochs-head", "3", "--epochs-partial", "8", "--batch-size", "16", "--accum", "2", "--workers", "4",
                      "--samples-per-epoch", "12000", "--patience", "3", "--seed", "42"])

    jobs = [
        ("eval_v3_celebdf", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", celeb_csv, "--split", "test", "--name", "celebdf-v2-test", "--out", v3 / "eval_celebdf_test.json"]),
        ("eval_v3_rtfs", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", rtfs_csv, "--split", "test", "--name", "rtfs-heldout-test", "--out", v3 / "eval_rtfs_test.json"]),
        ("eval_v3_deepspeak", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", ds_csv, "--split", "test", "--name", "deepspeak-test", "--out", v3 / "eval_deepspeak_test.json"]),
        ("eval_v2_deepspeak", [PY, "-m", "training.evaluate", "--model-dir", v2, "--frames-csv", ds_csv, "--split", "test", "--name", "deepspeak-test", "--out", v2 / "eval_deepspeak_test.json"]),
        ("per_generator", [PY, "-m", "training.deepspeak_eval", "--manifest", manifest, "--frames-csv", merged / "frames_v3.csv", "--domain", "deepspeak",
                           "--model", f"v2={v2}", "--model", f"v3={v3}", "--out", DS / "per_generator_report.json"]),
        ("stress_v3", [PY, "-u", "-m", "training.stress_eval", "--model-dir", v3, "--manifest", RTFS / "stress_manifest.json", "--videos-root", RTFS / "videos",
                       "--name", "rtfs-10k-stress", "--out", v3 / "stress_report_rtfs.json", *(["--extra", USER_VIDEO] if USER_VIDEO else [])]),
    ]
    for stage, cmd in jobs:
        out_file = Path(cmd[cmd.index("--out") + 1])
        if not out_file.exists():
            run(stage, cmd)
    say("pipeline", f"COMPLETE in {(time.time() - T0) / 60:.0f} min")


if __name__ == "__main__":
    main()
