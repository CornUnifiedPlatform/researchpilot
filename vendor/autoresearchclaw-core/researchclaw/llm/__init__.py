"""All upstream model factories resolve to parent-owned role execution."""

from researchclaw.llm.client import LLMClient


def create_llm_client(config):
    return LLMClient.from_rc_config(config)


def build_reviewer_llm(config, *args, **kwargs):
    return LLMClient.reviewer_from_rc_config(config)


def build_panel_llms(config, *args, **kwargs):
    if not config.llm.debate_enabled:
        return []
    return [LLMClient.from_rc_config(config), LLMClient.reviewer_from_rc_config(config)]
