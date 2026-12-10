# Performance (measured 2026-11-17)

Command: `python scripts/benchmark.py --image ... --video ... --pdf ... --runs 5 --concurrency 3`.
Time is wall-clock from upload to a COMPLETED result, including queueing, inference, explanations for the top items and storing
the result. One un-timed warm-up run precedes each sample, so model load time is not included (the first request after a start is slower).

## Hardware and software

AMD Ryzen 7 3750H (4 cores / 8 threads), about 10 GB RAM, NVIDIA GTX 1650 (4 GB), driver 610.91, Windows 11, PyTorch 2.5.1+cu121,
FP32 (FP16 was measured 3x slower on this GPU). Model `hybrid-effb0-vitb16-ae7dc65c66`. Other programs were closed; the laptop was on mains power.

## Results (5 runs each)

| Sample | Size | Median | p95 | Min | Max | Completed |
|---|---|---|---|---|---|---|
| Image (one face, PNG) | 55 KB | 0.54 s | 0.56 s | 0.54 s | 0.56 s | 5 / 5 |
| Video (16 sampled frames, MP4) | 2.9 MB | 5.78 s | 6.05 s | 5.54 s | 6.05 s | 5 / 5 |
| PDF (3 pages with faces) | 448 KB | 1.31 s | 1.32 s | 1.31 s | 1.32 s | 5 / 5 |

Model forward pass alone (batch 1, from `models_v2/test_report.json`): median 49.9 ms, p95 55.6 ms.

Concurrency: 6 image jobs submitted 3 at a time all completed in 1.3 s wall-clock (slowest 0.8 s). The GPU runs one job at a time, so concurrent jobs queue rather than slow each other down.

## What this does not show

* One sample per type. A video with more faces or a PDF with many more pages takes proportionally longer (frames are capped at 16 and PDF pages at 10, so the cost is bounded).
* Larger images and videos near the upload limits (image 20 MB, video 100 MB / 120 s) were not timed; decoding adds time before inference.
* Cold start (first request after the AI service starts) was not measured separately; expect a few extra seconds for CUDA initialisation.
* Different laptops will differ, and CPU-only machines will be several times slower.
