from pathlib import Path

from researchpilot.agents.runtime import _reproduction_evidence
from researchpilot.config import Settings
from researchpilot.schemas import RunCreate
from researchpilot.storage import SQLiteStore


def test_writer_reads_saved_reproduction_files_instead_of_current_environment(tmp_path: Path):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = store.create_run(
        RunCreate(topic="Compare classification on Wine", dataset="wine"),
        "gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    directory = store.run_root(run.id) / "revisions/r1/experiment"
    directory.mkdir(parents=True)
    files = {
        "requirements-reproduce.txt": "# Python 3.12.3\nscikit-learn==1.5.2\n",
        "experiment_runner.py": (
            "def _nested_subsets(y, fractions, seed):\n    return 'saved-algorithm'\n\n"
            "def unrelated():\n    return 'not-needed-by-writer'\n"
        ),
    }
    for name, content in files.items():
        path = directory / name
        path.write_text(content)
        store.register_artifact(run.id, 1, "experiment", "code", path)
    evidence = _reproduction_evidence(store.get_snapshot(run.id), store)
    assert evidence["recorded_runtime_versions"] == files["requirements-reproduce.txt"]
    implementation = evidence["saved_sampling_and_missingness_implementation"]
    assert "saved-algorithm" in implementation["_nested_subsets"]
    assert "unrelated" not in implementation
    assert {item["name"] for item in evidence["files"]} == set(files)
