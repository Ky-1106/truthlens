"""Second training run: Celeb-DF + RTFS-10K, then evaluation against the first model. Resumable, stage by stage.

Stages: download -> extract -> merge -> train -> evaluate. A finished stage is skipped on re-run (its output file exists).
Progress goes to <datasets>/stress-rtfs/option2.log as '[HH:MM:SS] <stage>: <message>' lines; each stage's raw output goes to
<datasets>/stress-rtfs/logs/<stage>.log. The first model (ai-service/models) is never modified; the new one goes to ai-service/models_v2.

Usage (from anywhere):  python scripts/option2_pipeline.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AI = REPO / "ai-service"
PY = AI / ".venv" / "Scripts" / "python.exe"
DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[2] / "datasets")))
RTFS = DATA / "stress-rtfs"
CELEB = DATA / "celeb-df-v2"
USER_VIDEO = __import__("os").environ.get("TRUTHLENS_EXTRA_VIDEO", "")  # optional extra clip to score separately
LOG = RTFS / "option2.log"
(RTFS / "logs").mkdir(parents=True, exist_ok=True)
T0 = time.time()


def say(stage: str, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {stage}: {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(stage: str, cmd: list[str], cwd: Path = AI) -> None:
    say(stage, "started")
    t = time.time()
    env = {**__import__("os").environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1", "PYTHONIOENCODING": "utf-8"}
    with open(RTFS / "logs" / f"{stage}.log", "w", encoding="utf-8") as out:
        rc = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env).returncode
    if rc != 0:
        say(stage, f"FAILED (exit code {rc}); see logs/{stage}.log")
        sys.exit(rc)
    say(stage, f"done in {(time.time() - t) / 60:.1f} min")


def main() -> None:
    say("pipeline", "started")
    manifest = RTFS / "rtfs_train_manifest.json"
    videos = RTFS / "videos"
    crops = RTFS / "crops"
    merged = RTFS / "merged"
    v2 = AI / "models_v2"

    # 1. download (resumable: complete files are skipped)
    run("download", [sys.executable, REPO / "scripts" / "rtfs_download.py", "--manifest", manifest, "--out", videos, "--cap-gb", "4"], cwd=REPO)

    # 2. face crops, 8 frames per video, same recipe as the first run
    if not (crops / "frames.csv").exists():
        run("extract", [PY, "-m", "training.extract_frames", "--manifest", manifest, "--root", videos, "--out", crops,
                        "--frames", "8", "--workers", "6"])
        s = json.loads((crops / "extract_summary.json").read_text())
        say("extract", f"{s['crops']} crops, {s['frames_without_face']} frames without a face, {s['videos_failed']} videos failed")

    # 3. merge with Celeb-DF crops, tag domains
    if not (merged / "frames_v2.csv").exists():
        merged.mkdir(exist_ok=True)
        run("merge", [PY, "-m", "training.merge_frames", "--inputs", f"celebdf={CELEB / 'crops' / 'frames.csv'}",
                      f"rtfs={crops / 'frames.csv'}", "--out", merged / "frames_v2.csv"])
        celeb_sum = json.loads((CELEB / "crops" / "extract_summary.json").read_text())
        rtfs_sum = json.loads((crops / "extract_summary.json").read_text())
        assert celeb_sum["preprocessing_version"] == rtfs_sum["preprocessing_version"], "preprocessing versions differ"
        (merged / "extract_summary.json").write_text(json.dumps({
            "preprocessing_version": celeb_sum["preprocessing_version"],
            "manifest_sha256": celeb_sum["manifest_sha256"][:16] + "+" + rtfs_sum["manifest_sha256"][:16]}))

    # 4. train from ImageNet weights with the SAME recipe as v1 (only the data differs), more partial epochs for the larger set
    if not (v2 / "test_report.json").exists():
        run("train", [PY, "-u", "-m", "training.train", "--frames-csv", merged / "frames_v2.csv", "--out-dir", v2,
                      "--dataset-name", "celebdf+rtfs", "--epochs-head", "3", "--epochs-partial", "8", "--batch-size", "16",
                      "--accum", "2", "--workers", "4", "--samples-per-epoch", "12000", "--patience", "3", "--seed", "42"])

    # 5. evaluation: v2 vs v1 on identical data
    celeb_csv, rtfs_csv = CELEB / "crops" / "frames.csv", crops / "frames.csv"
    jobs = [
        ("eval_v2_celebdf", [PY, "-m", "training.evaluate", "--model-dir", v2, "--frames-csv", celeb_csv, "--split", "test",
                             "--name", "celebdf-v2-test", "--out", v2 / "eval_celebdf_test.json"]),
        ("eval_v2_rtfs", [PY, "-m", "training.evaluate", "--model-dir", v2, "--frames-csv", rtfs_csv, "--split", "test",
                          "--name", "rtfs-heldout-test", "--out", v2 / "eval_rtfs_test.json"]),
        ("eval_v1_rtfs", [PY, "-m", "training.evaluate", "--model-dir", AI / "models", "--frames-csv", rtfs_csv, "--split", "test",
                          "--name", "rtfs-heldout-test", "--out", AI / "models" / "eval_rtfs_test_v1.json"]),
        ("stress_v2", [PY, "-u", "-m", "training.stress_eval", "--model-dir", v2, "--manifest", RTFS / "stress_manifest.json",
                       "--videos-root", videos, "--name", "rtfs-10k-stress", "--out", v2 / "stress_report_rtfs.json",
                       *(["--extra", USER_VIDEO] if USER_VIDEO else [])]),
    ]
    for stage, cmd in jobs:
        out_file = Path(cmd[cmd.index("--out") + 1])
        if not out_file.exists():
            run(stage, cmd)
    say("pipeline", f"COMPLETE in {(time.time() - T0) / 60:.0f} min")


if __name__ == "__main__":
    main()
