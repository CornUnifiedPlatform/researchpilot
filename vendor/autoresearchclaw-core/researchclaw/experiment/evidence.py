"""Scientific views of a hash-verified result document.

The original document is the authority. Tables preserve every outcome row and
its original position; references identify ancillary plans, fit logs and model
parameters that should not be copied repeatedly into prose prompts. No numeric
value is rounded, pooled across conditions, or replaced when it is null.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

_IDENTITIES = {
    "condition",
    "method",
    "model",
    "algorithm",
    "dataset",
    "regime",
    "noise_regime",
    "phase",
    "geometry",
    "predictor_covariance",
    "fit_intercept",
    "contamination_rate",
    "effective_contamination_rate",
    "row_selection",
    "perturbation_sign",
    "amplitude_over_sigma",
    "epsilon",
    "task_epsilon",
    "attempt_epsilon",
    "attempt_alpha",
    "alpha",
    "n_train",
    "n_test",
    "p",
    "seed",
    "seed_id",
    "fold",
    "fold_index",
    "subsample_index",
    "subsample_size",
    "analysis_role",
    "selection_scope",
    "comparison",
    "contrast",
    "contrast_order",
    "held_out_geometry",
    "amplitude_reference",
    "amplitude_range",
    "split",
    "variant",
    "treatment",
    "dose",
    "noise_level",
    "missingness_rate",
    "missing_rate",
    "missing_fraction",
    "train_size",
    "test_size",
    "sample_size",
    "n_samples",
    "candidate_epsilons",
}
_NON_MEASUREMENTS = _IDENTITIES | {
    "task_id",
    "cell_index",
    "attempt_index",
    "bootstrap_seed",
    "master_seed",
    "random_state",
    "n",
    "n_observations",
    "count",
    "completed_fit_count",
    "requested_task_count",
    "successful_fit_count",
    "failed_fit_count",
    "fit_attempt_count",
    "task_record_count",
    "attempt_count",
    "attempts",
    "cells_per_seed",
    "complete_seed_paths",
    "bootstrap_draws",
    "cv_folds",
    "cpu_thread_limit",
    "n_jobs",
    "cache_hit",
    "cache_source_phase",
    "configuration",
    "hyperparameters",
    "metadata",
    "settings",
    "protocol",
}
_OUTCOME_TABLES = {
    "metric_records",
    "measurements",
    "raw_metrics",
    "per_seed_results",
    "per_seed_metrics",
    "results",
    "metrics",
}
_ROOT_METRICS = {
    "primary_metric",
    "accuracy",
    "balanced_accuracy",
    "precision",
    "recall",
    "f1",
    "macro_f1",
    "auc",
    "auroc",
    "loss",
    "error",
    "mse",
    "rmse",
    "mae",
    "r2",
}
_ANCILLARY_RECORDS = {
    "task_plan",
    "expected_task_ids",
    "completed_task_ids",
    "successful_task_ids",
    "fit_attempt_records",
    "selection_checkpoints",
}
_ANCILLARY_COLUMNS = {"task_id", "coefficients", "snapshot_diagnostics"}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def pointer_part(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def discover_result_artifact(
    root: Path,
    project: Path,
    project_hashes: dict,
    execution: dict,
    *,
    selected_path: str | None = None,
) -> tuple[dict, dict | list] | None:
    """Find one declared results.json, never choose a newest/richest candidate.

    Production executions bind results to the parent's output hash manifest as
    well as the selection manifest. Missing provenance is allowed only for the
    legacy receipt format, which has no provenance field at all.
    """
    candidates = sorted(name for name in project_hashes if Path(name).name == "results.json")
    if selected_path is not None:
        if selected_path not in candidates:
            raise ValueError("Explicit structured result is absent from selected hashes")
        candidates = [selected_path]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError("Ambiguous structured results: selection must name one result artifact")
    name = candidates[0]
    path = (project / name).resolve()
    path.relative_to(project.resolve())
    digest = file_sha256(path)
    if digest != project_hashes[name]:
        raise ValueError("Selected structured result changed")
    if "provenance" in execution:
        if execution["provenance"].get("output_sha256", {}).get(name) != digest:
            raise ValueError("Structured result is not bound to the selected execution output")
    with path.open(encoding="utf-8") as stream:
        payload = json.load(stream)
    if not isinstance(payload, (dict, list)):
        raise ValueError("Structured results must be an object or a list of measurements")
    artifact = {
        "path": str(path.relative_to(root.resolve())),
        "project_relative_path": name,
        "packaged_path": "data/results.json",
        "sha256": digest,
        "bytes": path.stat().st_size,
    }
    return artifact, payload


def compact_table(rows: list[dict], *, source_pointer: str = "") -> dict:
    """Losslessly encode records with constants and per-column dictionaries.

    Row i always denotes source_pointer/i. A dictionary-encoded cell is an index
    into dictionaries[column]; missing entries are distinguished from JSON null.
    ``expand_table`` is the executable decoding contract.
    """
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Compact tables require object rows")
    columns = sorted({key for row in rows for key in row})
    constants, dictionaries, missing, aliases, string_columns = {}, {}, {}, {}, {}
    record_columns = {}
    identical_columns = {}
    encoded_columns = {}
    for key in columns:
        values = [row.get(key) for row in rows]
        absent = [i for i, row in enumerate(rows) if key not in row]
        if absent:
            missing[key] = absent
        serialized = [_json(value) for value in values]
        if values and not absent and len(set(serialized)) == 1:
            constants[key] = values[0]
            continue
        signature = (tuple(serialized), tuple(absent))
        if signature in identical_columns:
            aliases[key] = identical_columns[signature]
            missing.pop(key, None)
            continue
        identical_columns[signature] = key
        # Task identities sometimes repeat a complete canonical JSON object for
        # every seed. Factor those objects without losing a single original byte.
        if key == "task_id" and not absent and all(
            isinstance(value, str) and value.startswith("task:{") for value in values
        ):
            try:
                identities = [json.loads(value[5:]) for value in values]
                canonical = ["task:" + json.dumps(
                    value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                    allow_nan=False,
                ) for value in identities]
                if all(isinstance(value, dict) for value in identities) and canonical == values:
                    encoded = {
                        "prefix": "task:", "sort_keys": True,
                        "records": compact_table(identities),
                    }
                    if len(_json(encoded)) < len(_json(values)):
                        string_columns[key] = encoded
                        continue
            except (ValueError, TypeError):
                pass
        if not absent and values and all(
            isinstance(value, dict) and "format" not in value for value in values
        ):
            encoded = compact_table(values)
            if len(_json(encoded)) < len(_json(values)):
                record_columns[key] = encoded
                continue
        unique = list(dict.fromkeys(serialized))
        indexes = {value: index for index, value in enumerate(unique)}
        dictionary_cells = [indexes[value] for value in serialized]
        # Encode only when it actually reduces the serialized representation.
        if len(_json(dictionary_cells)) + sum(map(len, unique)) + len(unique) < len(_json(values)):
            dictionaries[key] = [json.loads(value) for value in unique]
            encoded_columns[key] = dictionary_cells
        else:
            encoded_columns[key] = values
    varying = [key for key in columns
               if key not in constants and key not in aliases and key not in string_columns
               and key not in record_columns]
    table = {
        "format": "record-table-v1",
        "source_pointer": source_pointer,
        "row_count": len(rows),
        "columns": varying,
        "rows": [[encoded_columns[key][i] for key in varying] for i in range(len(rows))],
    }
    if constants:
        table["constants"] = constants
    if dictionaries:
        table["dictionaries"] = dictionaries
    if missing:
        table["missing"] = missing
    if aliases:
        table["column_aliases"] = aliases
    if string_columns:
        table["json_string_columns"] = string_columns
    if record_columns:
        table["record_columns"] = record_columns
    # Factorial studies repeat the same identity cells for every seed. Share
    # those cells while retaining original row positions and global dictionaries.
    group_columns = [
        key
        for key in varying
        if key in _IDENTITIES
        and key not in {"seed", "seed_id", "fold", "fold_index", "subsample_index"}
    ]
    if not group_columns:
        return table
    group_indexes = [varying.index(key) for key in group_columns]
    remaining_indexes = [i for i, key in enumerate(varying) if key not in group_columns]
    groups = {}
    missing_sets = {key: set(indexes) for key, indexes in missing.items()}
    for index, cells in enumerate(table["rows"]):
        group_values = [cells[i] for i in group_indexes]
        absent = [key for key in group_columns if index in missing_sets.get(key, ())]
        identity = _json([group_values, absent])
        group = groups.setdefault(
            identity,
            {"group_values": group_values, "source_row_indices": [], "rows": []},
        )
        group["source_row_indices"].append(index)
        group["rows"].append([cells[i] for i in remaining_indexes])
    if len(groups) >= len(rows):
        return table
    grouped = {key: value for key, value in table.items() if key != "rows"}
    grouped["columns"] = [varying[i] for i in remaining_indexes]
    grouped["group_columns"] = group_columns
    grouped["row_groups"] = list(groups.values())
    return grouped if len(_json(grouped)) < len(_json(table)) else table


def expand_table(table: dict) -> list[dict]:
    """Restore all records, preserving omitted fields separately from nulls."""
    if table.get("format") != "record-table-v1":
        raise ValueError("Unknown compact record format")
    result = []
    missing = {key: set(indexes) for key, indexes in table.get("missing", {}).items()}
    string_columns = {}
    record_columns = {}
    for key, encoding in table.get("record_columns", {}).items():
        records = expand_table(encoding)
        if len(records) != table["row_count"]:
            raise ValueError("Nested object column row count mismatch")
        record_columns[key] = records
    for key, encoding in table.get("json_string_columns", {}).items():
        records = expand_table(encoding["records"])
        if len(records) != table["row_count"]:
            raise ValueError("JSON string column row count mismatch")
        string_columns[key] = [encoding["prefix"] + json.dumps(
            record, ensure_ascii=False, sort_keys=encoding["sort_keys"],
            separators=(",", ":"), allow_nan=False,
        ) for record in records]

    def restore(index: int, values: dict) -> dict:
        row = dict(table.get("constants", {}))
        row.update({key: values[index] for key, values in record_columns.items()})
        row.update({key: values[index] for key, values in string_columns.items()})
        for key, value in values.items():
            if index in missing.get(key, ()):
                continue
            dictionary = table.get("dictionaries", {}).get(key)
            row[key] = dictionary[value] if dictionary is not None else value
        for alias, canonical in table.get("column_aliases", {}).items():
            if canonical in row:
                row[alias] = row[canonical]
        return row

    if "row_groups" in table:
        indexed = {}
        for group in table["row_groups"]:
            factors = dict(zip(table["group_columns"], group["group_values"], strict=True))
            for index, cells in zip(group["source_row_indices"], group["rows"], strict=True):
                if (
                    type(index) is not int
                    or not 0 <= index < table["row_count"]
                    or index in indexed
                ):
                    raise ValueError("Invalid or duplicate original row index in compact groups")
                indexed[index] = restore(
                    index, {**factors, **dict(zip(table["columns"], cells, strict=True))}
                )
        if len(indexed) != table["row_count"]:
            raise ValueError("Compact groups omit original rows")
        result = [indexed[index] for index in range(table["row_count"])]
    else:
        for index, cells in enumerate(table["rows"]):
            result.append(restore(index, dict(zip(table["columns"], cells, strict=True))))
    if len(result) != table["row_count"]:
        raise ValueError("Compact record row count mismatch")
    return result


def expand_projection(value: Any) -> Any:
    """Decode nested tables for deterministic consumers, never to enlarge prompts."""
    if isinstance(value, dict):
        if value.get("format") == "record-table-v1":
            return [expand_projection(row) for row in expand_table(value)]
        return {key: expand_projection(child) for key, child in value.items()}
    if isinstance(value, list):
        return [expand_projection(child) for child in value]
    return value


def _compact(value: Any, pointer: str) -> Any:
    if isinstance(value, dict):
        return {
            key: _compact(child, pointer + "/" + pointer_part(key)) for key, child in value.items()
        }
    if isinstance(value, list):
        if value and all(isinstance(row, dict) for row in value):
            return compact_table(
                [
                    {
                        key: _compact(child, f"{pointer}/{i}/{pointer_part(key)}")
                        for key, child in row.items()
                    }
                    for i, row in enumerate(value)
                ],
                source_pointer=pointer,
            )
        return [_compact(child, f"{pointer}/{i}") for i, child in enumerate(value)]
    return value


def _raw_reference(value: Any, pointer: str, artifact: dict) -> dict:
    return {
        "source": {"path": artifact["packaged_path"], "pointer": pointer},
        "sha256": artifact["sha256"],
        "record_count": len(value) if isinstance(value, (list, dict)) else None,
        "scope": "Complete original records retained in the canonical result artifact",
    }


def _fit_diagnostics(rows: list[dict]) -> list[dict]:
    """Account for every attempt and warning, without presenting CV as test data."""
    groups = {}
    for row in rows:
        identities = {
            key: value
            for key, value in row.items()
            if key in _IDENTITIES
            and key not in {"seed", "seed_id", "fold", "fold_index", "subsample_index"}
        }
        if "role" in row:
            identities["role"] = row["role"]
        key = json.dumps(identities, sort_keys=True, allow_nan=False)
        group = groups.setdefault(
            key,
            {
                **identities,
                "fit_attempt_count": 0,
                "warning_categories": Counter(),
                "diagnostic_messages": Counter(),
            },
        )
        group["fit_attempt_count"] += 1
        for field, value in row.items():
            if field.endswith("warning_count") and isinstance(value, (int, float)):
                group[field] = group.get(field, 0) + value
        categories = row.get("warning_categories", [])
        if isinstance(categories, list):
            group["warning_categories"].update(_json(item) for item in categories)
        for field in ("warnings", "warning_messages", "exception", "error", "error_message"):
            detail = row.get(field)
            if isinstance(detail, (str, dict)) and detail:
                group["diagnostic_messages"][_json({"field": field, "detail": detail})] += 1
            elif isinstance(detail, list):
                group["diagnostic_messages"].update(
                    _json({"field": field, "detail": item}) for item in detail
                )
    for group in groups.values():
        group["warning_categories"] = [
            {"category": json.loads(category), "count": count}
            for category, count in sorted(group["warning_categories"].items())
        ]
        group["diagnostic_messages"] = [
            {**json.loads(detail), "count": count}
            for detail, count in sorted(group["diagnostic_messages"].items())
        ]
    return list(groups.values())


def project_structured_results(payload: dict | list, artifact: dict) -> dict | list:
    """Complete outcome/analysis projection; ancillary records use exact locators.

    This is a semantic view, not a substitute for the original result artifact.
    Unknown fields remain intact. Callers must batch whole records if their model
    cannot accept this entire view; a serialized prefix is never a valid view.
    """
    if not isinstance(payload, dict):
        return _compact(payload, "")
    result = {}
    references = {}
    for key, value in payload.items():
        pointer = "/" + pointer_part(key)
        if key in _ANCILLARY_RECORDS and isinstance(value, list):
            references[key] = _raw_reference(value, pointer, artifact)
            if key == "fit_attempt_records" and all(isinstance(row, dict) for row in value):
                result["fit_attempt_diagnostics"] = compact_table(_fit_diagnostics(value))
                result["fit_attempt_diagnostics"]["derived_from"] = references[key]["source"]
                result["fit_attempt_diagnostics"]["measurement_id_scope"] = (
                    "Derived diagnostic totals have no direct scalar source pointer; "
                    "cite indexed outcome or analysis measurements for quantitative claims."
                )
            continue
        if (
            key in _OUTCOME_TABLES
            and isinstance(value, list)
            and all(isinstance(row, dict) for row in value)
        ):
            ancillary = sorted(
                {field for row in value for field in row if field in _ANCILLARY_COLUMNS}
            )
            records = [
                {
                    field: _compact(item, f"{pointer}/{index}/{pointer_part(field)}")
                    for field, item in row.items()
                    if field not in _ANCILLARY_COLUMNS
                }
                for index, row in enumerate(value)
            ]
            result[key] = compact_table(records, source_pointer=pointer)
            if ancillary:
                result[key]["ancillary_columns"] = {
                    "columns": ancillary,
                    "source_path": artifact["packaged_path"],
                    "pointer_template": pointer + "/{row_index}/{column}",
                    "scope": (
                        "Fitted parameters and detailed per-fit diagnostics "
                        "retained in full raw data"
                    ),
                }
        else:
            result[key] = _compact(value, pointer)
    result["raw_record_references"] = references
    result["result_artifact"] = artifact
    result["table_encoding"] = (
        "record-table-v1: each row retains its original zero-based source position; "
        "columns give cell names, constants apply to every row, dictionaries map encoded "
        "cell indexes to exact values, missing lists omitted-field row indexes. "
        "column_aliases maps original column names to a stored column with identical "
        "values AND missing positions; aliases retain their own metric names and source pointers. "
        "A grouped table replaces rows with row_groups: group_columns names the factors, "
        "each group's group_values supplies their shared cells, and its rows supplies the "
        "remaining columns. The same global dictionaries decode both sets of cells. "
        "source_row_indices[j] is the ORIGINAL row index for group.rows[j], used for "
        "source pointers, missing positions and measurement IDs; never use its local group index. "
        "json_string_columns encodes exact task-ID strings: expand its nested records table "
        "at the same original row index, serialize that object as compact JSON with sort_keys "
        "as specified and Unicode unchanged, then prepend prefix. No task identity is omitted. "
        "record_columns stores nested object-valued columns as complete tables: restore the "
        "object at the SAME original row index and assign it to that column. "
        "Null is unavailable/not applicable, never zero. All outcome rows are included."
    )
    result["measurement_id_encoding"] = (
        "Each indexed scalar measurement has ID 'm' + its exact original JSON pointer, "
        "e.g. m/metric_records/0/rmse or m/analyses/metric_summaries/0/mean. "
        "For tables use source_pointer + '/' + original row index + '/' + original column. "
        "For row_groups get the original row index from source_row_indices, not group position. "
        "JSON pointer escapes '~' as '~0' and '/' as '~1'. Identity parameters, seeds, "
        "counts and null values are not measured outcomes. "
        "Execution identity is retained separately."
    )
    return result


def project_model_results(payload: dict | list, artifact: dict) -> dict:
    """Describe the selected study without resending every replicate and audit row.

    This model-only view is deliberately a summary, not a lossless record table
    or a claim that the referenced records were individually reviewed. The full
    projection and measurement index remain available to deterministic consumers.
    Existing aggregate analyses and their original pointers are preserved.
    """
    payload = expand_projection(payload)
    analyses = payload.get("analyses", {}) if isinstance(payload, dict) else {}
    recorded_summaries = isinstance(analyses, dict) and bool(analyses.get("metric_summaries"))
    replicate_fields = {"seed", "seed_id", "fold", "fold_index", "subsample_index"}
    excluded_fields = _ANCILLARY_COLUMNS | {
        "cache_hit", "cache_source_phase", "attempt_index", "cell_index",
    }

    def reference(value: Any, pointer: str) -> dict:
        return {**_raw_reference(value, pointer, artifact),
                "scope": "Detailed records retained in the source artifact; not embedded "
                         "or individually reviewed by this model summary."}

    def outcomes(rows: list[dict], pointer: str) -> dict:
        groups = {}
        for row in rows:
            # Keep all explicit factors, plus otherwise unknown textual labels.
            # Numerical seed/fold IDs are replicates, never condition factors.
            dimensions = {
                key: value for key, value in row.items()
                if key not in replicate_fields | excluded_fields
                and (key in _IDENTITIES or isinstance(value, str))
            }
            key = json.dumps(dimensions, sort_keys=True, ensure_ascii=False)
            group = groups.setdefault(key, {"dimensions": dimensions, "record_count": 0,
                                            "seeds": set(), "metrics": {}})
            group["record_count"] += 1
            if "seed_id" in row or "seed" in row:
                group["seeds"].add(_json(row.get("seed_id", row.get("seed"))))
            if recorded_summaries:
                continue
            for name, value in row.items():
                if name in _NON_MEASUREMENTS | excluded_fields:
                    continue
                if value is not None and (type(value) not in (float, int) or not math.isfinite(value)):
                    continue
                values = group["metrics"].setdefault(name, [])
                values.append(value)
        summaries = []
        for group in groups.values():
            metrics = {}
            for name, values in group["metrics"].items():
                measured = [value for value in values if value is not None]
                metrics[name] = {
                    "count": len(measured), "null_count": len(values) - len(measured),
                    "missing_count": group["record_count"] - len(values),
                    "mean": math.fsum(measured) / len(measured) if measured else None,
                    "min": min(measured) if measured else None,
                    "max": max(measured) if measured else None,
                }
            summary = {**group["dimensions"], "record_count": group["record_count"],
                       "seed_count": len(group["seeds"])}
            if not recorded_summaries:
                summary["metrics"] = metrics
            summaries.append(summary)
        result = {
            "format": "condition-summary-v1", **reference(rows, pointer),
            "group_count": len(summaries), "groups": _compact(summaries, ""),
            "statistic_scope": "Descriptive means and ranges across all recorded replicates "
                               "within each exact condition and method. No confidence interval "
                               "is inferred here. These derived values have no direct scalar "
                               "measurement IDs; cite the recorded analyses for formal claims.",
        }
        if recorded_summaries:
            result["aggregate_analysis_source"] = {
                "path": artifact["packaged_path"], "pointer": "/analyses/metric_summaries",
            }
            result["statistic_scope"] = (
                "Coverage of every exact condition and method across all recorded replicates. "
                "Use the existing analyses.metric_summaries for recorded means and intervals; "
                "they are not recalculated or repeated here. Other outcomes remain available "
                "in the complete source records."
            )
        return result

    def visit(value: Any, pointer: str) -> Any:
        if isinstance(value, dict):
            return {key: visit(child, pointer + "/" + pointer_part(key))
                    for key, child in value.items()}
        if isinstance(value, list):
            # Retain small exception lists (e.g. seven unresolved collisions).
            # Aggregate tables have no replicate identity and stay complete.
            if len(value) > 16 and any(
                isinstance(row, dict) and (replicate_fields | {"task_id"}).intersection(row)
                for row in value
            ):
                return reference(value, pointer)
            return _compact([
                visit(row, f"{pointer}/{index}") for index, row in enumerate(value)
            ], pointer)
        return value

    result = {}
    items = payload.items() if isinstance(payload, dict) else [("metric_records", payload)]
    for key, value in items:
        pointer = "/" + pointer_part(key) if isinstance(payload, dict) else ""
        if key in {"table_encoding", "measurement_id_encoding", "result_artifact"}:
            continue
        if key in _ANCILLARY_RECORDS and isinstance(value, list):
            result[key] = reference(value, pointer)
        elif key in _OUTCOME_TABLES and isinstance(value, list) and all(
            isinstance(row, dict) for row in value
        ):
            result[key] = outcomes(value, pointer)
        else:
            result[key] = visit(value, pointer)
    result["result_artifact"] = artifact
    result["projection_scope"] = (
        "Model summary of the complete selected study. Existing aggregate analyses are "
        "included; detailed replicate and audit records remain in the original artifact. "
        "This projection does not assert individual review or scientific approval."
    )
    result["measurement_id_encoding"] = (
        "Recorded analysis scalar IDs are 'm' + their original JSON pointer. "
        "record-table-v1 source_pointer and original row indices locate those values. "
        "condition-summary-v1 statistics are derived and have no direct scalar IDs. "
        "Full outcome and analysis measurement indexes are retained for publication."
    )
    return result


def structured_measurements(
    payload: dict | list,
    execution_id: str,
    *,
    source_path: str = "data/results.json",
) -> list[dict]:
    """Index outcome and analysis scalars, excluding protocol/settings metadata.

    IDs expose the exact original JSON pointer within the selected execution. Numerical factors
    remain identity dimensions, not additional observations. Null remains in the
    complete evidence table but cannot become a scalar measurement.
    """
    measurements = []

    def emit(value: Any, pointer: str, identity: dict, metric: str, unit: str) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        if not math.isfinite(value):
            raise ValueError(f"Non-finite structured measurement at {pointer}")
        condition = (
            identity.get("condition")
            or identity.get("method")
            or identity.get("model")
            or identity.get("comparison")
            or "aggregate"
        )
        measurements.append(
            {
                "id": "m" + pointer,
                "metric": metric,
                "value": value,
                "unit": unit,
                "condition": str(condition),
                "dimensions": dict(identity),
                "execution_id": execution_id,
                "source": {"path": source_path, "pointer": pointer},
            }
        )

    def walk(value: Any, pointer: str, identity: dict, metric_path: tuple[str, ...] = ()) -> None:
        if isinstance(value, list):
            for index, row in enumerate(value):
                child_pointer = f"{pointer}/{index}"
                if isinstance(row, (dict, list)):
                    walk(row, child_pointer, identity, metric_path)
                else:
                    emit(
                        row,
                        child_pointer,
                        {**identity, "element_index": index},
                        ".".join(metric_path),
                        "as_defined_in_protocol",
                    )
            return
        if not isinstance(value, dict):
            return
        local = dict(identity)
        for key, child in value.items():
            if key != "task_id" and (
                key in _IDENTITIES or (key.endswith("_id") and not isinstance(child, (dict, list)))
            ):
                local[key] = child
            elif isinstance(child, str) and key in {
                "condition",
                "method",
                "model",
                "comparison",
                "contrast",
            }:
                local[key] = child
        declared = value.get("metric")
        for key, child in value.items():
            child_pointer = pointer + "/" + pointer_part(key)
            if key in _NON_MEASUREMENTS or key.endswith(("_id", "_ids", "_seed", "_index")):
                continue
            if key in _ANCILLARY_COLUMNS:
                continue
            if isinstance(child, (dict, list)):
                walk(child, child_pointer, local, (*metric_path, key))
                continue
            metric = (
                ".".join((str(declared), key))
                if isinstance(declared, str)
                else ".".join((*metric_path, key))
            )
            emit(child, child_pointer, local, metric, value.get("unit", "as_defined_in_protocol"))

    if isinstance(payload, list):
        walk(payload, "", {})
    else:
        for key, value in payload.items():
            if key in _OUTCOME_TABLES or key in {
                "analyses",
                "analysis",
                "summaries",
                "condition_summaries",
                "per_condition",
                "conditions",
            }:
                walk(value, "/" + pointer_part(key), {})
            elif key in _ROOT_METRICS:
                emit(value, "/" + pointer_part(key), {}, key, "as_defined_in_protocol")
    return measurements
