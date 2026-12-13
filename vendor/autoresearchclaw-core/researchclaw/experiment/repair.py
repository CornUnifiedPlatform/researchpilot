"""Validate complete-file and exact-edit repairs before changing a generated project."""

from __future__ import annotations

import ast
import json
import re
from pathlib import PurePosixPath


class InvalidRepair(ValueError):
    pass


def materialize_literal_patch(files):
    """Apply a generated setup script's literal edit table as source edits.

    Never execute the generated script on the host. Preparing its exact edits
    before isolation keeps the executed source stable and makes setup automatic.
    """
    script = files.get("apply_audit_patch.py")
    if not script:
        return files
    tree = ast.parse(script)
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == "apply"]
    tables = [node.value for fn in functions for node in fn.body
              if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "edits"
                      for target in node.targets)]
    if len(tables) != 1:
        raise InvalidRepair("Return integrated source edits instead of a dynamic patch script")
    try:
        edits = ast.literal_eval(tables[0])
    except (ValueError, TypeError, SyntaxError) as exc:
        raise InvalidRepair("Patch setup requires a literal exact-edit table") from exc
    if not isinstance(edits, dict) or not edits:
        raise InvalidRepair("Patch setup requires nonempty file edits")
    updated = dict(files)
    for name, replacements in edits.items():
        if not isinstance(name, str):
            raise InvalidRepair("Patch edit filenames must be strings")
        _validate_filename(name, files, set(files))
        if not isinstance(replacements, (list, tuple)):
            raise InvalidRepair(f"Invalid patch edit list in {name}")
        source = files[name]
        for edit in replacements:
            if (not isinstance(edit, (list, tuple)) or len(edit) != 3
                    or not all(isinstance(value, str) for value in edit)):
                raise InvalidRepair(f"Invalid literal patch edit in {name}")
            old, new, _ = edit
            if not old or not new or old == new:
                raise InvalidRepair(f"Empty or no-op patch edit in {name}")
            if new in source:
                continue  # The generated setup script is idempotent too.
            if source.count(old) != 1:
                raise InvalidRepair(f"Patch source missing or ambiguous in {name}")
            source = source.replace(old, new, 1)
        _validate_replacement(name, source, files)
        updated[name] = source
    return updated


def _definitions(tree):
    result = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            result.add(node.name)
            if isinstance(node, ast.ClassDef):
                result.update(
                    f"{node.name}.{child.name}"
                    for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
    return result


def _main_guard(tree):
    return any(
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and any(
            isinstance(value, ast.Constant) and value.value == "__main__"
            for value in node.test.comparators
        )
        for node in tree.body
    )


def _placeholder_count(tree):
    # A standalone ``...`` can be an unfinished body. Ellipsis inside a NumPy
    # slice (array[..., None]) or a type annotation is meaningful Python syntax.
    return sum(
        isinstance(node, ast.Pass)
        or (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and node.value.value is Ellipsis
        )
        for node in ast.walk(tree)
    )


def _validate_filename(name, original, allowed, *, allow_new_files=False):
    path = PurePosixPath(name)
    if (
        path.is_absolute() or ".." in path.parts or "\\" in name or str(path) != name
        or (name not in allowed and not (allow_new_files and name not in original))
    ):
        raise InvalidRepair(f"Unexpected repair filename: {name}")
    if (name not in original and not allow_new_files) or not name.endswith(".py"):
        raise InvalidRepair(f"Repair must target an existing Python file: {name}")


def _validate_replacement(name, code, original):
    try:
        before = ast.parse(original.get(name, ""))
    except SyntaxError:
        before = None
    try:
        after = ast.parse(code)
    except SyntaxError as error:
        raise InvalidRepair(f"Replacement syntax error in {name}: {error.msg}") from error
    if not after.body:
        raise InvalidRepair(f"Empty replacement: {name}")
    if before is not None:
        lost = _definitions(before) - _definitions(after)
        if lost:
            raise InvalidRepair(
                f"Replacement removes existing interfaces in {name}: {sorted(lost)}"
            )
        if _main_guard(before) and not _main_guard(after):
            raise InvalidRepair(f"Replacement removes the main entry point in {name}")
        old_size = sum(isinstance(node, ast.stmt) for node in ast.walk(before))
        new_size = sum(isinstance(node, ast.stmt) for node in ast.walk(after))
        if old_size >= 20 and new_size < old_size / 2:
            raise InvalidRepair(
                f"Replacement discards more than half of {name}; likely a snippet"
            )
        old_empty = _placeholder_count(before)
        new_empty = _placeholder_count(after)
        if new_empty > old_empty:
            raise InvalidRepair(f"Replacement introduces placeholder bodies in {name}")


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidRepair(f"Duplicate edit JSON field: {key}")
        result[key] = value
    return result


def _exact_edits(content, original, allowed):
    try:
        payload = json.loads(content, object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError) as error:
        raise InvalidRepair(f"Invalid exact-edit JSON: {error}") from error
    if not isinstance(payload, dict) or set(payload) != {"edits"}:
        raise InvalidRepair("Exact-edit JSON must contain only an edits list")
    edits = payload["edits"]
    if not isinstance(edits, list) or not edits:
        raise InvalidRepair("Exact-edit repairs require a nonempty edits list")
    replacements = {}
    for edit in edits:
        if (
            not isinstance(edit, dict)
            or set(edit) != {"filename", "old", "new"}
            or not all(isinstance(value, str) for value in edit.values())
        ):
            raise InvalidRepair("Each exact edit requires filename, old and new strings")
        name, old, new = edit["filename"], edit["old"], edit["new"]
        _validate_filename(name, original, allowed)
        if not old or old == new:
            raise InvalidRepair(f"Empty or no-op exact edit in {name}")
        source = replacements.get(name, original[name])
        position = source.find(old)
        if position < 0:
            raise InvalidRepair(f"Exact edit source was not found in {name}")
        if source.find(old, position + 1) >= 0:
            raise InvalidRepair(f"Exact edit source is ambiguous in {name}")
        replacements[name] = source[:position] + new + source[position + len(old):]
    for name, code in replacements.items():
        if code == original[name]:
            raise InvalidRepair(f"Exact edits leave {name} unchanged")
        _validate_replacement(name, code, original)
    return replacements


def complete_replacements(
    content: str, original: dict[str, str], allowed=None, *, allow_new_files=False
) -> dict[str, str]:
    """Return validated complete files from explicit replacements or exact JSON edits.

    Exact edits use {"edits": [{"filename": "main.py", "old": "...", "new": "..."}]}
    as raw JSON or one JSON-fenced block. Each old string must occur exactly once
    at that point in the ordered edits. All edits and final files validate before
    any result is returned; the input project is never mutated.

    Repairs may edit implementation or add definitions. Removing existing functions
    or class methods is an architectural change and requires project regeneration,
    not this local repair path. No implicit main.py promotion is permitted.
    The refinement generator may explicitly allow complete new Python modules;
    bounded repairs and exact edits still target existing files by default.
    """
    allowed = set(original) if allowed is None else set(allowed)
    stripped = content.strip()
    fenced = re.fullmatch(r"```json[ \t]*\r?\n(.*?)\r?\n```", stripped, re.DOTALL)
    if fenced or stripped.startswith("{"):
        return _exact_edits(fenced.group(1) if fenced else stripped, original, allowed)
    blocks = re.findall(
        r"^```(?:python\s+)?filename:([^\s`]+)[ \t]*\r?\n(.*?)^```[ \t]*$",
        content,
        re.MULTILINE | re.DOTALL,
    )
    if not blocks:
        raise InvalidRepair("No explicit filename-marked complete replacement files")
    replacements = {}
    for name, code in blocks:
        _validate_filename(name, original, allowed, allow_new_files=allow_new_files)
        if name in replacements:
            raise InvalidRepair(f"Duplicate repair filename: {name}")
        _validate_replacement(name, code, original)
        replacements[name] = code.strip() + "\n"
    return replacements


def validated_replacements(content, original, allowed=None, *, allow_new_files=False):
    """Retain the existing project when a bounded repair returns invalid content."""
    import logging

    try:
        return complete_replacements(content, original, allowed, allow_new_files=allow_new_files)
    except InvalidRepair as exc:
        logging.getLogger(__name__).warning("Rejected incomplete file repair: %s", exc)
        return {}
