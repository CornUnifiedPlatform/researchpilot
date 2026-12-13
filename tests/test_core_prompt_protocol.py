"""Actual prompt rendering must preserve the study's approved replication protocol."""

import json

import pytest
import yaml
from researchclaw.prompts import PromptManager

STUDIES = [
    ([11, 17, 23, 31, 47], [f"noise_level_{i}" for i in range(9)]),
    ([101, 103, 107, 109, 113, 127, 131, 137, 139, 149], [f"ablation_{i}" for i in range(12)]),
]


def assert_approved_protocol(text, plan, seeds, conditions):
    assert plan in text
    assert all(str(seed) in text for seed in seeds)
    assert all(condition in text for condition in conditions)
    assert "Stage 9 experiment_design" in text
    assert "approval" in text and "manual mode" in text
    for conflicting in (
        "SEEDS = [0, 1, 2]",
        "exactly seeds = [0, 1, 2]",
        "MAXIMUM 8 total conditions",
        "TOTAL CONDITIONS LIMIT",
        "REDUCE num_seeds to 3",
        "SEED COUNT IS FIXED AT 3",
        "use EXACTLY 3 seeds",
        "consolidate ablations to 2-3",
        "reduce the grid to 25×25",
        "then reduce conditions",
        "run additional parameter sweeps if time remains",
    ):
        assert conflicting not in text


@pytest.mark.parametrize("seeds,conditions", STUDIES)
@pytest.mark.parametrize("domain", ["ml", "hep_ph", "biology_metabolic"])
def test_generated_code_prompt_preserves_actual_approved_study(domain, seeds, conditions):
    plan = yaml.safe_dump(
        {"approved_seed_ids": seeds, "approved_conditions": conditions, "approved_grid": [50, 50]}
    )
    manager = PromptManager(domain=domain)
    hint = manager.block("multi_seed_enforcement", metric_key="rmse")
    hint += manager.block("compute_budget", time_budget_sec=1200)
    rendered = manager.for_stage(
        "code_generation",
        topic="Approved CPU study",
        metric="rmse",
        exp_plan=plan,
        pkg_hint=hint,
        metric_direction_hint="minimize",
    )
    assert_approved_protocol(rendered.system + rendered.user, plan, seeds, conditions)
    if domain == "hep_ph":
        assert "Preserve every approved grid point and condition" in rendered.user
    elif domain == "ml":
        assert (
            "complete EVERY parameter-grid value and seed required by the approved plan"
            in rendered.user
        )
        assert "Only optional exploratory sweeps explicitly permitted by that plan" in rendered.user


@pytest.mark.parametrize("seeds,conditions", STUDIES)
def test_refinement_and_repair_prompts_cannot_shrink_study(seeds, conditions):
    plan = yaml.safe_dump({"approved_seed_ids": seeds, "approved_conditions": conditions})
    project = "SEEDS = " + json.dumps(seeds) + "\nCONDITIONS = " + json.dumps(conditions)
    manager = PromptManager()
    refined = manager.sub_prompt(
        "iterative_improve",
        metric_key="rmse",
        metric_direction="minimize",
        topic="Approved CPU study",
        exp_plan_anchor=plan,
        files_context=project,
        run_summaries="{}",
        condition_coverage_hint="",
    )
    assert_approved_protocol(refined.system + refined.user, plan, seeds, conditions)
    repaired = manager.sub_prompt(
        "iterative_repair",
        issue_text="Time budget exhausted",
        all_files_ctx=project,
    )
    assert project in repaired.user
    assert "Preserve all approved seed IDs/counts and conditions" in repaired.user
    assert "Stage 9 experiment_design" in repaired.user
    assert "user approval in manual mode" in repaired.user


def test_shared_seed_guidance_has_no_default_seed_or_budget_override():
    manager = PromptManager()
    for name in ("multi_seed_enforcement", "rl_step_guidance"):
        text = manager.block(name)
        assert "REDUCE num_seeds to 3" not in text
        assert "SEEDS = [0, 1, 2]" not in text
        assert "Stage 9 experiment_design" in text
