"""Refresh the deterministic source/patch inventory from the verified checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

COMMIT = "be4ba4755bf1b52220f25e13b2293b5956590070"
ARCHIVE_SHA256 = "d09e6654177273a4f9dca208b2787c04c6d0b77a703b953ea7e7e11206b3e9fd"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verified_checkout", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    package = root / "researchclaw"
    (package / "PATCHES.md").write_bytes((root / "PATCHES.md").read_bytes())
    files = []
    retained = set()
    for path in sorted(package.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "researchclaw/upstream.json":
            continue  # This manifest cannot include its own content hash.
        upstream = args.verified_checkout / relative
        original = sha(upstream) if upstream.is_file() else None
        current = sha(path)
        retained.add(relative)
        files.append({
            "path": relative,
            "upstream_sha256": original,
            "local_sha256": current,
            "status": "added" if original is None else "unchanged" if original == current else "patched",
        })
    original_paths = {
        path.relative_to(args.verified_checkout).as_posix()
        for path in (args.verified_checkout / "researchclaw").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}
    }
    inventory = {
        "repository": "https://github.com/aiming-lab/AutoResearchClaw",
        "commit": COMMIT,
        "version": "0.5.0",
        "distribution_version": "0.5.0+researchpilot.1",
        "archive_sha256": ARCHIVE_SHA256,
        "manifest_self_hash_excluded": "researchclaw/upstream.json",
        "files": files,
        "excluded_upstream_files": sorted(original_paths - retained),
    }
    content = json.dumps(inventory, indent=2, ensure_ascii=False) + "\n"
    (root / "UPSTREAM.json").write_text(content, encoding="utf-8")
    (package / "upstream.json").write_text(content, encoding="utf-8")
    print(json.dumps({
        "retained_files": len(files),
        "patched": sum(item["status"] == "patched" for item in files),
        "added": sum(item["status"] == "added" for item in files),
        "excluded": len(inventory["excluded_upstream_files"]),
    }))


if __name__ == "__main__":
    main()
