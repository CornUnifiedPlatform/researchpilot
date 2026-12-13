"""Pinned AutoResearchClaw stage execution and pure publication conversion."""

from researchpilot.integrations.autoresearchclaw.adapter import (
    AutoResearchClawAdapter,
    CoreStageError,
)


def convert_publication_block(text: str) -> str:
    from researchclaw.templates.converter import _convert_block

    return _convert_block(text)


def convert_publication_inline(text: str) -> str:
    from researchclaw.templates.converter import _convert_inline

    return _convert_inline(text)


__all__ = [
    "AutoResearchClawAdapter",
    "CoreStageError",
    "convert_publication_block",
    "convert_publication_inline",
]
