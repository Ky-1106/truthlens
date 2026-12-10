"""Abuse-case probe for a RUNNING TruthLens backend (standard library only). Safe to run: it only uploads small synthetic files,
and deletes everything it created. Exit code 0 = every check passed.

Usage:  python scripts/security_probe.py [--base http://localhost:8081] [--skip-rate-limit]
"""

from __future__ import annotations

import argparse
import http.client
import json
import struct
import sys
import time
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse


def png(w: int = 16, h: int = 16) -> bytes:
    raw = b"".join(b"\x00" + b"\x80\x40\xc0" * w for _ in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def png_bomb(w: int = 40000, h: int = 40000) -> bytes:
    """A few hundred bytes that CLAIM to be a 1.6-gigapixel image (a decompression bomb)."""
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" * 64)) + chunk(b"IEND", b""))


class Client:
    def __init__(self, base: str) -> None:
        u = urlparse(base)
        self.host, self.port = u.hostname, u.port or 80

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            r = conn.getresponse()
            data = r.read()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, data
        finally:
            conn.close()

    def upload(self, content: bytes, filename: str, consent: str | None = "true", ctype: str = "image/png", field: str = "file"):
        b = "----probe" + uuid.uuid4().hex
        parts = []
        if field:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + content + b"\r\n")
        if consent is not None:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="consent"\r\n\r\n{consent}\r\n'.encode())
        body = b"".join(parts) + f"--{b}--\r\n".encode()
        return self.request("POST", "/api/v1/analyses", body, {"Content-Type": f"multipart/form-data; boundary={b}"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8081")
    ap.add_argument("--skip-rate-limit", action="store_true")
    args = ap.parse_args()
    c = Client(args.base)
    created: list[str] = []
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)

    def track(resp) -> dict:
        try:
            d = json.loads(resp[2])
            if isinstance(d, dict) and "analysisId" in d:
                created.append(d["analysisId"])
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}

    # ---- upload validation -------------------------------------------------------------------------------------
    r = c.upload(png(), "ok.png"); d = track(r)
    check("valid PNG accepted", r[0] == 201 and d.get("status") in ("QUEUED", "PROCESSING", "COMPLETED"), str(r[0]))

    r = c.upload(png(), "../../../etc/passwd.png"); d = track(r)
    check("path traversal in file name is neutralised", r[0] == 201 and "/" not in d.get("originalFilename", "/") and ".." not in d.get("originalFilename", ".."), d.get("originalFilename", ""))

    r = c.upload(png(), "<script>alert(1)</script>.png"); d = track(r)
    check("HTML/script in file name is neutralised", r[0] == 201 and "<" not in d.get("originalFilename", "<") and r[1].get("content-type", "").startswith("application/json"), d.get("originalFilename", ""))

    r = c.upload(png(), "x'; DROP TABLE analysis;--.png"); d = track(r)
    after = c.request("GET", "/api/v1/analyses?limit=5")
    check("SQL-injection-style file name is harmless (history still works)", r[0] == 201 and after[0] == 200, f"{r[0]}/{after[0]}")

    r = c.upload(png(), "a%0d%0aX-Injected: 1.png")
    check("header injection through the file name does not add response headers", "x-injected" not in r[1], str(r[0]))
    track(r)

    r = c.upload(png_bomb(), "bomb.png"); t = time.time()
    check("decompression-bomb image (1.6 gigapixels in a few hundred bytes) rejected before decoding", r[0] == 422 and b"LIMIT_EXCEEDED" in r[2], f"{r[0]}")

    r = c.upload(b"MZ" + b"\x00" * 300, "photo.png")
    check("executable renamed to .png rejected", r[0] == 415, str(r[0]))

    r = c.upload(b"GIF89a" + b"\x00" * 100, "a.gif", ctype="image/gif")
    check("GIF rejected (out of scope for V1)", r[0] == 415, str(r[0]))

    r = c.upload(png(), "a.png", ctype="application/pdf")
    check("declared type that contradicts the content rejected", r[0] == 415, str(r[0]))

    r = c.upload(b"", "empty.png")
    check("empty file rejected", r[0] == 400, str(r[0]))

    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (21 * 1024 * 1024)
    r = c.upload(big, "big.png")
    check("21 MB image rejected by the size limit", r[0] == 413, str(r[0]))

    r = c.upload(png(), "a.png", consent=None)
    check("upload without consent rejected", r[0] == 400 and b"CONSENT_REQUIRED" in r[2], str(r[0]))

    r = c.upload(png(), "a.png", consent="yes please")
    check("malformed consent value rejected (not treated as true)", r[0] == 400, str(r[0]))

    r = c.upload(png(), "a.png", field="")
    check("missing file part rejected", r[0] == 400, str(r[0]))

    # ---- identifiers, methods, hidden endpoints ----------------------------------------------------------------
    for path in ("/api/v1/analyses/not-a-uuid", "/api/v1/analyses/..%2F..%2Fetc%2Fpasswd", f"/api/v1/analyses/{uuid.uuid4()}"):
        r = c.request("GET", path)
        check(f"bad or unknown id is a clean client error: {path[:46]}", r[0] in (400, 404), str(r[0]))

    for method in ("PUT", "PATCH", "TRACE"):
        r = c.request(method, "/api/v1/analyses")
        check(f"{method} on the collection is refused", r[0] in (400, 404, 405), str(r[0]))

    for path in ("/actuator", "/actuator/env", "/h2-console", "/swagger-ui.html", "/v3/api-docs", "/.env", "/api/v1/internal/inference", "/internal/v1/inference"):
        r = c.request("GET", path)
        check(f"hidden/administrative endpoint not exposed: {path}", r[0] in (401, 403, 404, 405), str(r[0]))

    r = c.request("GET", "/api/v1/analyses/" + "a" * 20000)
    check("20 KB URL path does not cause a server error", r[0] < 500, str(r[0]))

    aid = created[0] if created else str(uuid.uuid4())
    r = c.request("GET", f"/api/v1/analyses/{aid}/report?format=../../etc/passwd")
    check("report format parameter is validated", r[0] == 400, str(r[0]))
    r = c.request("GET", f"/api/v1/analyses/{aid}/file")
    check("the original uploaded file is never served", r[0] in (404, 405), str(r[0]))

    # ---- response hygiene --------------------------------------------------------------------------------------
    r = c.request("GET", "/api/v1/health")
    h = r[1]
    check("X-Content-Type-Options: nosniff on API responses", h.get("x-content-type-options") == "nosniff", h.get("x-content-type-options", "missing"))
    check("Cache-Control: no-store on API responses", "no-store" in h.get("cache-control", ""), h.get("cache-control", "missing"))
    check("Content-Security-Policy restricts API responses", "default-src 'none'" in h.get("content-security-policy", ""), h.get("content-security-policy", "missing"))
    check("Referrer-Policy: no-referrer", h.get("referrer-policy") == "no-referrer", h.get("referrer-policy", "missing"))
    check("no server version disclosed", "tomcat" not in h.get("server", "").lower() and "spring" not in h.get("x-powered-by", "").lower(), h.get("server", "none"))

    r = c.request("GET", f"/api/v1/analyses/{uuid.uuid4()}")
    body = r[2].decode("utf-8", "replace")
    keys = set(json.loads(body).keys()) if body.startswith("{") else set()
    check("error body is structured and leaks no stack trace or path", keys == {"requestId", "code", "message", "timestamp"} and "Exception" not in body and ":\\" not in body and "at com." not in body, ",".join(sorted(keys)))

    r = c.request("OPTIONS", "/api/v1/analyses", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    check("foreign website origin gets no CORS allowance", "access-control-allow-origin" not in r[1], str(r[0]))

    # ---- load and abuse ----------------------------------------------------------------------------------------
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: c.request("GET", "/api/v1/health")[0], range(40)))
    check("40 concurrent health requests, no server errors", all(x < 500 for x in codes), f"{sum(1 for x in codes if x == 200)} x 200")

    if not args.skip_rate_limit:
        time.sleep(1)
        with ThreadPoolExecutor(8) as pool:
            ups = list(pool.map(lambda i: c.upload(png(), f"flood{i}.png"), range(45)))
        for u in ups:
            track(u)
        statuses = [u[0] for u in ups]
        check("upload flood is rate limited (HTTP 429 with a clear code)", 429 in statuses and any(b"RATE_LIMITED" in u[2] for u in ups if u[0] == 429),
              f"{statuses.count(201)} accepted, {statuses.count(429)} limited")
        check("no server errors during the flood", all(s < 500 for s in statuses), str(sorted(set(statuses))))

    # ---- clean up -----------------------------------------------------------------------------------------------
    for a in created:
        c.request("DELETE", f"/api/v1/analyses/{a}")
    left = json.loads(c.request("GET", "/api/v1/analyses?limit=100")[2]) if created else []
    check("probe cleaned up everything it created", not any(x["analysisId"] in created for x in left), f"{len(created)} created")

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    for n in failed:
        print("FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
