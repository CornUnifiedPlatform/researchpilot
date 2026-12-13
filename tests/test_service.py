from __future__ import annotations

import pytest

from researchpilot.config import Settings
from researchpilot.service import ResearchService, ServiceError


@pytest.fixture
def service(tmp_path):
    settings = Settings(
        project_root=tmp_path,
        data_dir=tmp_path / "data",
        api_key="configured-provider-credential",
    )
    return ResearchService(settings, engine=object())


def test_long_scientific_error_preserves_reason_and_redacts_credentials(service):
    reason = "Topic-experiment misalignment: the saved results need protocol review. "
    evidence = "The scientific design is aligned, but output metadata needs correction. " * 14
    action = "Check the result serialization against the recorded execution."
    message = (
        f"{reason}{evidence}"
        "api_key=sk-abcdefghijklmnopqrstuv; password=private-password; "
        f"provider={service.settings.api_key}; {action}"
    )
    assert 500 < len(message) < 4000

    error = service._safe_error(ServiceError("scientific_stage_failed", message, 500, True))

    assert error.code == "scientific_stage_failed"
    assert error.recoverable is True
    assert error.message.startswith(reason + evidence)
    assert error.message.endswith(action)
    assert "sk-abcdefghijklmnopqrstuv" not in error.message
    assert "private-password" not in error.message
    assert service.settings.api_key not in error.message
    assert error.message.count("[redacted]") == 3
    assert "message shortened" not in error.message


def test_very_long_error_keeps_cause_and_final_exception_after_redaction(service):
    reason = "Isolated execution failed: "
    final_exception = "TypeError: keys must be str, int, float, bool or None, not tuple"
    message = (
        f"{reason}password=private-password; "
        + "execution diagnostic; " * 500
        + f"provider={service.settings.api_key}; {final_exception}"
    )

    error = service._safe_error(RuntimeError(message))

    assert error.code == "research_failed"
    assert error.recoverable is True
    assert error.message.startswith(reason)
    assert error.message.endswith(final_exception)
    assert "message shortened" in error.message
    assert len(error.message) <= 4000
    assert "private-password" not in error.message
    assert service.settings.api_key not in error.message


@pytest.mark.parametrize(
    ("credential", "secret"),
    [
        ('"password": "private password value"', "private password value"),
        ("'api_key': 'private-api-credential'", "private-api-credential"),
        ("Authorization: Bearer private-access-token", "private-access-token"),
        ('password="private \\"quoted\\" value"', "quoted"),
    ],
)
def test_long_errors_redact_quoted_values_and_bearer_tokens(service, credential, secret):
    message = f"Scientific validation failed. {'Diagnostic context. ' * 50}{credential}; retry."

    error = service._safe_error(RuntimeError(message))

    assert error.message.startswith("Scientific validation failed.")
    assert error.message.endswith("; retry.")
    assert "[redacted]" in error.message
    assert secret not in error.message


@pytest.mark.parametrize(
    "failure",
    [RuntimeError(""), RuntimeError(" \n "), ServiceError("empty_failure", "  ", 500)],
)
def test_empty_errors_use_actionable_fallback(service, failure):
    error = service._safe_error(failure)

    assert error.message == (
        "The research workflow failed. Inspect the saved stage events and resume "
        "after correcting the issue."
    )
    assert error.code == getattr(failure, "code", "research_failed")


def test_short_typed_error_keeps_original_code_message_and_recoverability(service):
    error = service._safe_error(ServiceError("invalid_request", "Invalid stage identity.", 409))

    assert error.model_dump() == {
        "code": "invalid_request",
        "message": "Invalid stage identity.",
        "recoverable": False,
    }
