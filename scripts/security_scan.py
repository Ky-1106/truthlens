"""Static security checks over the TruthLens repository (standard library only). Exit code 0 = all checks passed.

Looks for: committed secrets, a leaked copy of the real .env password, dangerous code patterns in the extension, over-broad
extension permissions, permissive CORS, services bound to all interfaces, logging of file names, and missing .gitignore rules.

Usage:  python scripts/security_scan.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", "node_modules", "dist", "target", "models", "models_v2", "__pycache__", ".git", ".pytest_cache", "datasets"}
TEXT_EXT = {".py", ".ts", ".tsx", ".js", ".java", ".yml", ".yaml", ".json", ".md", ".ps1", ".sql", ".txt", ".example", ".html", ".css", ".xml", ".sh"}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def files(*exts: str):
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and (not exts or p.suffix in exts):
            yield p


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def is_test(p: Path) -> bool:
    n = p.name
    return ".test." in n or n.endswith("Test.java") or "/tests/" in p.as_posix() or "/src/test/" in p.as_posix() or n.startswith("test_") or n == "conftest.py"


def main() -> int:
    # 1. .gitignore rules
    gi = read(ROOT / ".gitignore") if (ROOT / ".gitignore").exists() else ""
    for rule in (".env", "*.pt", "datasets/", "node_modules/", ".venv/", "backend-java/target/", "extension/dist/"):
        check(f".gitignore covers {rule}", rule in gi)

    # 2. committed secrets (test files excluded: they use fake values on purpose)
    patterns = {
        "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
        "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "Hugging Face token": re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
        "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
        # No leading \b on purpose: names such as DB_PASSWORD or aws_secret_key must match too.
        "hard-coded credential": re.compile(r"(?i)(?:password|passwd|secret|api[_-]?key|access[_-]?token)\w*\s*[:=]\s*['\"][^'\"\s${}]{8,}['\"]"),
    }
    hits = []
    for p in files(*TEXT_EXT):
        if is_test(p) or p.name == ".env.example":
            continue
        text = read(p)
        for label, rx in patterns.items():
            m = rx.search(text)
            if m:
                hits.append(f"{p.relative_to(ROOT)}: {label}")
    check("no secrets or credentials in source files", not hits, "; ".join(hits[:3]))

    # 3. the real .env password must not appear anywhere else
    env = ROOT / ".env"
    leaked = []
    if env.exists():
        pw = next((l.split("=", 1)[1].strip() for l in read(env).splitlines() if l.startswith("DB_PASSWORD=")), "")
        if len(pw) >= 8:
            for p in files():
                if p.suffix in TEXT_EXT or p.name.startswith(".env"):
                    if p.resolve() != env.resolve() and pw in read(p):
                        leaked.append(str(p.relative_to(ROOT)))
        check("the real database password appears only in .env", not leaked, ", ".join(leaked[:3]))
    check(".env.example holds placeholders only", "change-me" in read(ROOT / ".env.example"))

    # 4. extension manifest permissions
    manifest = json.loads(read(ROOT / "extension" / "public" / "manifest.json"))
    check("manifest permissions are exactly [contextMenus]", manifest.get("permissions") == ["contextMenus"], str(manifest.get("permissions")))
    hosts = manifest.get("host_permissions", [])
    check("fixed host permissions are local backend addresses only", all(h.startswith("http://localhost:") for h in hosts), str(hosts))
    check("no <all_urls>, tabs, activeTab, history or cookies permission", not any(x in json.dumps(manifest) for x in ("<all_urls>", '"tabs"', "activeTab", '"history"', '"cookies"')))
    check("manifest has a restrictive content security policy", "script-src 'self'" in json.dumps(manifest) and "unsafe-eval" not in json.dumps(manifest))
    check("no content scripts (no page scanning)", "content_scripts" not in manifest)

    # 5. dangerous patterns in extension source
    bad = []
    for p in (ROOT / "extension" / "src").rglob("*"):
        if p.suffix in (".ts", ".tsx") and not is_test(p):
            t = read(p)
            for rx, label in ((r"\beval\s*\(", "eval"), (r"new Function\s*\(", "new Function"), (r"dangerouslySetInnerHTML", "dangerouslySetInnerHTML"),
                              (r"\.innerHTML\s*=", "innerHTML"), (r"document\.write\s*\(", "document.write")):
                if re.search(rx, t):
                    bad.append(f"{p.name}: {label}")
    check("extension source has no eval / innerHTML / document.write", not bad, "; ".join(bad))

    # 6. backend and AI service hygiene
    java = [p for p in (ROOT / "backend-java" / "src" / "main").rglob("*.java")]
    cors_star = [p.name for p in java if re.search(r'allowedOrigins\(\s*"\*"|@CrossOrigin\(\s*"\*"|allowedOriginPatterns\(\s*"\*"', read(p))]
    check("no wildcard CORS in the backend", not cors_star, ", ".join(cors_star))
    traces = [p.name for p in java if "printStackTrace" in read(p) or "System.out.print" in read(p)]
    check("no printStackTrace / System.out in backend code", not traces, ", ".join(traces))
    yml = read(ROOT / "backend-java" / "src" / "main" / "resources" / "application.yml")
    check("application.yml has no default database password", re.search(r"password:\s*\$\{DB_PASSWORD:\}", yml) is not None)
    check("error responses never include messages or stack traces", "include-stacktrace: never" in yml and "include-message: never" in yml)

    name_logs = []
    for p in java + list((ROOT / "ai-service" / "app").rglob("*.py")):
        for line in read(p).splitlines():
            if re.search(r"\blog(?:ger)?\.(?:info|warn|error|debug)\(", line) and re.search(r"filename|getOriginalFilename|file\.name", line, re.I):
                name_logs.append(f"{p.name}: {line.strip()[:60]}")
    check("file names are never written to logs", not name_logs, "; ".join(name_logs[:2]))

    bind_all = [str(p.relative_to(ROOT)) for p in files(".ps1", ".py", ".yml", ".java") if "0.0.0.0" in read(p) and not is_test(p) and p.name != "security_scan.py"]
    check("no service is bound to all network interfaces (0.0.0.0)", not bind_all, ", ".join(bind_all))
    check("AI service token check uses a constant-time comparison", "hmac.compare_digest" in read(ROOT / "ai-service" / "app" / "api" / "internal.py"))

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    for n in failed:
        print("FAILED:", n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
