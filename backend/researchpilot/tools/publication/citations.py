"""One stable citation registry for manuscript, bibliography and PDF."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .contracts import PublicationError, object_digest


def _identity(value: str) -> str:
    value = value.strip().removeprefix("@").lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        value = value.removeprefix(prefix)
    return value


def parse_bibtex(text: str) -> dict[str, dict[str, str]]:
    """Parse balanced, braced/quoted BibTeX fields, including nested title/math braces.

    Macro/string expansion is intentionally unsupported: provenance must contain concrete metadata.
    """
    entries: dict[str, dict[str, str]] = {}
    pos = 0
    while match := re.search(r"@([A-Za-z]+)\s*\{\s*([^,{}\s]+)\s*,", text[pos:]):
        kind, key = match.groups()
        start = pos + match.end()
        cursor, depth, quoted, escaped = start, 1, False, False
        while cursor < len(text) and depth:
            char = text[cursor]
            if not escaped:
                if char == '"' and depth == 1:
                    quoted = not quoted
                if not quoted:
                    depth += (char == "{") - (char == "}")
            escaped = char == "\\" and not escaped
            cursor += 1
        if depth:
            raise PublicationError("invalid_bibliography", f"Unclosed BibTeX entry: {key}")
        if key in entries:
            raise PublicationError("duplicate_bibliography_key", f"Duplicate BibTeX key: {key}")
        body = text[start : cursor - 1]
        fields: dict[str, str] = {"type": kind.lower()}
        offset = 0
        while item := re.search(r"([A-Za-z_]+)\s*=\s*", body[offset:]):
            name = item.group(1).lower()
            offset += item.end()
            if offset >= len(body):
                break
            opener = body[offset]
            if opener in '{"':
                closing = "}" if opener == "{" else '"'
                offset += 1
                begin, nesting = offset, 1
                while offset < len(body):
                    char = body[offset]
                    if offset == 0 or body[offset - 1] != "\\":
                        if opener == "{" and char == "{":
                            nesting += 1
                        elif char == closing:
                            nesting -= 1
                            if not nesting:
                                break
                    offset += 1
                if nesting:
                    raise PublicationError("invalid_bibliography", f"Unclosed field {key}:{name}")
                value = body[begin:offset]
                offset += 1
            else:
                end = body.find(",", offset)
                end = len(body) if end < 0 else end
                value, offset = body[offset:end].strip(), end
                if not re.fullmatch(r"\d+", value):
                    raise PublicationError("invalid_bibliography", f"Unexpanded field {key}:{name}")
            fields[name] = value
        entries[key] = fields
        pos = cursor
    if not entries:
        raise PublicationError(
            "missing_bibliography", "No concrete bibliography entries were supplied."
        )
    return entries


@dataclass
class CitationRegistry:
    records: list[dict]
    bibliography: str
    entries: dict[str, dict] = field(init=False, default_factory=dict)
    aliases: dict[str, str] = field(init=False, default_factory=dict)
    cited: list[str] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        bib = parse_bibtex(self.bibliography)
        identities: dict[str, str] = {}
        for record in self.records:
            candidate_aliases = {
                str(record.get(key) or "")
                for key in ("id", "source_id", "cite_key", "bibtex_key", "key", "doi", "url")
            }
            candidate_aliases.update(str(x) for x in record.get("aliases", []))
            candidate_aliases.discard("")
            match_keys = [key for key in bib if key in candidate_aliases]
            doi = _identity(str(record.get("doi") or ""))
            if not match_keys and doi:
                match_keys = [
                    key for key, val in bib.items() if _identity(val.get("doi", "")) == doi
                ]
            if not match_keys:
                # An uncited source may legitimately have no bibliography export.
                continue
            identity = doi or _identity(str(record.get("id") or match_keys[0]))
            key = identities.setdefault(identity, "rp" + object_digest(identity)[:16])
            if key not in self.entries:
                self.entries[key] = {**bib[match_keys[0]], **record, "key": key}
            for alias in candidate_aliases | set(match_keys) | {key}:
                alias = _identity(alias)
                if alias in self.aliases and self.aliases[alias] != key:
                    raise PublicationError(
                        "ambiguous_citation", f"Ambiguous citation alias: {alias}"
                    )
                self.aliases[alias] = key

    def resolve(self, alias: str) -> str:
        key = self.aliases.get(_identity(alias))
        if key is None:
            raise PublicationError(
                "unknown_citation", f"Unresolved citation: {alias}", "knowledge_extract"
            )
        source = self.entries[key]
        if source.get("verification_status") not in {
            "verified",
            "resolved",
            "metadata_verified",
            "full_text_verified",
            "doi_verified",
        }:
            raise PublicationError(
                "unverified_citation",
                f"Bibliographic identity is unverified: {alias}",
                "literature_collect",
            )
        if source.get("available_text_scope") not in {"abstract", "full_text", "fulltext"}:
            raise PublicationError(
                "uninspected_citation",
                f"No abstract or full text was inspected for {alias}.",
                "knowledge_extract",
            )
        if key not in self.cited:
            self.cited.append(key)
        return key

    def normalize(self, text: str) -> str:
        """Normalize explicit Pandoc/LaTeX/key citations without guessing author-year matches."""
        if re.search(r"NOT_IN_BIB|\[\?[^\]]*\]", text):
            raise PublicationError(
                "unknown_citation", "Unresolved source markers remain.", "knowledge_extract"
            )

        def pandoc(match: re.Match) -> str:
            keys = [self.resolve(x.strip().removeprefix("@")) for x in match[1].split(";")]
            return "\\cite{" + ",".join(dict.fromkeys(keys)) + "}"

        text = re.sub(r"\[(@[^\[\]]+)\]", pandoc, text)

        def latex(match: re.Match) -> str:
            keys = [self.resolve(x.strip()) for x in match[2].split(",")]
            return "\\cite{" + ",".join(dict.fromkeys(keys)) + "}"

        text = re.sub(r"\\(cite|citep|citet)\{([^{}]+)\}", latex, text)
        # Upstream writes [smith2020title] as well as explicit LaTeX citations.
        pattern = r"\[([A-Za-z][\w:-]*\d{4}[\w:-]*(?:\s*,\s*[A-Za-z][\w:-]*)*)\]"
        text = re.sub(pattern, lambda m: latex(_CiteMatch(m[1])), text)
        return text

    def export_bibtex(self) -> str:
        rows = []
        for key in self.cited:
            source = self.entries[key]
            fields = []
            for name in (
                "title",
                "author",
                "year",
                "journal",
                "booktitle",
                "volume",
                "pages",
                "doi",
                "url",
            ):
                value = source.get(name)
                if name == "author" and not value:
                    value = " and ".join(source.get("authors", []))
                if value:
                    fields.append(f"  {name} = {{{value}}}")
            rows.append(
                "@"
                + str(source.get("type", "article"))
                + "{"
                + key
                + ",\n"
                + ",\n".join(fields)
                + "\n}"
            )
        return "\n\n".join(rows) + "\n"


class _CiteMatch:
    def __init__(self, keys: str):
        self.keys = keys

    def __getitem__(self, index: int) -> str:
        return "cite" if index == 1 else self.keys
