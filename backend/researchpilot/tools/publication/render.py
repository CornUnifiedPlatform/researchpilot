"""Trusted bilingual article template around the pinned scholarly block converter.

The upstream converter preserves mathematics/lists/inline formatting. Its whole-document
sanitizer is deliberately not used: that sanitizer deletes unknown citations and guesses
orphan figure references, which would hide a scientific error.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .citations import CitationRegistry
from .contracts import PublicationError

TEMPLATE_VERSION = "researchpilot-article-2"
_COMMANDS = set(
    """
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu
xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta
Lambda Xi Pi Sigma Upsilon Phi Psi Omega frac dfrac tfrac sqrt sum prod int iint iiint oint
lim limsup liminf min max inf sup arg log ln exp sin cos tan arcsin arccos arctan sinh cosh
tanh det dim gcd Pr mod bmod pmod operatorname text textrm textbf textit texttt emph mathrm
mathbf mathit mathsf mathtt mathcal mathbb mathscr boldsymbol bm hat widehat tilde widetilde
bar overline underline vec dot ddot overbrace underbrace left right middle big Big bigg Bigg
bigl bigr Bigl Bigr biggl biggr Biggl Biggr le leq ge geq ne neq approx sim simeq equiv
propto cong ll gg subset supset subseteq supseteq in notin ni cup cap bigcup bigcap setminus
emptyset varnothing forall exists nexists neg land lor wedge vee implies iff to mapsto
rightarrow leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow uparrow downarrow
times cdot circ ast star pm mp div otimes oplus perp parallel mid partial nabla infty ell hbar
Re Im degree angle triangle top bot langle rangle lvert rvert lVert rVert vert Vert
lfloor rfloor lceil rceil
ldots cdots vdots ddots dots quad qquad space thinspace substack underset overset stackrel
underbracket overbracket phantom vphantom hphantom smash limits nolimits displaystyle
textstyle scriptstyle scriptscriptstyle cases begin end label ref eqref cite citep citet
nonumber notag tag hline cline multicolumn multirow topRule toprule midrule bottomrule
centering caption small footnotesize scriptsize normalsize textwidth linewidth columnwidth
resizebox textasciitilde textasciicirc textbackslash url href percent
""".split()
)
_ENVIRONMENTS = {
    "equation",
    "equation*",
    "align",
    "align*",
    "aligned",
    "gather",
    "gather*",
    "gathered",
    "multline",
    "multline*",
    "split",
    "cases",
    "matrix",
    "pmatrix",
    "bmatrix",
    "Bmatrix",
    "vmatrix",
    "Vmatrix",
    "array",
    "algorithm",
    "table",
    "table*",
    "tabular",
}


def _safe_link_target(target: str) -> bool:
    target = unquote(target)
    if re.search(r"[{}\\\x00-\x20]", target):
        return False
    parsed = urlsplit(target)
    if parsed.scheme in {"http", "https", "mailto"}:
        return True
    if parsed.scheme or parsed.netloc or parsed.query:
        return False
    parts = parsed.path.split("/")
    return (
        len(parts) > 1
        and parts[0] in {"data", "code", "artifacts", "figures", "paper-source"}
        and all(part not in {"", ".", ".."} for part in parts)
    )


def _without_code_fences(text: str) -> str:
    """Keep source listings literal, including backticks inside Python strings."""
    prose = []
    fence = ""
    for line in text.splitlines(keepends=True):
        if not fence:
            match = re.match(r"^\s*(`{3,}|~{3,})", line)
            if match:
                fence = match[1]
                prose.append("\n")
            else:
                prose.append(line)
        elif re.fullmatch(r"\s*" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line):
            fence = ""
        elif re.search(r"\\end\s*\{\s*(?:Verbatim|verbatim)\s*\}", line):
            raise PublicationError(
                "unsafe_manuscript", "Code cannot close its literal environment."
            )
    if fence:
        raise PublicationError("malformed_code", "The manuscript has an unclosed code fence.")
    return "".join(prose)


def safe_markup(text: str) -> None:
    """Fail closed before any model TeX reaches the trusted compiler template."""
    if "^^" in text or "\x00" in text:
        raise PublicationError("unsafe_manuscript", "TeX character escapes are not supported.")
    text = _without_code_fences(text)
    for command in re.findall(r"\\([A-Za-z]+)", text):
        if command not in _COMMANDS:
            raise PublicationError("unsafe_manuscript", f"Unsupported TeX command: \\{command}")
    for env in re.findall(r"\\(?:begin|end)\{([^}]+)\}", text):
        if env not in _ENVIRONMENTS:
            raise PublicationError("unsafe_manuscript", f"Unsupported TeX environment: {env}")
    for url in re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", text):
        if not _safe_link_target(url):
            raise PublicationError("unsafe_manuscript", f"Unsupported link target: {url}")
    for target in re.findall(r"\\(?:href|url)\{([^}]+)\}", text):
        if not _safe_link_target(target):
            raise PublicationError("unsafe_manuscript", "Unsafe raw TeX link.")


def _convert(text: str, *, inline: bool = False) -> str:
    # Public adapter exports isolate the pinned upstream's private function names.
    from researchpilot.integrations.autoresearchclaw import (
        convert_publication_block,
        convert_publication_inline,
    )

    converted = convert_publication_inline(text) if inline else convert_publication_block(text)
    # Fragment markers are TeX parameters inside tabularx's saved body.
    converted = re.sub(
        r"\\href\{([^{}]+)\}",
        lambda m: r"\href{" + re.sub(r"(?<!\\)([#%])", r"\\\1", m[1]) + "}",
        converted,
    )

    def wrap_code(match: re.Match) -> str:
        value = re.sub(r"([A-Za-z0-9]{8})(?=[A-Za-z0-9])", r"\1\\allowbreak{}", match[1])
        value = value.replace(r"\_", r"\_\allowbreak{}")
        value = re.sub(r"([/.-])", r"\1\\allowbreak{}", value)
        return r"\texttt{" + value + "}"

    converted = re.sub(r"\\texttt\{([^{}]*)\}", wrap_code, converted)
    return converted.replace(
        r"\begin{verbatim}", r"\begin{Verbatim}[breaklines=true,breakanywhere=true,fontsize=\small]"
    ).replace(r"\end{verbatim}", r"\end{Verbatim}")


def _heading_name(name: str) -> str:
    name = re.sub(r"\s+#+$", "", name).strip()
    for marker in ("**", "__", "*", "_"):
        if name.startswith(marker) and name.endswith(marker):
            name = name[len(marker) : -len(marker)].strip()
    return name


def _title(lines: list[str]) -> tuple[str, set[int]]:
    """Read the upstream Title section or an explicit document-title heading."""
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    heading = re.match(r"^(#{1,2})\s+(.+)$", lines[first]) if first is not None else None
    if heading:
        name = _heading_name(heading[2])
        if name.casefold() in {"title", "标题"}:
            consumed = {first}
            parts = []
            for i in range(first + 1, len(lines)):
                line = lines[i].strip()
                if re.match(r"^#{1,6}\s|^(`{3,}|~{3,})", line) or (parts and not line):
                    break
                consumed.add(i)
                if line:
                    parts.append(line)
            if parts:
                return _heading_name(" ".join(parts)), consumed
        elif len(heading[1]) == 1 and name.casefold() not in {
            "abstract",
            "摘要",
            "introduction",
            "引言",
            "references",
            "参考文献",
        }:
            return name, {first}
    raise PublicationError(
        "missing_title", "Use a document title heading or a Title section with the actual title."
    )


def _table_cells(row: str) -> list[str]:
    """Split only Markdown delimiters, preserving math and code containing pipes."""
    line = row.strip().removeprefix("|")
    cells: list[str] = []
    cell: list[str] = []
    math_end = ""
    code_end = ""
    i = 0
    while i < len(line):
        if code_end:
            if line.startswith(code_end, i):
                cell.append(code_end)
                i += len(code_end)
                code_end = ""
            else:
                cell.append(line[i])
                i += 1
            continue
        if math_end and line.startswith(math_end, i):
            cell.append(math_end)
            i += len(math_end)
            math_end = ""
            continue
        if not math_end and line[i] == "`":
            match = re.match(r"`+", line[i:])
            code_end = match[0]
            cell.append(code_end)
            i += len(code_end)
            continue
        if not math_end and line[i] == "$":
            math_end = "$$" if line.startswith("$$", i) else "$"
            cell.append(math_end)
            i += len(math_end)
            continue
        if not math_end and line[i : i + 2] in {r"\(", r"\["}:
            math_end = r"\)" if line[i + 1] == "(" else r"\]"
            cell.append(line[i : i + 2])
            i += 2
            continue
        if line[i] == "\\" and i + 1 < len(line):
            pair = line[i : i + 2]
            cell.append("|" if pair == r"\|" and not math_end else pair)
            i += 2
            continue
        if line[i] == "|" and not math_end:
            cells.append("".join(cell).strip())
            cell.clear()
        else:
            cell.append(line[i])
        i += 1
    if math_end or code_end:
        raise PublicationError("malformed_table", "A table cell has unclosed math or code.")
    if cell or not line.endswith("|"):
        cells.append("".join(cell).strip())
    return cells


def _table_tex(
    cells: list[list[str]], caption: str, number: int, *, long: bool, display_number: str = ""
) -> str:
    """Render parsed cells without passing them through another pipe splitter."""
    ncols = len(cells[0])
    header = " & ".join(_convert(cell, inline=True) for cell in cells[0]) + r" \\"
    rows = [" & ".join(_convert(cell, inline=True) for cell in row) + r" \\" for row in cells[2:]]
    label = f"\\label{{tab:{number}}}"
    if display_number and display_number != str(number):
        label += f"\\label{{tab:{display_number}}}"
    caption_tex = "\\caption{" + _convert(caption, inline=True) + "}" + label
    lines = [f"\\setcounter{{table}}{{{number - 1}}}"]
    if long:
        column = r">{\raggedright\arraybackslash}p{" + f"{0.85 / ncols:.3f}" + r"\linewidth}"
        lines.extend(
            [
                r"\begingroup\setlength{\tabcolsep}{3pt}",
                r"\begin{longtable}{" + column * ncols + "}",
                caption_tex + r"\\",
                r"\toprule",
                header,
                r"\midrule\endfirsthead",
                r"\toprule",
                header,
                r"\midrule\endhead",
                r"\bottomrule\endfoot",
                *rows,
                r"\end{longtable}\endgroup",
            ]
        )
    else:
        alignments = []
        for cell in cells[1]:
            align = (
                "centering"
                if cell.startswith(":") and cell.endswith(":")
                else ("raggedleft" if cell.endswith(":") else "raggedright")
            )
            alignments.append(f">{{\\{align}\\arraybackslash}}X")
        lines.extend(
            [
                r"\begin{table}[htbp]\centering",
                caption_tex,
                r"\small" if ncols >= 6 else r"\normalsize",
                r"\begin{tabularx}{\linewidth}{" + "".join(alignments) + "}",
                r"\toprule",
                header,
                r"\midrule",
                *rows,
                r"\bottomrule",
                r"\end{tabularx}\end{table}",
            ]
        )
    prefix = [r"\begingroup"]
    if ncols >= 6:
        prefix.append(r"\small\setlength{\tabcolsep}{3pt}")
    if display_number:
        prefix.append(r"\renewcommand{\thetable}{" + display_number + "}")
    lines = [*prefix, *lines, r"\endgroup"]
    return "\n".join(lines)


def prose_counts(markdown: str) -> dict:
    text = re.split(
        r"^#{1,6}\s+(?:references|bibliography|appendix|supplement|参考文献|附录|补充)",
        _without_code_fences(markdown),
        maxsplit=1,
        flags=re.I | re.M,
    )[0]
    text = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]", "", text, flags=re.S)
    text = re.sub(r"\\begin\{(table\*?|tabular|longtable)\}.*?\\end\{\1\}", "", text, flags=re.S)
    text = re.sub(r"^\s*(?:\||#|!\[).*$", "", text, flags=re.M)
    text = re.sub(r"\\(?:cite\w*|ref|eqref)\{[^}]+\}|\[@[^\]]+\]", "", text)
    return {
        "body_words": len(re.findall(r"\b[A-Za-z]+(?:[-'][A-Za-z]+)*\b", text)),
        "body_characters": len(re.findall(r"[\u3400-\u9fff]", text)),
        "counting_method": "main prose excluding headings/tables/code/display math/appendices",
    }


def prose_anchors(markdown: str) -> list[str]:
    """Short text anchors from every ordinary prose line, independent of pagination.

    TeX math/commands and references are excluded. Comparing these anchors with parsed
    PDF text catches a stale but otherwise parseable PDF with the same title.
    """
    text = re.split(
        r"^#{1,6}\s+(?:references|bibliography|参考文献)", _without_code_fences(markdown),
        maxsplit=1, flags=re.I | re.M
    )[0]
    # Remove headings, Markdown table rows, and image lines BEFORE splitting inline math
    # into newlines so table cells containing \(\pm\) or $...$ are never treated as prose.
    text = re.sub(r"^\s*(?:#|\||!\[).*$", "", text, flags=re.M)
    text = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]", "\n", text, flags=re.S)
    text = re.sub(r"\\begin\{(\w+\*?)\}.*?\\end\{\1\}", "\n", text, flags=re.S)
    text = re.sub(r"\\(?:cite\w*|ref|eqref)\{[^}]+\}|\[@[^\]]+\]", "\n", text)
    text = re.sub(r"\$[^$\n]+\$|\\\([^\n]*?\\\)", "\n", text)
    text = re.sub(r"(?<!!)\[([^\]]+)\]\([^)]+\)", r"\1", text)
    anchors = []
    for line in text.splitlines():
        if line.lstrip().startswith(("#", "|", "![")) or "\\" in line:
            continue
        value = "".join(c.lower() for c in unicodedata.normalize("NFKC", line) if c.isalnum())
        # Twenty CJK characters form a substantial phrase; latin anchors use forty.
        threshold = 20 if re.search(r"[\u3400-\u9fff]", value) else 40
        if len(value) >= threshold:
            anchors.append(value[:100])
    return list(dict.fromkeys(anchors))


def render_paper(
    markdown: str, registry: CitationRegistry, figures: list[dict], language: str, output_dir: Path
) -> dict:
    safe_markup(markdown)
    listings = {}

    def protect_listing(match: re.Match) -> str:
        token = f"\x00LISTING{len(listings)}\x00"
        listings[token] = match[0]
        return token

    markdown = re.sub(
        r"(?ms)^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^[ \t]*(?P=fence)[ \t]*$",
        protect_listing, markdown,
    )
    # Executed-project artifact links are relative to code/ in the delivered ZIP.
    markdown = re.sub(
        r"(?<!!)\[([^\]]+)\]\((artifacts/[^)]+)\)",
        r"[\1](code/\2)",
        markdown,
    )
    markdown = registry.normalize(markdown)
    # Do not expose raw display-math command pairs to the line converter as prose.
    markdown = re.sub(r"\\\[(.*?)\\\]", lambda m: "\n\\[" + m[1] + "\\]\n", markdown, flags=re.S)
    for token, listing in listings.items():
        markdown = markdown.replace(token, listing)
    lines = markdown.splitlines()
    title, title_lines = _title(lines)
    figures_by_alias: dict[str, dict] = {}
    for figure in figures:
        for alias in [figure["original_path"], *figure.get("aliases", [])]:
            if alias in figures_by_alias and figures_by_alias[alias] is not figure:
                raise PublicationError("ambiguous_figure", f"Figure alias is ambiguous: {alias}")
            figures_by_alias[alias] = figure
    # Authors can explicitly map publisher labels to registered image paths in
    # a Markdown table. Resolve only those exact mappings, never guessed order.
    figure_labels: dict[str, set[str]] = {}
    for line in _without_code_fences(markdown).splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip("`") for cell in _table_cells(line)]
        labels = [cell for cell in cells if re.fullmatch(r"fig:[\w.:-]+", cell)]
        targets = {figures_by_alias[cell]["id"] for cell in cells if cell in figures_by_alias}
        if labels and len(targets) == 1:
            figure_labels.setdefault(targets.pop(), set()).update(labels)
    used: set[str] = set()
    body: list[str] = []
    abstract: list[str] = []
    block: list[str] = []
    supplementary: list[str] = []
    in_abstract = False
    in_references = False
    table_count = 0

    def flush() -> None:
        if block:
            target = abstract if in_abstract else body
            target.append(_convert("\n".join(block)))
            block.clear()

    def figure_tex(figure: dict, caption: str | None = None) -> str:
        used.add(figure["id"])
        caption = registry.normalize(caption or figure.get("caption", ""))
        if not caption.strip():
            raise PublicationError(
                "missing_figure_caption", f"Figure {figure['id']} lacks a caption."
            )
        safe_markup(caption)
        extra_labels = "".join(
            "\\label{" + label + "}"
            for label in sorted(figure_labels.get(figure["id"], set()) - {"fig:" + figure["id"]})
        )
        return (
            "\\begin{figure}[htbp]\n\\centering\n"
            f"\\includegraphics[width=0.9\\linewidth,height=0.65\\textheight,keepaspectratio]"
            f"{{figures/{figure['filename']}}}\n"
            f"\\caption{{{_convert(caption, inline=True)}}}\\label{{fig:{figure['id']}}}"
            f"{extra_labels}\n"
            "\\end{figure}\n"
        )

    i = 0
    while i < len(lines):
        if i in title_lines:
            i += 1
            continue
        line = lines[i]
        if fence := re.match(r"^\s*(`{3,}|~{3,})", line):
            flush()
            code = []
            i += 1
            while i < len(lines):
                end = re.fullmatch(
                    r"\s*" + re.escape(fence[1][0]) + "{" + str(len(fence[1])) + r",}\s*", lines[i]
                )
                if end:
                    i += 1
                    break
                code.append(lines[i])
                i += 1
            else:
                raise PublicationError(
                    "malformed_code", "The manuscript has an unclosed code fence."
                )
            target = abstract if in_abstract else body
            target.append(
                r"\begin{Verbatim}[breaklines=true,breakanywhere=true,fontsize=\small]"
                + "\n" + "\n".join(code) + "\n" + r"\end{Verbatim}"
            )
            continue
        if line.strip().startswith((r"\[", "$$")):
            delimiter = r"\]" if line.strip().startswith(r"\[") else "$$"
            block.append(line)
            i += 1
            if delimiter not in line.strip()[2:]:
                while i < len(lines):
                    block.append(lines[i])
                    closed = delimiter in lines[i]
                    i += 1
                    if closed:
                        break
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            flush()
            level, name = len(heading[1]), _heading_name(heading[2])
            i += 1
            in_abstract = name.lower() in {"abstract", "摘要"}
            in_references = name.lower() in {"references", "bibliography", "参考文献"}
            if in_abstract or in_references:
                continue
            command = "section" if level <= 2 else "subsection" if level == 3 else "subsubsection"
            body.append(f"\\{command}{{{_convert(name, inline=True)}}}")
            continue
        if in_references:
            i += 1
            continue
        if image := re.match(
            r"^\s*!\[([^\]]*)\]\(([^)]+)\)(?:\s*\{#([A-Za-z0-9_.:-]+)\})?\s*$", line
        ):
            flush()
            figure = figures_by_alias.get(image[2])
            if figure is None:
                raise PublicationError("missing_figure", f"Unselected/missing figure: {image[2]}")
            if image[3]:
                figure_labels.setdefault(figure["id"], set()).add(image[3])
            body.append(figure_tex(figure, image[1]))
            i += 1
            continue
        if (
            line.strip().startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\s*\|?\s*:?-+", lines[i + 1])
        ):
            caption = ""
            display_number = ""
            while block and not block[-1].strip():
                block.pop()
            if block:
                match = re.match(
                    r"^\s*(?:\*\*)?(?:Table|表)\s*(S?\d+[a-z]?)\s*[:：.]"
                    r"\s*(.+?)(?:\*\*)?$", block[-1]
                )
                if match:
                    display_number, caption = match[1], match[2]
                    block.pop()
            flush()
            rows = [line]
            i += 1
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            table_count += 1
            cells = [_table_cells(row) for row in rows]
            ncols = len(cells[0])
            if not ncols or any(len(row) != ncols for row in cells):
                raise PublicationError(
                    "malformed_table", f"Table {table_count} has unequal row widths."
                )
            caption = caption or (
                "、".join(cells[0]) if language == "zh" else " and ".join(cells[0])
            )
            table = _table_tex(cells, caption, table_count, long=len(rows) > 17,
                               display_number=display_number)
            if len(rows) > 17:
                supplementary.append(table)
                reference = f"\\ref{{tab:{table_count}}}"
                note = (
                    f"完整数据表见补充结果中的表 {reference}。"
                    if language == "zh"
                    else f"The complete grid is in Table {reference} in the supplementary results."
                )
                body.append(_convert(note))
            else:
                body.append(table)
            continue
        block.append(line)
        i += 1
    flush()
    if not abstract or not "".join(abstract).strip():
        raise PublicationError("missing_abstract", "The revised manuscript needs an abstract.")
    remaining = [figure for figure in figures if figure["id"] not in used]
    if remaining:
        body.append("\\section*{" + ("研究图表" if language == "zh" else "Research figures") + "}")
        body.extend(figure_tex(figure) for figure in remaining)
    if not registry.cited:
        raise PublicationError(
            "missing_citations", "A research paper must cite its inspected sources."
        )
    body.append(r"\FloatBarrier")
    body.append(_bibliography(registry))
    if supplementary:
        heading = "补充结果" if language == "zh" else "Supplementary results"
        body.extend([r"\clearpage\appendix", "\\section{" + heading + "}", *supplementary])
    tex = _preamble(language, title, "\n".join(abstract)) + "\n".join(body) + "\n\\end{document}\n"
    cited_after = set(re.findall(r"\\cite\w*\{([^}]+)\}", tex))
    unknown = {key.strip() for group in cited_after for key in group.split(",")} - set(
        registry.cited
    )
    if unknown:
        raise PublicationError(
            "unknown_citation", f"Converter introduced unknown references: {unknown}"
        )
    references = set(re.findall(r"\\(?:ref|eqref)\{([^}]+)\}", tex))
    labels = re.findall(r"\\label\{([^}]+)\}", tex)
    if references - set(labels) or len(labels) != len(set(labels)):
        raise PublicationError(
            "unresolved_cross_reference", "Missing or duplicate figure/table/equation labels."
        )
    (output_dir / "paper.tex").write_text(tex, encoding="utf-8")
    (output_dir / "references.bib").write_text(registry.export_bibtex(), encoding="utf-8")
    (output_dir / "manuscript.md").write_text(markdown, encoding="utf-8")
    return {
        "title": title,
        "template_version": TEMPLATE_VERSION,
        "cited_keys": registry.cited,
        "figure_ids": sorted(used),
        "table_count": table_count,
        "prose_anchors": prose_anchors(markdown),
        **prose_counts(markdown),
    }


def _bibliography(registry: CitationRegistry) -> str:
    lines = [r"\begin{thebibliography}{99}"]
    for key in registry.cited:
        source = registry.entries[key]
        authors = source.get("author") or ", ".join(source.get("authors", []))
        title = source.get("title", "")
        year = str(source.get("year", ""))
        if not title or not authors or not year:
            raise PublicationError(
                "incomplete_citation",
                f"Source {key} lacks title/authors/year.",
                "literature_collect",
            )
        parts = [
            str(authors),
            str(title),
            str(source.get("journal") or source.get("booktitle") or ""),
            year,
        ]
        prose = ". ".join(x.rstrip(".") for x in parts if x) + "."
        safe_markup(prose)
        lines.append("\\bibitem{" + key + "} " + _convert(prose, inline=True))
        doi = str(source.get("doi") or "")
        if doi:
            url = "https://doi.org/" + doi.removeprefix("https://doi.org/")
            if re.search(r"[{}\\\s]", url):
                raise PublicationError("invalid_citation_url", f"Invalid DOI URL for {key}.")
            lines.append("\\url{" + url + "}")
    return "\n".join([*lines, r"\end{thebibliography}"])


def _preamble(language: str, title: str, abstract: str) -> str:
    document_class = (
        r"\documentclass[UTF8,fontset=none,11pt]{ctexart}"
        if language == "zh"
        else r"\documentclass[11pt]{article}"
    )
    fonts = (
        r"""
\usepackage{fontspec}
\IfFontExistsTF{Noto Serif CJK SC}{\setCJKmainfont{Noto Serif CJK SC}}{
  \IfFontExistsTF{WenQuanYi Zen Hei}{\setCJKmainfont{WenQuanYi Zen Hei}}{
    \setCJKmainfont{Droid Sans Fallback}}}
"""
        if language == "zh"
        else r"\usepackage{fontspec}\setmainfont{Latin Modern Roman}"
    )
    return (
        document_class
        + "\n"
        + fonts
        + r"""
\usepackage[a4paper,margin=24mm]{geometry}
\usepackage{amsmath,amssymb,booktabs,longtable,tabularx,array,graphicx,placeins,float}
\floatstyle{ruled}
\newfloat{algorithm}{htbp}{loa}
\floatname{algorithm}{Algorithm}
\usepackage[numbers,sort&compress]{natbib}
\usepackage{caption}
\usepackage{fvextra}
\usepackage{xurl}
\usepackage[colorlinks=true,linkcolor=blue,citecolor=blue,urlcolor=blue]{hyperref}
\setlength{\parindent}{1em}
\setlength{\parskip}{0.25em}
\setlength{\emergencystretch}{4em}
\captionsetup{font=small,labelfont=bf}
\pagestyle{plain}
\makeatletter
\renewcommand{\maketitle}{\begin{center}{\LARGE\bfseries\@title\par}\end{center}\vspace{1em}}
\makeatother
\title{"""
        + _convert(title, inline=True)
        + r"""}
\author{}
\date{}
\begin{document}
\maketitle
\begin{abstract}
"""
        + abstract
        + "\n\\end{abstract}\n"
    )
