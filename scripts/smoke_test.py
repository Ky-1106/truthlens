"""End-to-end smoke test for a RUNNING TruthLens stack (standard library only).

For every sample given (image, video, PDF) it: uploads with consent, polls until the job finishes, checks the result is
internally consistent, downloads the JSON and PDF reports, verifies the JSON fingerprint, checks the history list, deletes the
analysis and confirms it (and its report) is gone. Everything it creates is deleted.

Usage:
  python scripts/smoke_test.py [--base http://localhost:8081] [--image a.jpg] [--video b.mp4] [--pdf c.pdf]
With no samples it uploads one small synthetic PNG (no face, so it is expected to finish with an unscored result).
Exit code 0 = every check passed.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import mimetypes
import struct
import sys
import time
import uuid
import zlib
from pathlib import Path
from urllib.parse import urlparse

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    return ok


def synthetic_png(w: int = 64, h: int = 64) -> bytes:
    raw = b"".join(b"\x00" + b"\x80\x40\xc0" * w for _ in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Client:
    def __init__(self, base: str) -> None:
        u = urlparse(base)
        self.host, self.port = u.hostname, u.port or 80

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=120)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            r = conn.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            conn.close()

    def upload(self, content: bytes, filename: str, ctype: str):
        b = "----smoke" + uuid.uuid4().hex
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
                + content + b"\r\n"
                + f'--{b}\r\nContent-Disposition: form-data; name="consent"\r\n\r\ntrue\r\n--{b}--\r\n'.encode())
        return self.request("POST", "/api/v1/analyses", body, {"Content-Type": f"multipart/form-data; boundary={b}"})


def run_sample(c: Client, label: str, content: bytes, filename: str, ctype: str, expect_score: bool) -> None:
    t0 = time.time()
    status, _, raw = c.upload(content, filename, ctype)
    if not check(f"[{label}] upload accepted", status == 201, str(status)):
        return
    created = json.loads(raw)
    aid = created["analysisId"]
    try:
        data = created
        deadline = time.time() + 240
        while data["status"] in ("QUEUED", "PROCESSING") and time.time() < deadline:
            time.sleep(1.5)
            s, _, raw = c.request("GET", f"/api/v1/analyses/{aid}")
            if s != 200:
                break
            data = json.loads(raw)
        check(f"[{label}] job finished", data["status"] == "COMPLETED", f"{data['status']} in {time.time() - t0:.1f}s")
        if data["status"] != "COMPLETED":
            return
        mode = data.get("inferenceMode")
        check(f"[{label}] real model in use (not MOCK)", mode == "MODEL", str(mode))
        check(f"[{label}] result carries model version and a disclaimer notice", bool(data.get("modelVersion")) and bool(data.get("notice")))
        if expect_score:
            ts = data.get("truthScore")
            check(f"[{label}] score is within 0-100", ts is not None and 0.0 <= ts <= 100.0, str(ts))
            check(f"[{label}] some items were scored", (data.get("itemsScored") or 0) > 0, str(data.get("itemsScored")))
        else:
            check(f"[{label}] no-face media is reported as unscored, not given a made-up score", data.get("truthScore") is None, str(data.get("truthScore")))

        s, h, raw = c.request("GET", f"/api/v1/analyses/{aid}/report?format=json")
        ok = s == 200
        check(f"[{label}] JSON report downloads", ok, str(s))
        if ok:
            doc = json.loads(raw)
            compact = json.dumps(doc["report"], separators=(",", ":"), ensure_ascii=False)
            digest = hashlib.sha256(compact.encode("utf-8")).hexdigest()
            check(f"[{label}] JSON report fingerprint verifies", digest == doc["integrity"]["digest"])
        s, h, raw = c.request("GET", f"/api/v1/analyses/{aid}/report?format=pdf")
        check(f"[{label}] PDF report downloads and is a PDF", s == 200 and raw[:5] == b"%PDF-" and len(raw) > 2000, f"{s}, {len(raw)} bytes")

        s, _, raw = c.request("GET", "/api/v1/analyses?limit=100")
        listed = s == 200 and any(a["analysisId"] == aid for a in json.loads(raw))
        check(f"[{label}] appears in history", listed)
    finally:
        s, _, _ = c.request("DELETE", f"/api/v1/analyses/{aid}")
        check(f"[{label}] delete succeeds", s in (200, 204), str(s))
        s, _, _ = c.request("GET", f"/api/v1/analyses/{aid}")
        check(f"[{label}] analysis is gone after delete", s == 404, str(s))
        s, _, _ = c.request("GET", f"/api/v1/analyses/{aid}/report?format=json")
        check(f"[{label}] report is gone after delete", s in (404, 409), str(s))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8081")
    ap.add_argument("--image")
    ap.add_argument("--video")
    ap.add_argument("--pdf")
    args = ap.parse_args()
    c = Client(args.base)

    s, _, raw = c.request("GET", "/api/v1/health")
    health = json.loads(raw) if s == 200 else {}
    check("backend and AI service are up", health.get("status") == "UP" and health.get("aiService", {}).get("modelLoaded") is True, str(health.get("status")))
    if health.get("status") != "UP":
        print("Stack is not healthy; stopping.")
        return 1

    samples = []
    if args.image:
        p = Path(args.image)
        samples.append(("image", p.read_bytes(), p.name, mimetypes.guess_type(p.name)[0] or "image/jpeg", True))
    if args.video:
        p = Path(args.video)
        samples.append(("video", p.read_bytes(), p.name, mimetypes.guess_type(p.name)[0] or "video/mp4", True))
    if args.pdf:
        p = Path(args.pdf)
        samples.append(("pdf", p.read_bytes(), p.name, "application/pdf", True))
    if not samples:
        samples.append(("synthetic-png", synthetic_png(), "synthetic.png", "image/png", False))
    for label, content, name, ctype, expect in samples:
        run_sample(c, label, content, name, ctype, expect)

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    for n in failed:
        print("FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
