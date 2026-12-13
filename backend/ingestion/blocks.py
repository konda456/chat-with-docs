from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TextBlock:
    """A paragraph of prose under a heading path like "Results > Revenue"."""

    text: str
    page: int | None
    section: str


@dataclass
class TableBlock:
    """A table kept as rows of cells, so the chunker can repeat the header row in every chunk."""

    header: list[str]
    rows: list[list[str]]
    page_start: int | None
    page_end: int | None
    section: str
    caption: str = ""


Block = TextBlock | TableBlock


class ParseError(Exception):
    """A file we cannot extract any text from (e.g. a scanned PDF). Shown to the user."""
