"""Training run 3 (FaceForensics++ edition): Celeb-DF + RTFS-10K + the downloaded FaceForensics++ c23 videos, with whole manipulation methods
held out for testing, then evaluation against model v2. Resumable: a stage is skipped when its output exists.

Stages: manifest -> extract -> merge -> train -> evaluate. Progress: <datasets>/faceforensics/ffpp.log (raw output per stage in logs/).
The existing models (ai-service/models = v1, models_v2 = v2) are never modified; the new one goes to ai-service/models_v3_ffpp.

Usage:  python scripts/faceforensics_pipeline.py [--holdout-methods NeuralTextures FaceShifter]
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
FF = DATA / "faceforensics"
CELEB, RTFS = DATA / "celeb-df-v2", DATA / "stress-rtfs"
USER_VIDEO = __import__("os").environ.get("TRUTHLENS_EXTRA_VIDEO", "")  # optional extra clip to score separately
T0 = time.time()


def say(stage: str, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {stage}: {msg}"
    print(line, flush=True)
    with open(FF / "ffpp.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(stage: str, cmd: list, cwd: Path = AI) -> None:
    say(stage, "started")
    t = time.time()
    env = {**__import__("os").environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1", "PYTHONIOENCODING": "utf-8"}
    with open(FF / "logs" / f"{stage}.log", "w", encoding="utf-8") as out:
        rc = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env).returncode
    if rc != 0:
        say(stage, f"FAILED (exit code {rc}); see logs/{stage}.log")
        sys.exit(rc)
    say(stage, f"done in {(time.time() - t) / 60:.1f} min")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--holdout-methods", nargs="+", default=["NeuralTextures", "FaceShifter"])
    args = ap.parse_args()
    (FF / "logs").mkdir(parents=True, exist_ok=True)
    manifest, root, crops, merged = FF / "ffpp_manifest.json", FF / "ff", FF / "crops", FF / "merged"
    v2, v3 = AI / "models_v2", AI / "models_v3_ffpp"
    say("pipeline", f"started, held-out methods: {args.holdout_methods}")

    if not manifest.exists():
        run("manifest", [PY, "-m", "training.faceforensics", "--root", root, "--splits", FF / "splits", "--holdout-methods", *args.holdout_methods, "--out", manifest])
    if not (crops / "frames.csv").exists():
        run("extract", [PY, "-m", "training.extract_frames", "--manifest", manifest, "--root", root, "--out", crops, "--frames", "8", "--workers", "6"])
        s = json.loads((crops / "extract_summary.json").read_text())
        say("extract", f"{s['crops']} crops, {s['frames_without_face']} frames without a face, {s['videos_failed']} videos failed")

    celeb_csv, rtfs_csv, ff_csv = CELEB / "crops" / "frames.csv", RTFS / "crops" / "frames.csv", crops / "frames.csv"
    if not (merged / "frames_v3.csv").exists():
        merged.mkdir(exist_ok=True)
        run("merge", [PY, "-m", "training.merge_frames", "--inputs", f"celebdf={celeb_csv}", f"rtfs={rtfs_csv}", f"ffpp={ff_csv}", "--out", merged / "frames_v3.csv"])
        versions = {json.loads(p.read_text())["preprocessing_version"] for p in (CELEB / "crops" / "extract_summary.json", RTFS / "crops" / "extract_summary.json", crops / "extract_summary.json")}
        assert len(versions) == 1, f"preprocessing versions differ: {versions}"
        (merged / "extract_summary.json").write_text(json.dumps({"preprocessing_version": versions.pop(), "manifest_sha256": "celebdf+rtfs+ffpp"}))

    if not (v3 / "test_report.json").exists():
        run("train", [PY, "-u", "-m", "training.train", "--frames-csv", merged / "frames_v3.csv", "--out-dir", v3, "--dataset-name", "celebdf+rtfs+ffpp",
                      "--epochs-head", "3", "--epochs-partial", "8", "--batch-size", "16", "--accum", "2", "--workers", "4",
                      "--samples-per-epoch", "12000", "--patience", "3", "--seed", "42"])

    jobs = [
        ("eval_v3_celebdf", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", celeb_csv, "--split", "test", "--name", "celebdf-v2-test", "--out", v3 / "eval_celebdf_test.json"]),
        ("eval_v3_rtfs", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", rtfs_csv, "--split", "test", "--name", "rtfs-heldout-test", "--out", v3 / "eval_rtfs_test.json"]),
        ("eval_v3_ffpp", [PY, "-m", "training.evaluate", "--model-dir", v3, "--frames-csv", ff_csv, "--split", "test", "--name", "ffpp-test", "--out", v3 / "eval_ffpp_test.json"]),
        ("eval_v2_ffpp", [PY, "-m", "training.evaluate", "--model-dir", v2, "--frames-csv", ff_csv, "--split", "test", "--name", "ffpp-test", "--out", v2 / "eval_ffpp_test.json"]),
        ("per_method", [PY, "-m", "training.deepspeak_eval", "--manifest", manifest, "--frames-csv", merged / "frames_v3.csv", "--domain", "ffpp",
                        "--model", f"v2={v2}", "--model", f"v3={v3}", "--out", FF / "per_method_report.json"]),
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
