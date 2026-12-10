"""List and download DeepSpeak files from the gated Hugging Face dataset with YOUR OWN access. Nothing is downloaded without --confirm.

Authentication: the script uses the token that huggingface_hub already finds (the HF_TOKEN environment variable, or the login you made
yourself with `huggingface-cli login`). It never asks for, stores or prints a token. If access has not been approved yet, the repository
refuses the request and the script says so.

The data is published as 25 zip archives of about 5 GB each (133 GB), so a small subset cannot be fetched file by file. This script reads
single videos straight out of the remote zips with HTTP range requests (only the bytes of the chosen videos are transferred).

Modes (run with the AI service virtual environment: ai-service\\.venv\\Scripts\\python.exe):
  --list                          show the repository's size by folder and file type (no download)
  --metadata-only --confirm       download the small annotation files (csv/json/jsonl/md, each under 50 MB) into --out
  --zip-index --out D             read the table of contents of every zip (a few MB in total) and save it as D\\zip_index.json; needs approved access
  --manifest M --out D [--cap-gb 2] [--confirm]
                                  the videos listed in a manifest built by training.deepspeak, taken out of the zips; without --confirm it
                                  only prints how many bytes would be transferred

Examples:
  python scripts/deepspeak_download.py --list
  python scripts/deepspeak_download.py --metadata-only --out F:\\datasets\\deepspeak\\meta --confirm
  python scripts/deepspeak_download.py --manifest F:\\datasets\\deepspeak\\manifest.json --out F:\\datasets\\deepspeak\\videos --cap-gb 2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

DEFAULT_REPO = "faridlab/deepspeak_v2"
SMALL_EXT = {".csv", ".json", ".jsonl", ".md", ".txt"}
SMALL_MAX = 50 * 1024 * 1024


def tree(repo: str):
    from huggingface_hub import HfApi
    from huggingface_hub.utils import GatedRepoError, HfHubHTTPError

    try:
        return [e for e in HfApi().list_repo_tree(repo, repo_type="dataset", recursive=True) if hasattr(e, "size")]
    except GatedRepoError:
        raise SystemExit(f"Access to {repo} has not been granted for the account this machine is logged in with. Request access on the "
                         "dataset page, wait for approval, and log in yourself (huggingface-cli login or HF_TOKEN).")
    except HfHubHTTPError as exc:
        raise SystemExit(f"Hugging Face refused or failed the request ({exc.response.status_code if exc.response is not None else '?'}). "
                         "Check that access was approved and that you are logged in.")


def human(n: float) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def download(repo: str, rel: str, size: int, out: Path) -> bool:
    from huggingface_hub import hf_hub_download

    dest = out / rel
    if dest.exists() and dest.stat().st_size == size:
        return True
    for attempt in range(4):
        try:
            hf_hub_download(repo, rel, repo_type="dataset", local_dir=str(out))
            if dest.exists() and dest.stat().st_size == size:
                return True
        except Exception as exc:  # network errors, rate limits
            print(f"  retry {attempt + 1} for {rel}: {type(exc).__name__}", flush=True)
            time.sleep(3 * (attempt + 1))
    return False


def build_zip_index(repo: str, files: dict[str, int], out: Path) -> dict:
    """member name -> {zip, size, csize}; reads only each archive's central directory (HTTP range requests)."""
    import zipfile

    from huggingface_hub import HfFileSystem

    fs = HfFileSystem()
    index: dict[str, dict] = {}
    for name in sorted(p for p in files if p.lower().endswith(".zip")):
        with fs.open(f"datasets/{repo}/{name}", "rb") as raw, zipfile.ZipFile(raw) as z:
            for info in z.infolist():
                if not info.is_dir():
                    index[info.filename] = {"zip": name, "size": info.file_size, "csize": info.compress_size}
        print(f"  indexed {name}: {sum(1 for v in index.values() if v['zip'] == name)} files", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "zip_index.json").write_text(json.dumps(index), encoding="utf-8")
    return index


def resolve_members(listed: list[str], index: dict[str, dict]) -> tuple[list[tuple[str, dict]], list[str]]:
    """Match manifest paths to zip members: exact path, then a member that ends with the path, then the same file name."""
    by_base: dict[str, list[str]] = defaultdict(list)
    for name in index:
        by_base[name.rsplit("/", 1)[-1]].append(name)
    found, missing = [], []
    for rel in listed:
        rel = rel.replace("\\", "/")
        hit = rel if rel in index else next((n for n in by_base.get(rel.rsplit("/", 1)[-1], []) if n.endswith(rel) or rel.endswith(n)), None)
        if hit is None and len(by_base.get(rel.rsplit("/", 1)[-1], [])) == 1:
            hit = by_base[rel.rsplit("/", 1)[-1]][0]
        (found.append((hit, index[hit])) if hit else missing.append(rel))
    return found, missing


def extract_members(repo: str, members: list[tuple[str, dict]], out: Path) -> list[str]:
    import zipfile

    from huggingface_hub import HfFileSystem

    fs, failed = HfFileSystem(), []
    by_zip: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for name, info in members:
        by_zip[info["zip"]].append((name, info))
    for zip_name, items in sorted(by_zip.items()):
        try:
            with fs.open(f"datasets/{repo}/{zip_name}", "rb") as raw, zipfile.ZipFile(raw) as z:
                for name, info in items:
                    dest = out / name
                    if dest.exists() and dest.stat().st_size == info["size"]:
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(name) as src, open(dest.with_suffix(dest.suffix + ".part"), "wb") as dst:
                        while chunk := src.read(1 << 20):
                            dst.write(chunk)
                    dest.with_suffix(dest.suffix + ".part").replace(dest)
        except Exception as exc:
            print(f"  {zip_name}: {type(exc).__name__}: {exc}", flush=True)
            failed += [n for n, i in items if not (out / n).exists()]
        print(f"  {zip_name}: {len(items)} videos", flush=True)
    return failed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--metadata-only", action="store_true")
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--zip-index", action="store_true", help="read and cache the table of contents of every zip")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--cap-gb", type=float, default=2.0, help="refuse to download more than this (default 2 GB)")
    ap.add_argument("--confirm", action="store_true", help="actually download; without it only sizes are printed")
    args = ap.parse_args()

    files = tree(args.repo)
    sizes = {e.path: int(e.size or 0) for e in files}
    if args.list or not (args.metadata_only or args.manifest or args.zip_index):
        by_dir, by_ext = defaultdict(int), defaultdict(int)
        for p, s in sizes.items():
            by_dir[p.split("/")[0] if "/" in p else "(root)"] += s
            by_ext[Path(p).suffix.lower() or "(none)"] += s
        print(f"{args.repo}: {len(sizes)} files, {human(sum(sizes.values()))}")
        print("by folder:", {k: human(v) for k, v in sorted(by_dir.items())})
        print("by type  :", {k: human(v) for k, v in sorted(by_ext.items())})
        print("small files:", [p for p, s in sizes.items() if Path(p).suffix.lower() in SMALL_EXT and s <= SMALL_MAX][:30])
        return 0

    if args.zip_index:
        if not args.out:
            print("--out is required")
            return 2
        idx = build_zip_index(args.repo, sizes, args.out)
        print(f"{len(idx)} files in {len({v['zip'] for v in idx.values()})} zips; total {human(sum(v['size'] for v in idx.values()))} uncompressed")
        return 0

    if args.manifest:
        if not args.out:
            print("--out is required")
            return 2
        index_file = args.out.parent / "zip_index.json"
        if not index_file.exists():
            print(f"{index_file} not found: run --zip-index --out {args.out.parent} first")
            return 2
        index = json.loads(index_file.read_text(encoding="utf-8"))
        listed = [v["path"] for v in json.loads(args.manifest.read_text(encoding="utf-8"))["videos"]]
        members, missing = resolve_members(listed, index)
        if missing:
            print(f"{len(missing)} manifest paths match no file inside the zips, for example {missing[:3]}.")
            return 2
        total = sum(i["csize"] for _, i in members)
        print(f"{len(members)} videos from {len({i['zip'] for _, i in members})} zips, about {human(total)} transferred (cap {args.cap_gb} GB)")
        if total > args.cap_gb * 1e9:
            print("ABORT: larger than the cap. Lower --max-real / --max-fake-per-engine when building the manifest, or raise --cap-gb on purpose.")
            return 3
        if not args.confirm:
            print("Dry run: nothing was downloaded. Add --confirm to download.")
            return 0
        args.out.mkdir(parents=True, exist_ok=True)
        failed = extract_members(args.repo, members, args.out)
        print(f"finished: {len(members) - len(failed)} ok, {len(failed)} failed")
        return 1 if failed else 0

    wanted = [(p, s) for p, s in sizes.items() if Path(p).suffix.lower() in SMALL_EXT and s <= SMALL_MAX]
    total = sum(s for _, s in wanted)
    print(f"{len(wanted)} files, {human(total)} (cap {args.cap_gb} GB)")
    if total > args.cap_gb * 1e9:
        print("ABORT: larger than the cap. Reduce --max-real / --max-fake-per-engine in the manifest, or raise --cap-gb on purpose.")
        return 3
    if not args.confirm:
        print("Dry run: nothing was downloaded. Add --confirm to download.")
        return 0
    if not args.out:
        print("--out is required to download")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    failed = [p for p, s in wanted if not download(args.repo, p, s, args.out)]
    print(f"finished: {len(wanted) - len(failed)} ok, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
