"""Validate explicit complete-file repairs before changing a generated project."""

from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath


class InvalidRepair(ValueError):
    pass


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


def complete_replacements(content: str, original: dict[str, str], allowed=None) -> dict[str, str]:
    """Reject unnamed snippets, truncated replacements and lost project interfaces.

    Repairs may edit implementation or add definitions. Removing existing functions
    or class methods is an architectural change and requires project regeneration,
    not this local repair path. No implicit main.py promotion is permitted.
    """
    blocks = re.findall(
        r"^```(?:python\s+)?filename:([^\s`]+)[ \t]*\r?\n(.*?)^```[ \t]*$",
        content,
        re.MULTILINE | re.DOTALL,
    )
    if not blocks:
        raise InvalidRepair("No explicit filename-marked complete replacement files")
    allowed = set(original) if allowed is None else set(allowed)
    replacements = {}
    for name, code in blocks:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or name not in allowed:
            raise InvalidRepair(f"Unexpected repair filename: {name}")
        if name in replacements:
            raise InvalidRepair(f"Duplicate repair filename: {name}")
        if name not in original or not name.endswith(".py"):
            raise InvalidRepair(f"Repair must target an existing Python file: {name}")
        try:
            before = ast.parse(original[name])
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
            old_empty = sum(
                isinstance(node, (ast.Pass, ast.Constant))
                and (isinstance(node, ast.Pass) or node.value is Ellipsis)
                for node in ast.walk(before)
            )
            new_empty = sum(
                isinstance(node, (ast.Pass, ast.Constant))
                and (isinstance(node, ast.Pass) or node.value is Ellipsis)
                for node in ast.walk(after)
            )
            if new_empty > old_empty:
                raise InvalidRepair(f"Replacement introduces placeholder bodies in {name}")
        replacements[name] = code.strip() + "\n"
    return replacements


def validated_replacements(content, original, allowed=None):
    """Retain the existing project when a bounded repair returns invalid content."""
    import logging

    try:
        return complete_replacements(content, original, allowed)
    except InvalidRepair as exc:
        logging.getLogger(__name__).warning("Rejected incomplete file repair: %s", exc)
        return {}
