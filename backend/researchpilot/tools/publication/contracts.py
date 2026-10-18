"""Publication boundary helpers; no scheduler or application state lives here."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class PublicationError(ValueError):
    """A recoverable scientific/document failure with an explicit repair destination."""

    def __init__(self, code: str, message: str, restart_from: str = "paper_revision"):
        super().__init__(message)
        self.code = code
        self.restart_from = restart_from
        self.recoverable = True

    def as_result(self) -> dict:
        return {
            "summary": str(self),
            "findings": [],
            "limitations": [str(self)],
            "checks": [check(self.code, False, str(self))],
            "outputs": [],
            "decision": {
                "action": "refine",
                "restart_from": self.restart_from,
                "reason": str(self),
            },
        }


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def object_digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def contained(root: Path, value: str | Path, *, exists: bool = True) -> Path:
    raw = Path(value)
    path = raw if raw.is_absolute() else root / raw
    # Reject links even when their final target is within storage: exported trees must be portable.
    relative = path.absolute().relative_to(root.absolute()) if path.is_relative_to(root) else None
    if relative is None or ".." in relative.parts:
        raise PublicationError(
            "publication_path_escape", f"Path escapes publication inputs: {value}"
        )
    cursor = root
    for part in relative.parts:
        cursor /= part
        if cursor.is_symlink():
            raise PublicationError(
                "publication_symlink", f"Symbolic link is not permitted: {value}"
            )
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()) or (exists and not resolved.exists()):
        raise PublicationError("publication_missing_input", f"Missing or unsafe input: {value}")
    return resolved


def check(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "status": "passed" if passed else "failed", "detail": detail}


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PublicationError(
            "publication_invalid_input", f"Cannot read {path.name}: {exc}"
        ) from exc
