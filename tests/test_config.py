from researchpilot.config import Settings


def test_model_defaults_and_environment_override(tmp_path, monkeypatch):
    monkeypatch.delenv("RESEARCHPILOT_MODEL", raising=False)
    monkeypatch.delenv("RESEARCHPILOT_REASONING_EFFORT", raising=False)
    settings = Settings.load(tmp_path)
    assert settings.preferred_model == "gpt-5.6-terra"
    assert settings.reasoning_effort == "xhigh"
    assert settings.fallback_models == ()

    (tmp_path / ".env").write_text("RESEARCHPILOT_REASONING_EFFORT=medium\n")
    assert Settings.load(tmp_path).reasoning_effort == "medium"
    monkeypatch.setenv("RESEARCHPILOT_REASONING_EFFORT", "high")
    monkeypatch.setenv("RESEARCHPILOT_MODEL", "operator-model")
    overridden = Settings.load(tmp_path)
    assert overridden.reasoning_effort == "high"
    assert overridden.preferred_model == "operator-model"
