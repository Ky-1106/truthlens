"""Check the exact versions of the project's dependencies against the public OSV vulnerability database (https://osv.dev).

Only package names and versions are sent (public information, nothing about this project's data). Covers:
  * npm  : extension/package-lock.json (all packages, including dev tools)
  * PyPI : the packages INSTALLED in ai-service/.venv
  * Maven: backend-java dependencies (run `mvn dependency:list -DoutputFile=target/deps.txt` first; skipped if missing)

Usage:  python scripts/dependency_audit.py            (exit code 0 = no known vulnerabilities, 1 = findings)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.osv.dev/v1"


def _retry(fn, attempts: int = 4):
    for i in range(attempts):
        try:
            return fn()
        except OSError:  # URLError, timeouts and connection resets are all OSError subclasses
            if i == attempts - 1:
                raise
            time.sleep(2 * (i + 1))


def post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(f"{API}{path}", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    return _retry(lambda: json.load(urllib.request.urlopen(req, timeout=40)))


def get(path: str) -> dict:
    return _retry(lambda: json.load(urllib.request.urlopen(f"{API}{path}", timeout=40)))


def npm_packages() -> list[tuple[str, str]]:
    lock = json.loads((ROOT / "extension" / "package-lock.json").read_text(encoding="utf-8"))
    out = []
    for path, meta in lock.get("packages", {}).items():
        if path and "version" in meta:
            out.append((path.split("node_modules/")[-1], meta["version"]))
    return sorted(set(out))


def pypi_packages() -> list[tuple[str, str]]:
    py = ROOT / "ai-service" / ".venv" / "Scripts" / "python.exe"
    raw = subprocess.run([str(py), "-m", "pip", "list", "--format=json"], capture_output=True, text=True).stdout
    return sorted({(p["name"], re.sub(r"\+.*$", "", p["version"])) for p in json.loads(raw)})


def maven_packages() -> list[tuple[str, str]]:
    f = ROOT / "backend-java" / "target" / "deps.txt"
    if not f.exists():
        return []
    out = set()
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s+([\w.\-]+):([\w.\-]+):jar:([\w.\-]+):(compile|runtime|provided)", line)
        if m:
            out.add((f"{m.group(1)}:{m.group(2)}", m.group(3)))
    return sorted(out)


def audit(ecosystem: str, packages: list[tuple[str, str]]) -> list[tuple[str, str, str, str]]:
    findings = []
    for start in range(0, len(packages), 500):
        batch = packages[start:start + 500]
        res = post("/querybatch", {"queries": [{"package": {"name": n, "ecosystem": ecosystem}, "version": v} for n, v in batch]})
        for (name, version), r in zip(batch, res["results"]):
            for vuln in r.get("vulns", []):
                try:
                    detail = get(f"/vulns/{vuln['id']}")
                except OSError:
                    detail = {}  # the finding still counts even if its description could not be fetched
                sev = detail.get("database_specific", {}).get("severity", "") or ""
                findings.append((f"{name}@{version}", vuln["id"], sev, (detail.get("summary") or "(details unavailable)")[:90]))
    return findings


def main() -> int:
    total = 0
    for eco, pkgs in (("npm", npm_packages()), ("PyPI", pypi_packages()), ("Maven", maven_packages())):
        if not pkgs:
            print(f"{eco}: no package list found, skipped")
            continue
        found = audit(eco, pkgs)
        total += len(found)
        print(f"{eco}: {len(pkgs)} packages checked, {len(found)} known vulnerabilities")
        for pkg, vid, sev, summary in found:
            print(f"   {pkg:40s} {vid:22s} {sev:9s} {summary}")
    print("\nTotal known vulnerabilities:", total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
