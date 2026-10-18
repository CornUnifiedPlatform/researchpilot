"""Record-preserving literature projections for bounded scientific model input."""

from __future__ import annotations

import json


def prompt_paper(paper: dict) -> dict:
    """Retain complete inspected text and identity, omit author-list amplification."""
    result = {
        key: paper[key]
        for key in (
            "id",
            "paper_id",
            "cite_key",
            "title",
            "year",
            "abstract",
            "full_text",
            "doi",
            "arxiv_id",
            "url",
            "venue",
            "source",
            "citation_count",
            "verification_status",
            "available_text_scope",
            "keep_reason",
            "relevance_score",
            "quality_score",
        )
        if key in paper
    }
    authors = paper.get("authors") or []
    if authors:
        first = authors[0]
        result["first_author"] = first.get("name", "") if isinstance(first, dict) else str(first)
        result["author_count"] = len(authors)
    return result


def prompt_batches(papers: list[dict], *, max_chars=48000, max_records=32) -> list[list[dict]]:
    """Pack whole projected records; never slice abstracts or silently omit papers."""
    batches: list[list[dict]] = []
    current: list[dict] = []
    size = 0
    for paper in papers:
        projected = prompt_paper(paper)
        record_size = len(json.dumps(projected, ensure_ascii=False))
        if current and (size + record_size > max_chars or len(current) >= max_records):
            batches.append(current)
            current = []
            size = 0
        current.append(projected)
        size += record_size
    if current:
        batches.append(current)
    return batches
