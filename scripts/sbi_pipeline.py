"""Training run 4: same data as model v2 (Celeb-DF + RTFS-10K), plus self-blended fakes and stronger degradation (training/sbi.py).

Because the data is the same as v2, any difference comes from the training recipe. FaceForensics++ is not used in training by either model,
so it serves as the unseen-method test. The result goes to ai-service/models_v4_sbi; the live model (models_v2) is never modified.
Stages with an existing output are skipped. Progress: <datasets>/sbi/sbi.log (raw output per stage in logs/).

Usage:  python scripts/sbi_pipeline.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AI = REPO / "ai-service"
PY = AI / ".venv" / "Scripts" / "python.exe"
DATA = Path(__import__("os").environ.get("TRUTHLENS_DATA", str(Path(__file__).resolve().parents[2] / "datasets")))
SBI, CELEB, RTFS, FF = DATA / "sbi", DATA / "celeb-df-v2", DATA / "stress-rtfs", DATA / "faceforensics"
USER_VIDEO = __import__("os").environ.get("TRUTHLENS_EXTRA_VIDEO", "")  # optional extra clip to score separately
T0 = time.time()


def say(stage: str, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {stage}: {msg}"
    print(line, flush=True)
    with open(SBI / "sbi.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(stage: str, cmd: list) -> None:
    say(stage, "started")
    t = time.time()
    env = {**os.environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1", "PYTHONIOENCODING": "utf-8"}
    with open(SBI / "logs" / f"{stage}.log", "w", encoding="utf-8") as out:
        rc = subprocess.run([str(c) for c in cmd], cwd=AI, stdout=out, stderr=subprocess.STDOUT, env=env).returncode
    if rc != 0:
        say(stage, f"FAILED (exit code {rc}); see logs/{stage}.log")
        sys.exit(rc)
    say(stage, f"done in {(time.time() - t) / 60:.1f} min")


def main() -> None:
    (SBI / "logs").mkdir(parents=True, exist_ok=True)
    v2, v4 = AI / "models_v2", AI / "models_v4_sbi"
    train_csv = RTFS / "merged" / "frames_v2.csv"
    celeb_csv, rtfs_csv, ff_csv = CELEB / "crops" / "frames.csv", RTFS / "crops" / "frames.csv", FF / "crops" / "frames.csv"
    say("pipeline", "started")

    if not (v4 / "test_report.json").exists():
        run("train", [PY, "-u", "-m", "training.train", "--frames-csv", train_csv, "--out-dir", v4, "--dataset-name", "celebdf+rtfs+sbi",
                      "--epochs-head", "3", "--epochs-partial", "8", "--batch-size", "16", "--accum", "2", "--workers", "4",
                      "--samples-per-epoch", "12000", "--patience", "3", "--seed", "42", "--sbi"])

    jobs = [
        ("eval_v4_celebdf", [PY, "-m", "training.evaluate", "--model-dir", v4, "--frames-csv", celeb_csv, "--split", "test",
                             "--name", "celebdf-v2-test", "--out", v4 / "eval_celebdf_test.json"]),
        ("eval_v4_rtfs", [PY, "-m", "training.evaluate", "--model-dir", v4, "--frames-csv", rtfs_csv, "--split", "test",
                          "--name", "rtfs-heldout-test", "--out", v4 / "eval_rtfs_test.json"]),
        ("eval_v4_ffpp", [PY, "-m", "training.evaluate", "--model-dir", v4, "--frames-csv", ff_csv, "--split", "test",
                          "--name", "ffpp-test", "--out", v4 / "eval_ffpp_test.json"]),
        ("per_method", [PY, "-m", "training.deepspeak_eval", "--manifest", FF / "ffpp_manifest.json", "--frames-csv",
                        FF / "merged" / "frames_v3.csv", "--domain", "ffpp", "--model", f"v2={v2}", "--model", f"v4={v4}",
                        "--out", SBI / "per_method_report.json"]),
        ("stress_v4", [PY, "-u", "-m", "training.stress_eval", "--model-dir", v4, "--manifest", RTFS / "stress_manifest.json",
                       "--videos-root", RTFS / "videos", "--name", "rtfs-10k-stress", "--out", v4 / "stress_report_rtfs.json",
                       *(["--extra", USER_VIDEO] if USER_VIDEO else [])]),
    ]
    for stage, cmd in jobs:
        if not Path(cmd[cmd.index("--out") + 1]).exists():
            run(stage, cmd)
    say("pipeline", f"COMPLETE in {(time.time() - T0) / 60:.0f} min")


if __name__ == "__main__":
    main()
