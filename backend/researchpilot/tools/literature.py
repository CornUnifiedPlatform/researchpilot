"""Search and normalize public scholarly metadata without inventing sources."""

from __future__ import annotations

import asyncio
import html
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

import httpx

OPENALEX_URL = "https://api.openalex.org/works"
CROSSREF_URL = "https://api.crossref.org/works"
_USER_AGENT = "ResearchPilot/0.1 (public scholarly metadata search)"


class LiteratureSearchUnavailable(RuntimeError):
    """Raised when every configured public metadata service is unavailable."""


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(value: str | None) -> str | None:
    if not value:
        return None
    parser = _TextExtractor()
    parser.feed(value)
    text = " ".join(" ".join(parser.parts).split())
    return html.unescape(text) or None


def _openalex_abstract(index: Any) -> str | None:
    if not isinstance(index, dict):
        return None
    words: list[tuple[int, str]] = []
    for token, positions in index.items():
        if isinstance(positions, list):
            words.extend(
                (position, str(token)) for position in positions if isinstance(position, int)
            )
    if not words:
        return None
    words.sort(key=lambda item: item[0])
    return " ".join(token for _, token in words)


def _year_from_crossref(item: dict[str, Any]) -> int | None:
    for key in ("published-print", "published-online", "published", "issued"):
        date = item.get(key, {}).get("date-parts") if isinstance(item.get(key), dict) else None
        if date and date[0] and isinstance(date[0][0], int):
            return date[0][0]
    return None


def _crossref_record(item: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    doi = str(item.get("DOI") or "").strip().lower() or None
    title_values = item.get("title")
    title = str(title_values[0]).strip() if isinstance(title_values, list) and title_values else ""
    if not title or not doi:
        return None
    authors = []
    for author in item.get("author", []):
        if not isinstance(author, dict):
            continue
        name = " ".join(part for part in (author.get("given"), author.get("family")) if part)
        if name:
            authors.append(name)
    abstract = _plain_text(item.get("abstract"))
    return {
        "id": f"doi:{doi}",
        "title": title,
        "authors": authors,
        "year": _year_from_crossref(item),
        "doi": doi,
        "url": str(item.get("URL") or f"https://doi.org/{doi}"),
        "abstract": abstract,
        "verification_status": "metadata_verified",
        "available_text_scope": "abstract" if abstract else "metadata",
        "evidence_level": "abstract" if abstract else "metadata",
        "provider": "crossref",
        "provider_ids": {"doi": doi},
        "retrieved_at": retrieved_at,
    }


def _openalex_record(item: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    title = str(item.get("title") or "").strip()
    openalex_url = str(item.get("id") or "")
    openalex_id = openalex_url.rstrip("/").split("/")[-1]
    if not title or not openalex_id.startswith("W"):
        return None
    doi_url = str(item.get("doi") or "").strip()
    doi = re.sub(r"^https?://doi\.org/", "", doi_url, flags=re.IGNORECASE).lower() or None
    authors = []
    for authorship in item.get("authorships", []):
        author = authorship.get("author", {}) if isinstance(authorship, dict) else {}
        name = author.get("display_name") if isinstance(author, dict) else None
        if name:
            authors.append(str(name))
    abstract = _openalex_abstract(item.get("abstract_inverted_index"))
    provider_ids = {"openalex": openalex_id}
    if doi:
        provider_ids["doi"] = doi
    primary = item.get("primary_location")
    landing_url = primary.get("landing_page_url") if isinstance(primary, dict) else None
    return {
        "id": f"doi:{doi}" if doi else f"openalex:{openalex_id}",
        "title": title,
        "authors": authors,
        "year": item.get("publication_year")
        if isinstance(item.get("publication_year"), int)
        else None,
        "doi": doi,
        "url": str(landing_url or (f"https://doi.org/{doi}" if doi else openalex_url)),
        "abstract": abstract,
        "verification_status": "metadata_verified",
        "available_text_scope": "abstract" if abstract else "metadata",
        "evidence_level": "abstract" if abstract else "metadata",
        "provider": "openalex",
        "provider_ids": provider_ids,
        "retrieved_at": retrieved_at,
    }


async def _fetch_openalex(
    client: httpx.AsyncClient, query: str, limit: int, retrieved_at: str
) -> list[dict[str, Any]]:
    response = await client.get(OPENALEX_URL, params={"search": query, "per-page": limit})
    response.raise_for_status()
    payload = response.json()
    records = payload.get("results", []) if isinstance(payload, dict) else []
    return [
        record
        for item in records
        if isinstance(item, dict)
        if (record := _openalex_record(item, retrieved_at))
    ]


async def _fetch_crossref(
    client: httpx.AsyncClient, query: str, limit: int, retrieved_at: str
) -> list[dict[str, Any]]:
    response = await client.get(CROSSREF_URL, params={"query.bibliographic": query, "rows": limit})
    response.raise_for_status()
    payload = response.json()
    message = payload.get("message", {}) if isinstance(payload, dict) else {}
    items = message.get("items", []) if isinstance(message, dict) else []
    return [
        record
        for item in items
        if isinstance(item, dict)
        if (record := _crossref_record(item, retrieved_at))
    ]


def _dedup_key(source: dict[str, Any]) -> str:
    if source.get("doi"):
        return f"doi:{str(source['doi']).lower()}"
    title = re.sub(r"[^a-z0-9]+", " ", str(source.get("title", "")).lower()).strip()
    year = source.get("year") or ""
    return f"title:{title}:{year}"


def _merge_records(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for source in records:
        key = _dedup_key(source)
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(source)
            order.append(key)
            continue
        existing["provider"] = "+".join(
            sorted(
                set(str(existing["provider"]).split("+")) | set(str(source["provider"]).split("+"))
            )
        )
        existing["provider_ids"] = {
            **source.get("provider_ids", {}),
            **existing.get("provider_ids", {}),
        }
        for field in ("abstract",):
            if not existing.get(field) and source.get(field):
                existing[field] = source[field]
        if not existing.get("authors") and source.get("authors"):
            existing["authors"] = source["authors"]
        if not existing.get("year") and source.get("year"):
            existing["year"] = source["year"]
        if not existing.get("doi") and source.get("doi"):
            existing["doi"] = source["doi"]
            existing["id"] = f"doi:{source['doi']}"
            existing["url"] = source["url"]
        existing["available_text_scope"] = "abstract" if existing.get("abstract") else "metadata"
        existing["evidence_level"] = existing["available_text_scope"]
    return [merged[key] for key in order[:limit]]


async def search_literature(query: str, limit: int = 6) -> list[dict[str, Any]]:
    """Search OpenAlex and Crossref, returning deduplicated verified metadata.

    ``abstract`` is evidence that text was available, not proof that a paper
    supports any particular scientific claim.
    """
    query = query.strip()
    if not query or len(query) > 512:
        raise ValueError("query must contain 1 to 512 characters")
    if not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20")

    retrieved_at = datetime.now(UTC).isoformat()
    timeout = httpx.Timeout(12.0, connect=5.0)
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=True, headers={"User-Agent": _USER_AGENT}
    ) as client:
        outcomes = await asyncio.gather(
            _fetch_openalex(client, query, limit, retrieved_at),
            _fetch_crossref(client, query, limit, retrieved_at),
            return_exceptions=True,
        )

    failures = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
    if len(failures) == len(outcomes):
        reasons = ", ".join(type(error).__name__ for error in failures)
        raise LiteratureSearchUnavailable(f"Public scholarly search is unavailable ({reasons}).")
    records = [record for outcome in outcomes if isinstance(outcome, list) for record in outcome]
    return _merge_records(records, limit)
