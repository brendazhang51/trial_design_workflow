"""Check that every quote in params.json is in protocol.txt, on the page it cites.

Only runs of whitespace and hyphens at a line end are normalized, so line breaks from
the PDF do not matter; any other difference is an error. A match shows that the
protocol contains the words, not that they support the chosen value: that stays with
the reviewer.
"""

import re
from dataclasses import dataclass

from ts_build import Finding
from ts_inputs import Params

PAGE_MARKER = re.compile(r"^=== PDF page (\d+) \(printed (.+?)\) ===$", re.M)
# "ran-<newline>domised" may be one word or, as in "double-<newline>blind", keep its hyphen.
LINE_END_HYPHEN = re.compile(r"(?<=\w)-[ \t]*\r?\n\s*(?=\w)")
HYPHEN_READINGS = ("- ", "-", "")
CITED_PAGE = re.compile(r"(PDF\s*)?(\d+)", re.I)


@dataclass(frozen=True)
class Page:
    number: str
    label: str
    start: int
    end: int

    @property
    def name(self) -> str:
        return f"PDF {self.number}" if self.label == "n/a" else self.label


def normalize(text: str) -> str:
    return " ".join(text.split())


def read_pages(text: str, hyphen: str = "- ") -> tuple[str, list[Page]]:
    """The whole protocol as one normalized string, and where each page sits in it.

    `hyphen` is what a hyphen at a line end becomes.
    """
    pieces = PAGE_MARKER.split(text)[1:]
    if not pieces:
        raise ValueError("--text has no page markers; write it with protocol_text.py")
    bodies, pages, start = [], [], 0
    for number, label, body in zip(pieces[::3], pieces[1::3], pieces[2::3], strict=True):
        body = normalize(LINE_END_HYPHEN.sub(hyphen, body))
        pages.append(Page(number, label, start, start + len(body)))
        bodies.append(body)
        start += len(body) + 1
    return " ".join(bodies), pages


def pages_with(quote: str, protocol: str, pages: list[Page]) -> list[Page]:
    found, at = [], protocol.find(quote)
    while at >= 0:
        end = at + len(quote)
        found += [p for p in pages if p.start < end and at < p.end and p not in found]
        at = protocol.find(quote, at + 1)
    return found


def is_cited(page: Page, citation: str) -> bool:
    """'PDF 3' names a PDF page; a bare number names a printed page."""
    return any(
        number == (page.number if pdf else page.label)
        for pdf, number in CITED_PAGE.findall(citation)
    )


def quote_findings(params: Params, text: str) -> list[Finding]:
    readings = [read_pages(text, hyphen) for hyphen in HYPHEN_READINGS]
    findings = []
    for value in params.values:
        if not value.quote:
            continue
        quote = normalize(value.quote)
        found = next((hit for r in readings if (hit := pages_with(quote, *r))), [])
        if not found:
            message = f"quote is not in the protocol text: {value.quote!r}"
            findings.append(Finding("QUOTE_NOT_FOUND", value.tsparmcd, message))
        elif value.page and not any(is_cited(p, value.page) for p in found):
            names = ", ".join(p.name for p in found[:5])
            message = f"quote is on page {names}, not {value.page}: {value.quote!r}"
            findings.append(Finding("QUOTE_PAGE", value.tsparmcd, message))
    return findings
