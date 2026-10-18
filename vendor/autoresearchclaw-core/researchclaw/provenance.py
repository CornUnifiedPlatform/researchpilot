"""Fingerprint the packaged implementation before a scientific stage starts."""

from __future__ import annotations

import hashlib
import json
from importlib.metadata import version
from pathlib import Path

UPSTREAM_COMMIT = "be4ba4755bf1b52220f25e13b2293b5956590070"


def snapshot() -> dict:
    root = Path(__file__).resolve().parent
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and not path.is_symlink()
        and "__pycache__" not in path.parts
        and path.suffix not in {".pyc", ".pyo"}
    }
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "distribution": "researchclaw-core",
        "version": version("researchclaw-core"),
        "upstream_commit": UPSTREAM_COMMIT,
        "implementation_sha256": digest,
        "files": files,
    }
