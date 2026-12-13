"""Exact edits repair long generated files without weakening complete-file validation."""

import json

import pytest
from researchclaw.experiment.repair import (
    InvalidRepair,
    complete_replacements,
    validated_replacements,
)

SOURCE = (
    "def estimate(values):\n    return sum(values)\n\n"
    "def main():\n    print(estimate([1, 2, 3]))\n\n"
    "if __name__ == '__main__':\n    main()\n"
)


def response(*edits):
    return json.dumps({"edits": list(edits)})


def edit(old="sum(values)", new="sum(values) / len(values)", filename="analysis.py"):
    return {"filename": filename, "old": old, "new": new}


@pytest.mark.parametrize("fenced", [False, True])
def test_small_exact_repair_preserves_all_untargeted_long_file_content(fenced):
    original = "\n" + "# Scientific protocol and retained implementation.\n" * 4243 + SOURCE + "\n"
    files = {"analysis.py": original, "config.py": "SEEDS = list(range(30))\n"}
    reply = response(edit())
    if fenced:
        reply = f"```json\n{reply}\n```"

    replacements = validated_replacements(reply, files)

    assert replacements == {
        "analysis.py": original.replace("sum(values)", "sum(values) / len(values)")
    }
    assert files == {"analysis.py": original, "config.py": "SEEDS = list(range(30))\n"}


def test_exact_edits_apply_in_order_and_can_target_multiple_existing_files():
    files = {"analysis.py": SOURCE, "config.py": "BOOTSTRAPS = 100\n"}
    replacements = complete_replacements(
        response(
            edit(new="sum(values) / 3"),
            edit(old="sum(values) / 3", new="sum(values) / len(values)"),
            edit(old="BOOTSTRAPS = 100", new="BOOTSTRAPS = 1000", filename="config.py"),
        ),
        files,
    )

    assert replacements == {
        "analysis.py": SOURCE.replace("sum(values)", "sum(values) / len(values)"),
        "config.py": "BOOTSTRAPS = 1000\n",
    }
    assert files == {"analysis.py": SOURCE, "config.py": "BOOTSTRAPS = 100\n"}


@pytest.mark.parametrize(
    "bad_edit, reason",
    [
        (edit(old="values", new="samples"), "ambiguous"),
        (edit(old="missing source", new="replacement"), "not found"),
        (edit(old="", new="replacement"), "Empty or no-op"),
        (edit(old="sum(values)", new="sum(values)"), "Empty or no-op"),
        (edit(filename="unknown.py"), "Unexpected repair filename"),
        (edit(filename="../analysis.py"), "Unexpected repair filename"),
        (edit(filename="/analysis.py"), "Unexpected repair filename"),
        ({"filename": "analysis.py", "old": 1, "new": "2"}, "requires.*strings"),
        ({"filename": "analysis.py", "old": "sum(values)"}, "requires.*strings"),
    ],
)
def test_invalid_exact_edits_never_return_partial_repairs(bad_edit, reason):
    files = {"analysis.py": SOURCE, "config.py": "SEEDS = 30\n"}
    before = dict(files)
    with pytest.raises(InvalidRepair, match=reason):
        complete_replacements(
            response(edit(old="SEEDS = 30", new="SEEDS = 31", filename="config.py"), bad_edit),
            files,
        )
    assert files == before


def test_overlapping_matches_are_ambiguous():
    with pytest.raises(InvalidRepair, match="ambiguous"):
        complete_replacements(response(edit(old="aa", new="b")), {"analysis.py": "# aaa\n"})


def test_exact_edits_obey_allowed_file_subset_and_existing_python_constraint():
    files = {"analysis.py": SOURCE, "config.py": "SEEDS = 30\n", "plan.md": "Study\n"}
    with pytest.raises(InvalidRepair, match="Unexpected repair filename"):
        complete_replacements(response(edit()), files, allowed={"config.py"})
    with pytest.raises(InvalidRepair, match="existing Python file"):
        complete_replacements(
            response(edit(filename="plan.md", old="Study", new="Changed")), files
        )
    with pytest.raises(InvalidRepair, match="existing Python file"):
        complete_replacements(response(edit(filename="new.py")), files, allowed={"new.py"})


@pytest.mark.parametrize(
    "bad_edit, reason",
    [
        (edit(old="def estimate(values):", new="def renamed(values):"), "removes existing"),
        (
            edit(old="if __name__ == '__main__':\n    main()\n", new=""),
            "removes the main entry point",
        ),
        (edit(old="return sum(values)", new="pass"), "placeholder"),
        (edit(new="sum(values"), "syntax error"),
    ],
)
def test_reconstructed_files_still_require_existing_interfaces_and_valid_python(bad_edit, reason):
    files = {"analysis.py": SOURCE, "config.py": "SEEDS = 30\n"}
    before = dict(files)
    with pytest.raises(InvalidRepair, match=reason):
        complete_replacements(
            response(edit(old="SEEDS = 30", new="SEEDS = 31", filename="config.py"), bad_edit),
            files,
        )
    assert files == before


def test_validated_edit_failure_returns_no_other_successful_edits():
    files = {"analysis.py": SOURCE, "config.py": "SEEDS = 30\n"}
    assert validated_replacements(
        response(edit(), edit(old="not found", new="SEEDS = 31", filename="config.py")),
        files,
    ) == {}
    assert files == {"analysis.py": SOURCE, "config.py": "SEEDS = 30\n"}


def test_edits_that_undo_themselves_are_rejected():
    with pytest.raises(InvalidRepair, match="unchanged"):
        complete_replacements(
            response(edit(new="0"), edit(old="return 0", new="return sum(values)")),
            {"analysis.py": SOURCE},
        )


@pytest.mark.parametrize(
    "reply",
    [
        '{"edits": []}',
        '{"edits": null}',
        '{"edits": [], "edits": []}',
        '{"edits": [',
        '{"edits": [], "extra": "not part of the format"}',
        '{"edits": [{"filename": "analysis.py", "old": "one", "old": "two", "new": "x"}]}',
    ],
)
def test_malformed_or_ambiguous_json_is_rejected(reply):
    with pytest.raises(InvalidRepair):
        complete_replacements(reply, {"analysis.py": SOURCE})


def test_refinement_can_add_a_complete_module_without_loosening_bounded_repairs():
    reply = "```filename:audit.py\ndef audit():\n    return 1\n```"
    with pytest.raises(InvalidRepair, match="Unexpected repair filename"):
        complete_replacements(reply, {"main.py": SOURCE})
    assert complete_replacements(reply, {"main.py": SOURCE}, allow_new_files=True) == {
        "audit.py": "def audit():\n    return 1\n",
    }


@pytest.mark.parametrize("name, source", [
    ("../audit.py", "x = 1"), ("/tmp/audit.py", "x = 1"), ("./audit.py", "x = 1"),
    ("audit.txt", "x = 1"), ("audit.py", "def audit(:"), ("audit.py", "def audit():\n    pass"),
])
def test_new_refinement_modules_require_safe_paths_and_complete_python(name, source):
    reply = f"```filename:{name}\n{source}\n```"
    with pytest.raises(InvalidRepair):
        complete_replacements(reply, {"main.py": SOURCE}, allow_new_files=True)


@pytest.mark.parametrize("source", [
    "def solve(matrix, rhs):\n    return (matrix @ rhs[..., None])[..., 0]\n",
    "def values(items: tuple[int, ...]):\n    return len(items)\n",
])
def test_numpy_slices_and_variadic_types_are_complete_code(source):
    reply = f"```filename:audit.py\n{source}```"
    assert complete_replacements(reply, {"main.py": SOURCE}, allow_new_files=True) == {
        "audit.py": source,
    }


@pytest.mark.parametrize("body", ["...", "pass"])
def test_new_module_with_unfinished_function_is_still_rejected(body):
    reply = f"```filename:audit.py\ndef audit():\n    {body}\n```"
    with pytest.raises(InvalidRepair, match="placeholder bodies"):
        complete_replacements(reply, {"main.py": SOURCE}, allow_new_files=True)


def test_literal_setup_edits_are_prepared_without_executing_the_script():
    from researchclaw.experiment.repair import materialize_literal_patch

    files = {
        "main.py": "def main():\n    return 1\n",
        "apply_audit_patch.py": """raise RuntimeError('Must not execute on host')
def apply():
    edits = {'main.py': [('return 1', 'return 2', 'connect new result')]}
""",
    }
    prepared = materialize_literal_patch(files)
    assert "return 2" in prepared["main.py"]
    assert "return 1" in files["main.py"]
    assert materialize_literal_patch(prepared) == prepared


def test_literal_setup_rejects_missing_source_anchors_without_partial_changes():
    from researchclaw.experiment.repair import InvalidRepair, materialize_literal_patch

    files = {
        "main.py": "def main():\n    return 1\n",
        "apply_audit_patch.py": """def apply():
    edits = {'main.py': [('return 1', 'return 2', 'first'), ('absent()', 'next()', 'bad')]}
""",
    }
    with pytest.raises(InvalidRepair, match="missing or ambiguous"):
        materialize_literal_patch(files)
    assert "return 1" in files["main.py"]
