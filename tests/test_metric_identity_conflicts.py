"""Repeated labels must not silently replace a different scientific result."""

import pytest
from researchclaw.experiment.sandbox import InvalidMeasurement, parse_metrics
from researchclaw.prompts import PromptManager


@pytest.mark.parametrize(
    "lines",
    [
        "condition=OLS seed=0 rmse: 1\ncondition=OLS seed=0 rmse: 2",
        "condition=OLS seed=0 accuracy: 1/2\ncondition=OLS seed=0 accuracy: 1/4",
        "condition=OLS seed=0 rmse: 1 mae: 2\ncondition=OLS seed=0 rmse: 3 mae: 2",
        "SUMMARY condition=OLS metric=rmse mean=1 std=0\n"
        "SUMMARY condition=OLS metric=rmse mean=2 std=0",
        "rmse: 1\nrmse: 2",
    ],
)
def test_conflicting_duplicate_measurement_requires_factor_identity(lines):
    with pytest.raises(InvalidMeasurement, match="Conflicting repeated measurement"):
        parse_metrics(lines)


def test_repeated_same_value_and_different_factors_remain_valid():
    assert parse_metrics(
        "condition=OLS regime=clean seed=0 rmse: 1\n"
        "condition=OLS regime=clean seed=0 rmse: 1\n"
        "condition=OLS regime=contaminated seed=0 rmse: 2"
    ) == {"OLS/regime=clean/seed=0/rmse": 1, "OLS/regime=contaminated/seed=0/rmse": 2}


def test_iterative_repair_requests_the_filename_contract_accepted_by_parser():
    prompt = PromptManager().sub_prompt(
        "iterative_repair", issue_text="Bad record", all_files_ctx="main.py: ..."
    )
    assert "```filename:main.py" in prompt.user
    assert "return corrected Python code only" not in prompt.user
    assert "unique exact source substring" in prompt.user


def test_trailing_stratum_identity_keeps_distinct_executed_results():
    measured = parse_metrics(
        'condition=OLS seed=0 primary_metric: 1.1 stratum={"noise":"Gaussian","rate":0}\n'
        'condition=OLS seed=0 primary_metric: 1.2 stratum={"noise":"StudentT3","rate":0}\n'
    )
    assert len(measured) == 2
    assert sorted(measured.values()) == [1.1, 1.2]
    assert all('stratum=' in key for key in measured)


def test_display_warnings_equal_results_and_large_loss_do_not_trigger_code_repair():
    from types import SimpleNamespace

    from researchclaw.pipeline._helpers import _detect_runtime_issues

    result = SimpleNamespace(
        metrics={"loss": 120},
        stdout="condition=a rmse: 1\ncondition=b rmse: 1\ncondition=c rmse: 1\n",
        stderr="UserWarning: Install `pyyaml` for better output\n",
    )
    assert _detect_runtime_issues(result) == ""
    result.stderr = "RuntimeWarning: invalid value encountered in divide"
    assert "invalid value" in _detect_runtime_issues(result)
