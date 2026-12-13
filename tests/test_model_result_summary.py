"""Model summaries preserve statistical conclusions without repeating raw records."""

import copy

from researchclaw.experiment.evidence import expand_projection, project_model_results


def test_model_summary_retains_all_replicates_separate_conditions_and_negative_results():
    payload = {
        "metric_records": [
            {"method": method, "geometry": geometry, "seed_id": seed,
             "rmse": seed + offset, "nullable": None}
            for method, geometry, offset in [("OLS", "A", 0), ("OLS", "B", 100),
                                              ("Huber", "A", 1000)]
            for seed in range(30)
        ],
        "analyses": {
            "h2": {"hypothesis_label": "failure", "lower": -1, "upper": 2},
            "h3": {"hypothesis_label": "inconclusive", "mean": 0.725,
                   "lower": 0.675, "upper": 0.775, "n": 30},
            "audit": [{"seed_id": seed, "details": "full audit"} for seed in range(30)],
            "unresolved": [{"seed_id": 7, "status": "unresolved"}],
        },
    }
    original = copy.deepcopy(payload)
    artifact = {"packaged_path": "data/results.json", "sha256": "original-sha"}
    summary = expand_projection(project_model_results(payload, artifact))
    assert payload == original
    outcomes = summary["metric_records"]
    assert outcomes["record_count"] == 90
    groups = {(g["method"], g["geometry"]): g for g in outcomes["groups"]}
    assert len(groups) == 3
    for identity, offset in [(('OLS', 'A'), 0), (('OLS', 'B'), 100), (('Huber', 'A'), 1000)]:
        group = groups[identity]
        assert group["seed_count"] == group["record_count"] == 30
        assert group["metrics"]["rmse"] == {
            "count": 30, "null_count": 0, "missing_count": 0,
            "mean": 14.5 + offset, "min": offset, "max": 29 + offset,
        }
        assert group["metrics"]["nullable"]["null_count"] == 30
        assert group["metrics"]["nullable"]["mean"] is None
    for name in ('h2', 'h3', 'unresolved'):
        assert summary["analyses"][name] == original["analyses"][name]
    reference = summary["analyses"]["audit"]
    assert reference["record_count"] == 30
    assert reference["sha256"] == 'original-sha'
    assert reference["source"] == {"path": "data/results.json", "pointer": "/analyses/audit"}
    assert "not embedded" in reference["scope"]


def test_existing_statistics_are_not_recalculated_or_duplicated():
    payload = {
        "metric_records": [{"method": "OLS", "seed": i, "rmse": i} for i in range(30)],
        "analyses": {"metric_summaries": [{"method": "OLS", "metric": "rmse",
                                          "mean": 14.5, "lower": 10, "upper": 20, "n": 30}]},
    }
    result = expand_projection(project_model_results(
        payload, {"packaged_path": "data/results.json", "sha256": "original"}
    ))
    assert result["analyses"] == payload["analyses"]
    group = result["metric_records"]["groups"][0]
    assert group["record_count"] == group["seed_count"] == 30
    assert "metrics" not in group
    assert result["metric_records"]["aggregate_analysis_source"]["pointer"] == (
        "/analyses/metric_summaries"
    )
