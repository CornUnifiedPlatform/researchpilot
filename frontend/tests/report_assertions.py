"""Compare saved Markdown with visible text without erasing scientific symbols."""

from html.parser import HTMLParser

from markdown_it import MarkdownIt


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"p", "li", "td", "th", "tr", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append(" ")

    def handle_starttag(self, tag, attrs):
        if tag in {"br", "hr"}:
            self.parts.append(" ")
        if tag == "img":
            self.parts.append(dict(attrs).get("alt", ""))


def normalized(value):
    return " ".join(value.split())


def rendered_text(source):
    # Matches the application's safe CommonMark + GFM table presentation. Keep
    # operators, code and punctuation intact: a broad regex can hide missing data.
    parser = VisibleText()
    parser.feed(MarkdownIt("commonmark", {"html": False}).enable("table").render(source))
    return normalized("".join(parser.parts))


def assert_report_content(text, report):
    expected = [report["summary"], *report["findings"], *report["changes_from_previous"], *report["limitations"]]
    for item in expected:
        assert rendered_text(item) in normalized(text), f"Saved report text missing: {item[:100]}"
    for check in report["checks"]:
        for item in [check["name"], check["detail"]]:
            assert normalized(item) in normalized(text), f"Saved check text missing: {item[:100]}"
