"""Nested experiment results retain scientific identities through every view."""

import hashlib
import json

import pytest
from researchclaw.experiment.evidence import (
    compact_table,
    expand_projection,
    expand_table,
    project_structured_results,
    structured_measurements,
)
from researchclaw.experiment.selection import (
    reviewed_figures,
    selected_experiment,
    selected_measurements,
)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def selection(root, payload, *, result_names=("artifacts/results.json",)):
    project = root / "stage-12/runs/sandbox/_project"
    project.mkdir(parents=True)
    (project / "main.py").write_text("print('rmse: 0.2')\n")
    for name in result_names:
        save_json(project / name, payload)
    hashes = {name: digest(project / name) for name in ("main.py", *result_names)}
    execution = root / "stage-12/runs/sandbox/execution-001.json"
    save_json(
        execution,
        {
            "returncode": 0,
            "timed_out": False,
            "stdout": "rmse: 0.2",
            "provenance": {"output_sha256": hashes},
        },
    )
    receipt = root / "stage-12/selection_receipt.json"
    save_json(
        receipt,
        {
            "selected_project": str(project.relative_to(root)),
            "execution_receipt": str(execution.relative_to(root)),
            "execution_receipt_sha256": digest(execution),
            "project_hashes": hashes,
            "metrics": {"rmse": 0.2},
            "execution_id": "selected-execution",
        },
    )
    return project, receipt, execution


def outcomes():
    return {
        "configuration": {"n_train": 20, "seed": 3, "alpha": 0.01},
        "metric_records": [
            {
                "method": "OLS",
                "seed_id": 0,
                "phase": "validation",
                "noise_regime": "Gaussian",
                "contamination_rate": 0.0,
                "geometry": "None",
                "epsilon": None,
                "n_train": 20,
                "primary_rmse": None,
                "relative_error": 0.01,
                "task_id": "task0",
                "coefficients": [1.0, 2.0],
                "snapshot_diagnostics": {"attempt_count": 1},
            },
            {
                "method": "OLS",
                "seed_id": 0,
                "phase": "test",
                "noise_regime": "Gaussian",
                "contamination_rate": 0.1,
                "geometry": "A",
                "epsilon": 1.35,
                "n_train": 20,
                "primary_rmse": 0.2,
                "relative_error": 0.3,
                "task_id": "task1",
            },
            {
                "method": "OLS",
                "seed_id": 0,
                "phase": "test",
                "noise_regime": "Gaussian",
                "contamination_rate": 0.1,
                "geometry": "B",
                "epsilon": 1.35,
                "n_train": 20,
                "primary_rmse": 0.7,
                "relative_error": None,
                "task_id": "task2",
            },
        ],
        "analyses": {
            "metric_summaries": [
                {
                    "method": "OLS",
                    "noise_regime": "Gaussian",
                    "geometry": "B",
                    "metric": "primary_rmse",
                    "mean": 0.7,
                    "lower": 0.4,
                    "upper": 0.8,
                    "n": 30,
                    "bootstrap_seed": 320000,
                }
            ],
            "hypothesis": {
                "decision": "failure",
                "paired_difference": {"mean": -0.2, "upper": 0.01},
            },
        },
        "expected_task_ids": ["task0", "task1", "task2"],
        "completed_task_ids": ["task0", "task1", "task2"],
        "fit_attempt_records": [
            {
                "method": "OLS",
                "seed_id": 0,
                "geometry": "A",
                "warning_count": 1,
                "warning_categories": ["ConvergenceWarning"],
            },
            {
                "method": "OLS",
                "seed_id": 1,
                "geometry": "A",
                "warning_count": 2,
                "warning_categories": ["ConvergenceWarning", "RuntimeWarning"],
            },
            {
                "method": "OLS",
                "seed_id": 0,
                "geometry": "B",
                "warning_count": 0,
                "warning_categories": [],
            },
        ],
    }


def resolve_pointer(payload, pointer):
    for part in pointer[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        payload = payload[int(part)] if isinstance(payload, list) else payload[part]
    return payload


def test_nested_selected_result_reaches_scientific_evidence_with_raw_provenance(tmp_path):
    payload = outcomes()
    project, _, _ = selection(tmp_path, payload)
    result = selected_experiment(tmp_path, include_measurements=True)
    artifact = result["structured_result_artifact"]
    assert artifact["project_relative_path"] == "artifacts/results.json"
    assert artifact["packaged_path"] == "data/results.json"
    assert artifact["sha256"] == digest(project / "artifacts/results.json")
    assert artifact["bytes"] == (project / "artifacts/results.json").stat().st_size
    projected = expand_projection(result["structured_results"])
    assert len(projected["metric_records"]) == 3
    assert projected["metric_records"][0]["primary_rmse"] is None
    assert projected["analyses"] == payload["analyses"]
    assert (
        result["structured_results"]["raw_record_references"]["fit_attempt_records"]["record_count"]
        == 3
    )
    assert result["measurements"] == selected_measurements(tmp_path)
    for row in result["measurements"]:
        assert row["execution_id"] == "selected-execution"
        assert row["id"] == "m" + row["source"]["pointer"]
        assert row["value"] == resolve_pointer(payload, row["source"]["pointer"])


def test_result_hash_cannot_be_rebound_by_only_changing_selection_manifest(tmp_path):
    project, receipt_path, _ = selection(tmp_path, outcomes())
    result_path = project / "artifacts/results.json"
    altered = outcomes()
    altered["metric_records"][1]["primary_rmse"] = 9
    save_json(result_path, altered)
    receipt = json.loads(receipt_path.read_text())
    receipt["project_hashes"]["artifacts/results.json"] = digest(result_path)
    save_json(receipt_path, receipt)
    with pytest.raises(ValueError, match="selected execution output"):
        selected_experiment(tmp_path)


def test_multiple_result_files_require_explicit_selection(tmp_path):
    _, receipt_path, _ = selection(
        tmp_path, outcomes(), result_names=("results.json", "artifacts/results.json")
    )
    with pytest.raises(ValueError, match="Ambiguous structured results"):
        selected_experiment(tmp_path)
    receipt = json.loads(receipt_path.read_text())
    receipt["structured_result_path"] = "artifacts/results.json"
    save_json(receipt_path, receipt)
    assert (
        selected_experiment(tmp_path)["structured_result_artifact"]["project_relative_path"]
        == "artifacts/results.json"
    )


def test_compact_tables_round_trip_every_field_value_and_missing_null_distinction():
    rows = [
        {
            "factor": "a very long repeated name",
            "metric": i / 7,
            "null": None,
            "array": [1, 2],
            "nested": {"key": "value"},
            "integer": i % 3,
        }
        for i in range(50)
    ]
    rows[5].pop("null")
    rows[7]["nested"] = None
    table = compact_table(rows, source_pointer="/metric_records")
    assert table["row_count"] == 50
    assert table["source_pointer"] == "/metric_records"
    assert table["missing"] == {"null": [5]}
    assert expand_table(table) == rows
    assert len(json.dumps(table)) < len(json.dumps(rows))


def test_column_aliases_preserve_metric_names_nulls_and_missing_positions():
    rows = [
        {"rmse": 0.3, "clean_rmse": 0.3, "other": 0.3},
        {"rmse": None, "clean_rmse": None},
        {},
        {"rmse": 0.7, "clean_rmse": 0.7, "other": 0.8},
    ]
    table = compact_table(rows, source_pointer="/metric_records")
    assert table["column_aliases"] == {"rmse": "clean_rmse"}
    assert "other" in table["columns"]
    assert expand_table(table) == rows
    assert expand_table(table)[1]["rmse"] is None
    assert "rmse" not in expand_table(table)[2]


def test_canonical_json_task_ids_and_nested_identities_round_trip_exactly():
    rows = []
    for seed in range(30):
        for cell in range(5):
            identity = {"seed_id": seed, "geometry": f"完整条件-{cell}" * 8,
                        "method": "Huber", "epsilon": None, "fit_intercept": False}
            task = "task:" + json.dumps(identity, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":"))
            rows.append({"task_id": task, "identity": identity, "metric": seed / 3 + cell})
    table = compact_table(rows, source_pointer="/analyses/audited_conditions")
    assert "task_id" in table["json_string_columns"]
    assert "identity" in table["record_columns"]
    assert expand_table(table) == rows
    assert len(json.dumps(table, ensure_ascii=False)) < (
        len(json.dumps(rows, ensure_ascii=False)) / 2
    )
    table["json_string_columns"]["task_id"]["records"]["row_count"] -= 1
    with pytest.raises(ValueError):
        expand_table(table)


@pytest.mark.parametrize("variant", ["spacing", "escaped_unicode", "missing", "null", "opaque"])
def test_noncanonical_or_missing_task_ids_keep_original_bytes(variant):
    rows = [{"task_id": f'task:{{"seed_id":{i},"label":"中文"}}', "metric": i}
            for i in range(30)]
    if variant == "spacing":
        rows[0]["task_id"] = 'task:{ "seed_id": 0, "label": "中文" }'
    elif variant == "escaped_unicode":
        rows[0]["task_id"] = 'task:{"label":"\\u4e2d\\u6587","seed_id":0}'
    elif variant == "missing":
        rows[0].pop("task_id")
    elif variant == "null":
        rows[0]["task_id"] = None
    else:
        rows[0]["task_id"] = "external-task-reference"
    assert expand_table(compact_table(rows)) == rows


def test_grouped_factors_restore_interleaved_source_rows_and_measurement_pointers():
    rows = [
        {
            "method": f"method-{cell}",
            "geometry": f"geometry-{cell}",
            "phase": f"phase-{cell}",
            "noise_regime": f"noise-{cell}",
            "contamination_rate": cell / 10,
            "n_train": 100 + cell,
            "seed_id": seed,
            "rmse": seed + cell / 8,
            "primary_rmse": seed + cell / 8,
        }
        for seed in range(50)
        for cell in range(4)
    ]
    # A missing factor and explicit null remain distinct even with identical cells.
    rows[1].pop("geometry")
    rows[5]["geometry"] = None
    table = compact_table(rows, source_pointer="/metric_records")
    assert "row_groups" in table
    assert "seed_id" in table["columns"]
    assert "seed_id" not in table["group_columns"]
    assert expand_table(table) == rows
    indexes = [i for group in table["row_groups"] for i in group["source_row_indices"]]
    assert sorted(indexes) == list(range(len(rows)))
    assert indexes != list(range(len(rows)))
    raw = {"metric_records": rows}
    for group in table["row_groups"]:
        for source_index in group["source_row_indices"]:
            pointer = table["source_pointer"] + f"/{source_index}/rmse"
            assert resolve_pointer(raw, pointer) == rows[source_index]["rmse"]


@pytest.mark.parametrize("damage", ["duplicate", "missing"])
def test_group_decoder_rejects_lost_or_duplicate_source_rows(damage):
    table = {
        "format": "record-table-v1",
        "row_count": 2,
        "source_pointer": "/results",
        "group_columns": ["method"],
        "columns": ["rmse"],
        "row_groups": [
            {"group_values": ["OLS"], "source_row_indices": [0, 1], "rows": [[0.2], [0.4]]}
        ],
    }
    if damage == "duplicate":
        table["row_groups"][0]["source_row_indices"] = [0, 0]
    else:
        table["row_groups"][0]["source_row_indices"].pop()
        table["row_groups"][0]["rows"].pop()
    with pytest.raises(ValueError, match="duplicate|omit"):
        expand_table(table)


def test_all_rows_retained_and_fit_warning_groups_do_not_merge_geometries():
    payload = outcomes()
    artifact = {"packaged_path": "data/results.json", "sha256": "hash"}
    projected = project_structured_results(payload, artifact)
    assert expand_table(projected["metric_records"])[2]["primary_rmse"] == 0.7
    diagnostics = {
        row["geometry"]: row for row in expand_table(projected["fit_attempt_diagnostics"])
    }
    assert diagnostics["A"]["fit_attempt_count"] == 2
    assert diagnostics["A"]["warning_count"] == 3
    assert diagnostics["A"]["warning_categories"] == [
        {"category": "ConvergenceWarning", "count": 2},
        {"category": "RuntimeWarning", "count": 1},
    ]
    assert diagnostics["B"]["fit_attempt_count"] == 1
    assert sum(row["fit_attempt_count"] for row in diagnostics.values()) == len(
        payload["fit_attempt_records"]
    )


def test_measurements_preserve_factors_and_statistics_without_treating_config_as_data():
    measurements = structured_measurements(outcomes(), "execution-a")
    by_pointer = {row["source"]["pointer"]: row for row in measurements}
    assert "/metric_records/0/primary_rmse" not in by_pointer
    assert by_pointer["/metric_records/0/relative_error"]["value"] == 0.01
    a = by_pointer["/metric_records/1/primary_rmse"]
    b = by_pointer["/metric_records/2/primary_rmse"]
    assert a["dimensions"]["geometry"] == "A"
    assert b["dimensions"]["geometry"] == "B"
    assert a["id"] != b["id"]
    assert a["dimensions"]["epsilon"] == 1.35
    assert by_pointer["/analyses/metric_summaries/0/mean"]["metric"] == "primary_rmse.mean"
    assert by_pointer["/analyses/hypothesis/paired_difference/mean"]["value"] == -0.2
    assert not any(
        row["metric"] in {"n_train", "seed_id", "bootstrap_seed", "n"} for row in measurements
    )
    assert not any(row["source"]["pointer"].startswith("/configuration") for row in measurements)


def test_measurement_pointer_escaping_and_nonfinite_values():
    payload = {"metrics": {"condition": "x", "a/b~c": 0.7}}
    row = structured_measurements(payload, "e")[0]
    assert row["id"] == "m/metrics/a~1b~0c"
    assert resolve_pointer(payload, row["source"]["pointer"]) == row["value"]
    with pytest.raises(ValueError, match="Non-finite structured measurement"):
        structured_measurements({"metrics": {"rmse": float("nan")}}, "e")


def test_scalar_only_study_keeps_legacy_measurement_locator(tmp_path):
    selection(tmp_path, {}, result_names=())
    rows = selected_measurements(tmp_path)
    assert len(rows) == 1
    assert rows[0]["source"] == {"path": "data/measurements-raw.json", "pointer": "/metrics/rmse"}
    assert rows[0]["value"] == 0.2


def test_measurement_vectors_keep_positions_without_indexing_parameter_arrays():
    payload = {
        "analyses": {
            "selection": [
                {
                    "seed_id": 3,
                    "candidate_epsilons": [1.01, 1.35],
                    "candidate_clean_test_rmse": [0.4, None],
                    "metadata": {"version": 3},
                }
            ]
        }
    }
    rows = structured_measurements(payload, "e")
    assert len(rows) == 1
    assert rows[0]["source"]["pointer"] == "/analyses/selection/0/candidate_clean_test_rmse/0"
    assert rows[0]["dimensions"]["candidate_epsilons"] == [1.01, 1.35]
    assert rows[0]["dimensions"]["element_index"] == 0
    assert rows[0]["value"] == 0.4


def test_simple_root_metric_schema_does_not_turn_metadata_integers_into_measurements():
    rows = structured_measurements({"rmse": 0.2, "version": 3, "seed": 7}, "e")
    assert len(rows) == 1
    assert rows[0]["source"]["pointer"] == "/rmse"
    assert rows[0]["metric"] == "rmse"


def reviewed_figure(root):
    project, receipt_path, execution_path = selection(root, outcomes())
    image = project / "artifacts/figure.png"
    image.write_bytes(b"original image bytes")
    execution = json.loads(execution_path.read_text())
    execution["provenance"]["output_sha256"]["artifacts/figure.png"] = digest(image)
    save_json(execution_path, execution)
    receipt = json.loads(receipt_path.read_text())
    receipt["project_hashes"]["artifacts/figure.png"] = digest(image)
    receipt["execution_receipt_sha256"] = digest(execution_path)
    save_json(receipt_path, receipt)
    copied = root / "stage-14/charts/accepted.png"
    copied.parent.mkdir(parents=True)
    copied.write_bytes(image.read_bytes())
    manifest = root / "stage-14/charts/figure_manifest.json"
    record = {
        "review_passed": True,
        "file_path": "charts/accepted.png",
        "sha256": digest(image),
        "execution_id": receipt["execution_id"],
        "selected_project": receipt["selected_project"],
        "project_path": "artifacts/figure.png",
        "selection_receipt": {
            "path": str(receipt_path.relative_to(root)),
            "sha256": digest(receipt_path),
        },
    }
    save_json(manifest, [record])
    return copied, manifest, record


def test_reviewed_figure_rejects_changed_copy_and_preserves_legacy_manifest(tmp_path):
    copied, manifest, record = reviewed_figure(tmp_path)
    assert reviewed_figures(tmp_path) == [record]
    copied.write_bytes(b"altered after scientific review")
    with pytest.raises(ValueError, match="bytes changed"):
        reviewed_figures(tmp_path)
    legacy = {"review_passed": True, "file_path": "charts/accepted.png"}
    save_json(manifest, [legacy])
    assert reviewed_figures(tmp_path) == [legacy]


@pytest.mark.parametrize("changed", ["execution_id", "selected_project", "selection_receipt"])
def test_reviewed_figure_rejects_stale_execution_identity(tmp_path, changed):
    _, manifest, record = reviewed_figure(tmp_path)
    record[changed] = "stale"
    save_json(manifest, [record])
    with pytest.raises(ValueError, match="current selected execution"):
        reviewed_figures(tmp_path)


def test_figure_reviewed_against_previous_selection_cannot_follow_new_selection(tmp_path):
    reviewed_figure(tmp_path)
    previous = tmp_path / "stage-12/selection_receipt.json"
    save_json(tmp_path / "stage-13/selection_receipt.json", json.loads(previous.read_text()))
    with pytest.raises(ValueError, match="current selected execution"):
        reviewed_figures(tmp_path)
