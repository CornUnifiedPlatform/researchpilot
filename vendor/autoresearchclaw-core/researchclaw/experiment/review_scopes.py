"""Whole-record review scopes for large, additive, seed-indexed audit logs.

The global view retains every original outcome and aggregate analysis. Detailed
new audit arrays are partitioned, never sampled; their original pointers remain
authoritative in each scope. Successful review manifests can carry those exact
locators forward without copying the complete audit log into every prose prompt.
"""

from __future__ import annotations

import copy
import hashlib
import json

from researchclaw.experiment.evidence import (
    _compact,
    compact_table,
    expand_projection,
    pointer_part,
)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def at_pointer(document, pointer):
    for part in pointer.lstrip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        document = document[int(part)] if isinstance(document, list) else document[part]
    return document


def _replace(document, pointer, value):
    parent, _, key = pointer.rpartition("/")
    target = at_pointer(document, parent) if parent else document
    target[key.replace("~1", "/").replace("~0", "~")] = value


def _new_seed_arrays(old, new, pointer="/analyses", *, added=False):
    if isinstance(new, dict):
        for key, value in new.items():
            exists = isinstance(old, dict) and key in old
            yield from _new_seed_arrays(
                old[key] if exists else None, value,
                pointer + "/" + pointer_part(key), added=added or not exists,
            )
    elif (
        added and isinstance(new, list) and len(new) >= 100
        and all(isinstance(row, dict) and type(row.get("seed_id")) is int for row in new)
    ):
        yield pointer, new


def _scoped_table(rows, indices, pointer):
    # A subset must never advertise its local index as an original array index.
    return compact_table([
        {"source_pointer": f"{pointer}/{index}",
         "record": _compact(rows[index], f"{pointer}/{index}")}
        for index in indices
    ])


def build_review_scopes(review_input, baseline, candidate, *, seeds_per_batch=5):
    arrays = dict(_new_seed_arrays(baseline["analyses"], candidate["analyses"]))
    if not arrays:
        return None
    if seeds_per_batch < 1:
        raise ValueError("A review batch must contain at least one seed")
    seeds = sorted({row["seed_id"] for rows in arrays.values() for row in rows})
    batches = [seeds[i:i + seeds_per_batch] for i in range(0, len(seeds), seeds_per_batch)]
    coverage = []
    for pointer, rows in arrays.items():
        assignments = []
        for i, selected_seeds in enumerate(batches, 1):
            indices = [j for j, row in enumerate(rows) if row["seed_id"] in selected_seeds]
            if indices:
                assignments.append({"scope_id": f"seed-audit-{i:03d}", "indices": indices})
        assigned = [index for item in assignments for index in item["indices"]]
        if sorted(assigned) != list(range(len(rows))):
            raise ValueError("Scientific audit scopes do not cover every original record once")
        coverage.append({
            "source_pointer": pointer, "record_count": len(rows),
            "records_sha256": hashlib.sha256(_encoded(rows).encode()).hexdigest(),
            "assignments": assignments,
        })
    manifest = {
        "format": "scientific-review-scopes-v1",
        "candidate_sha256": review_input["candidate_artifact"]["sha256"],
        "required_scope_ids": ["global"] + [f"seed-audit-{i:03d}" for i in range(1, len(batches) + 1)],
        "seed_ids": seeds, "arrays": coverage,
    }
    global_input = copy.deepcopy(review_input)
    global_results = global_input.pop("current_complete_results")
    global_input["scoped_results"] = global_results
    for item in coverage:
        _replace(global_results, item["source_pointer"], {
            "scope": "Every detailed record is assigned to mandatory separate seed audit reviews",
            "source_pointer": item["source_pointer"], "record_count": item["record_count"],
            "records_sha256": item["records_sha256"],
            "scope_ids": [a["scope_id"] for a in item["assignments"]],
        })
    global_input["review_scope"] = {
        "scope_id": "global", "kind": "global",
        "scope": "All original outcomes, all seeds and all aggregate analyses; detailed new audit arrays are reviewed separately",
        "withheld_arrays": list(arrays),
    }
    scopes = [global_input]
    full_metrics = review_input["current_complete_results"].get("metric_records")
    metrics = expand_projection(full_metrics)
    if not isinstance(metrics, list) or any(type(row.get("seed_id")) is not int for row in metrics):
        raise ValueError("Seed-scoped review requires explicit seed_id in supporting outcomes")
    for i, selected_seeds in enumerate(batches, 1):
        item = copy.deepcopy(global_input)
        scope_id = f"seed-audit-{i:03d}"
        expected = []
        for entry in coverage:
            indices = next((a["indices"] for a in entry["assignments"] if a["scope_id"] == scope_id), [])
            pointer = entry["source_pointer"]
            _replace(item["scoped_results"], pointer, _scoped_table(arrays[pointer], indices, pointer))
            if indices:
                expected.append({"source_pointer": pointer, "record_count": len(indices), "indices": indices})
        metric_indices = [j for j, row in enumerate(metrics) if row["seed_id"] in selected_seeds]
        item["scoped_results"]["metric_records"] = _scoped_table(metrics, metric_indices, "/metric_records")
        if isinstance(full_metrics, dict) and full_metrics.get("ancillary_columns"):
            item["scoped_results"]["metric_records"]["ancillary_columns"] = full_metrics["ancillary_columns"]
        item["review_scope"] = {
            "scope_id": scope_id, "kind": "seed_audit", "seed_ids": selected_seeds,
            "scope": "Audit every assigned detailed record for these seeds; use the complete aggregate analyses for population conclusions, never estimate cross-seed uncertainty from this subset",
            "required_arrays": expected, "all_audit_arrays": list(arrays),
            "supporting_outcome_indices": metric_indices,
        }
        scopes.append(item)
    return manifest, scopes


def validate_scope_review(review, scope):
    if review.get("scope_id") != scope["scope_id"]:
        raise ValueError("Scientific review omitted or changed its assigned scope_id")
    if scope["kind"] == "global":
        for check in review["checks"]:
            for pointer in check.get("evidence_pointers", []):
                if any(pointer == p or pointer.startswith(p + "/") for p in scope["withheld_arrays"]):
                    raise ValueError("Global review cited detailed records withheld for scoped audit")
        return
    required = {item["source_pointer"]: item for item in scope["required_arrays"]}
    supplied = review.get("reviewed_arrays")
    if not isinstance(supplied, list) or len(supplied) != len(required):
        raise ValueError("Scientific review omitted assigned audit array coverage")
    seen = set()
    for item in supplied:
        if not isinstance(item, dict):
            raise ValueError("Invalid reviewed audit array")
        pointer = item.get("source_pointer")
        if (pointer not in required or pointer in seen
                or type(item.get("record_count")) is not int
                or item["record_count"] != required[pointer]["record_count"]):
            raise ValueError("Scientific review changed assigned audit record counts")
        seen.add(pointer)
    addressed_arrays = set()
    allowed = {p: set() for p in scope["all_audit_arrays"]}
    allowed.update({p: set(item["indices"]) for p, item in required.items()})
    allowed["/metric_records"] = set(scope["supporting_outcome_indices"])
    for check in review["checks"]:
        for pointer in check.get("evidence_pointers", []):
            for array, indices in allowed.items():
                if pointer == array:
                    raise ValueError("Scoped audit must cite original assigned record indices")
                if pointer.startswith(array + "/"):
                    row = pointer[len(array) + 1:].split("/")[0]
                    if not row.isdigit() or int(row) not in indices:
                        raise ValueError("Scientific review cited a record outside its assigned scope")
                    if check.get("addressed") is True:
                        addressed_arrays.add(array)
    if not set(required) <= addressed_arrays:
        raise ValueError("Scoped audit lacks substantive evidence for an assigned array")


def reviewed_projection(projection, candidate, manifest, verdict):
    """Use references only after every scope approved this exact result artifact."""
    if (manifest.get("format") != "scientific-review-scopes-v1"
            or manifest.get("candidate_sha256") != projection["result_artifact"]["sha256"]
            or verdict.get("approved") is not True
            or verdict.get("candidate_artifact", {}).get("sha256") != manifest["candidate_sha256"]):
        raise ValueError("Scoped scientific review does not match the selected result")
    reviews = verdict.get("scope_reviews", [])
    if ([item.get("scope_id") for item in reviews] != manifest["required_scope_ids"]
            or any(item.get("approved") is not True for item in reviews)):
        raise ValueError("Scoped scientific review is incomplete")
    result = copy.deepcopy(projection)
    for item in manifest["arrays"]:
        rows = at_pointer(candidate, item["source_pointer"])
        if (len(rows) != item["record_count"]
                or hashlib.sha256(_encoded(rows).encode()).hexdigest() != item["records_sha256"]
                or sorted(i for a in item["assignments"] for i in a["indices"]) != list(range(len(rows)))):
            raise ValueError("Reviewed audit record coverage or contents changed")
        _replace(result, item["source_pointer"], {
            "scope": "Complete detailed audit retained in canonical results; all assigned records passed separate scientific reviews",
            "source": {"path": projection["result_artifact"]["packaged_path"], "pointer": item["source_pointer"]},
            "record_count": item["record_count"], "records_sha256": item["records_sha256"],
            "review_scope_ids": [a["scope_id"] for a in item["assignments"]],
        })
    result["scientific_audit_reviews"] = [{
        "scope_id": item["scope_id"], "reason": item["reason"], "checks": item["checks"],
    } for item in reviews]
    return result
