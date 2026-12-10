"""Verify the fingerprint of a TruthLens JSON report, independently of the TruthLens software.

The report file is {"report": {...}, "integrity": {"algorithm": "SHA-256", "digest": "<hex>"}}. The digest is the SHA-256 of the
UTF-8 bytes of the COMPACT JSON serialisation of the "report" object (no whitespace, fields in the order they appear in the file).
Any change to the report content changes the digest.

Usage:  python scripts/verify_report.py truthlens-report-xxxxxxxx.json
Exit code 0 = fingerprint matches, 1 = mismatch or unreadable file.
"""

from __future__ import annotations

import hashlib
import json
import sys


def verify(path: str) -> bool:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)  # json keeps the field order of the file
    claimed = data["integrity"]["digest"]
    if data["integrity"].get("algorithm") != "SHA-256":
        print("Unsupported algorithm:", data["integrity"].get("algorithm"))
        return False
    compact = json.dumps(data["report"], separators=(",", ":"), ensure_ascii=False)
    actual = hashlib.sha256(compact.encode("utf-8")).hexdigest()
    print("claimed :", claimed)
    print("computed:", actual)
    print("MATCH: the report content is unchanged." if actual == claimed else "MISMATCH: the report content was changed or is not a valid TruthLens report.")
    return actual == claimed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    try:
        sys.exit(0 if verify(sys.argv[1]) else 1)
    except (OSError, KeyError, ValueError) as exc:
        print("Could not read the report:", type(exc).__name__)
        sys.exit(1)
