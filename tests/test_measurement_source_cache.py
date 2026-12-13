"""Large measurement sets share parsed sources without weakening raw-value checks."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

from researchpilot.tools.publication import service
from researchpilot.tools.publication.citations import CitationRegistry

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_deliverables.py"
_SPEC = importlib.util.spec_from_file_location("measurement_cache_verifier", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
_VERIFIER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_VERIFIER)


def _inputs(tmp_path, extension, *, row_count=4):
    source = {
        "id": "method",
        "verification_status": "metadata_verified",
        "available_text_scope": "abstract",
        "abstract": "The method compares measurements under controlled conditions.",
    }
    registry = CitationRegistry([source], "@article{method,title={A method},year={2020}}")
    code = b"print('experiment fixture')\n"
    hashes = {"main.py": hashlib.sha256(code).hexdigest()}
    files = {
        "code/main.py": code,
        "paper-source/source-registry.json": json.dumps(
            {"sources": list(registry.entries.values())}
        ).encode(),
    }
    measurements = []
    for index in range(2):
        path = f"data/results-{index}.{extension}"
        rows = [{"loss/x~": index * row_count + row + 0.25} for row in range(row_count)]
        if extension == "json":
            files[path] = json.dumps({"rows": rows}).encode()
        else:
            files[path] = ("loss/x~\n" + "\n".join(str(row["loss/x~"]) for row in rows)).encode()
        for row, value in enumerate(rows):
            locator = (
                {"pointer": f"/rows/{row}/loss~1x~0"}
                if extension == "json"
                else {"row": row, "column": "loss/x~"}
            )
            measurements.append(
                {
                    "id": f"m-{index}-{row}",
                    "metric": "loss",
                    "condition": f"condition-{index}",
                    "unit": "loss",
                    "execution_id": "execution",
                    "value": value["loss/x~"],
                    "source": {"path": path, **locator},
                }
            )
    evidence = {
        "measurements": measurements,
        "claims": [{"id": "c1", "text": source["abstract"], "evidence_ids": ["m-0-0"]}],
        "source_support": [
            {
                "claim_id": "c1",
                "source_id": "method",
                "assessment": "supported",
                "locator": source["abstract"],
                "available_text_scope": "abstract",
            }
        ],
        "selection": {"execution_id": "execution", "project_hashes": hashes},
        "execution_receipts": [
            {
                "execution_id": "execution",
                "selected": True,
                "receipt": {
                    "returncode": 0,
                    "provenance": {
                        "runtime": "docker",
                        "network": "none",
                        "input_sha256": hashes,
                    },
                },
            }
        ],
    }
    for name, data in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return evidence, registry, files


def _check(kind, tmp_path, evidence, registry, files):
    if kind == "publication":
        result = service.PublicationService._evidence_check(evidence, registry, tmp_path)
        return [] if result["status"] == "passed" else [result["detail"]]
    files["data/evidence.json"] = json.dumps(evidence).encode()
    errors = []
    _VERIFIER._check_generic_measurements(files, errors, {})
    return errors


def _count_source_reads(monkeypatch, kind, extension, tmp_path, files):
    counts = Counter()
    source_files = {name: data for name, data in files.items() if name.startswith("data/results-")}
    if kind == "publication":
        original = Path.open

        def counted_open(path, *args, **kwargs):
            if path.is_relative_to(tmp_path):
                name = str(path.relative_to(tmp_path))
                if name in source_files:
                    counts[name] += 1
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", counted_open)
    elif extension == "json":
        original = json.loads

        def counted_loads(data, *args, **kwargs):
            for name, contents in source_files.items():
                if data == contents:
                    counts[name] += 1
            return original(data, *args, **kwargs)

        monkeypatch.setattr(_VERIFIER.json, "loads", counted_loads)
    else:
        original = _VERIFIER.csv.DictReader

        def counted_reader(stream, *args, **kwargs):
            for name, contents in source_files.items():
                if stream.getvalue() == contents.decode():
                    counts[name] += 1
            return original(stream, *args, **kwargs)

        monkeypatch.setattr(_VERIFIER.csv, "DictReader", counted_reader)
    return counts


@pytest.mark.parametrize("kind", ["publication", "download"])
@pytest.mark.parametrize("extension", ["json", "csv"])
def test_many_measurements_read_each_distinct_source_once(tmp_path, monkeypatch, kind, extension):
    evidence, registry, files = _inputs(tmp_path, extension, row_count=1024)
    counts = _count_source_reads(monkeypatch, kind, extension, tmp_path, files)

    assert _check(kind, tmp_path, evidence, registry, files) == []
    assert counts == {f"data/results-{index}.{extension}": 1 for index in range(2)}


@pytest.mark.parametrize("kind", ["publication", "download"])
@pytest.mark.parametrize("extension", ["json", "csv"])
def test_cached_source_still_checks_later_measurement_values(tmp_path, kind, extension):
    evidence, registry, files = _inputs(tmp_path, extension)
    evidence["measurements"][2]["value"] += 1

    errors = _check(kind, tmp_path, evidence, registry, files)

    assert len(errors) == 1
    assert "m-0-2" in errors[0]
    assert "raw result" in errors[0]


@pytest.mark.parametrize("kind", ["publication", "download"])
@pytest.mark.parametrize("extension", ["json", "csv"])
def test_later_validation_rechecks_changed_source_bytes(tmp_path, kind, extension):
    evidence, registry, files = _inputs(tmp_path, extension)
    assert _check(kind, tmp_path, evidence, registry, files) == []
    name = f"data/results-0.{extension}"
    files[name] = files[name].replace(b"2.25", b"9.25")
    (tmp_path / name).write_bytes(files[name])

    errors = _check(kind, tmp_path, evidence, registry, files)

    assert len(errors) == 1
    assert "m-0-2" in errors[0]
    assert "raw result" in errors[0]


@pytest.mark.parametrize("kind", ["publication", "download"])
@pytest.mark.parametrize("extension", ["json", "csv"])
def test_cached_source_does_not_hide_invalid_locator(tmp_path, kind, extension):
    evidence, registry, files = _inputs(tmp_path, extension)
    locator = evidence["measurements"][2]["source"]
    locator.update({"pointer": "/rows/999/loss~1x~0", "row": 999})

    errors = _check(kind, tmp_path, evidence, registry, files)

    assert len(errors) == 1
    assert "m-0-2" in errors[0]
    assert "locator" in errors[0]


@pytest.mark.parametrize("kind", ["publication", "download"])
def test_invalid_json_is_parsed_once_and_rejected_for_every_locator(tmp_path, monkeypatch, kind):
    evidence, registry, files = _inputs(tmp_path, "json")
    name = "data/results-0.json"
    files[name] = b'{"rows": [invalid'
    (tmp_path / name).write_bytes(files[name])
    counts = _count_source_reads(monkeypatch, kind, "json", tmp_path, files)

    errors = _check(kind, tmp_path, evidence, registry, files)

    assert counts == {"data/results-0.json": 1, "data/results-1.json": 1}
    for index in range(4):
        assert any(f"m-0-{index}" in error and "locator" in error for error in errors)
    assert not any("m-1-" in error for error in errors)
