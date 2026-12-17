"""Blocks -> chunks.

Prose: packed into ~TEXT_TARGET-char chunks that never cross a section boundary,
with a short sentence overlap between neighbours.

Tables: split into groups of rows. EVERY table chunk repeats the header row (plus caption,
section and page), so "Q3 | 4.2" never loses the fact that the column is "Revenue ($M)".
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .blocks import Block, TableBlock, TextBlock

TEXT_TARGET = 1400  # chars (~350 tokens)
TEXT_MAX = 2000
OVERLAP = 200
TABLE_TARGET = 1600


@dataclass
class ChunkDraft:
    content: str
    kind: str  # text | table
    page_start: int | None
    page_end: int | None
    section: str
    url: str = ""


def chunk_blocks(blocks: list[Block]) -> list[ChunkDraft]:
    out: list[ChunkDraft] = []
    run: list[TextBlock] = []
    table_no = 0

    def flush_run():
        if run:
            out.extend(_chunk_text_run(run))
            run.clear()

    for b in blocks:
        if isinstance(b, TableBlock):
            flush_run()
            table_no += 1
            out.extend(_chunk_table(b, table_no))
        else:
            if run and (run[-1].section, run[-1].url) != (b.section, b.url):
                flush_run()
            run.append(b)
    flush_run()
    return [c for c in out if c.content.strip()]


# --------------------------------------------------------------------------- prose


def _split_long(text: str) -> list[str]:
    """Split an oversized paragraph on sentence boundaries."""
    if len(text) <= TEXT_MAX:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+", text)
    parts, cur = [], ""
    for s in sentences:
        while len(s) > TEXT_MAX:  # pathological: no sentence breaks
            parts.append(s[:TEXT_MAX])
            s = s[TEXT_MAX:]
        if cur and len(cur) + len(s) + 1 > TEXT_TARGET:
            parts.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    return parts


def _tail(text: str) -> str:
    """Last sentence(s) up to OVERLAP chars, used to start the next chunk."""
    if len(text) <= OVERLAP:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    tail = ""
    for s in reversed(sentences):
        if len(tail) + len(s) > OVERLAP:
            break
        tail = f"{s} {tail}".strip()
    return tail


def _chunk_text_run(run: list[TextBlock]) -> list[ChunkDraft]:
    section, url = run[0].section, run[0].url
    pieces: list[tuple[str, int | None]] = []
    for b in run:
        for p in _split_long(b.text):
            pieces.append((p, b.page))

    chunks: list[ChunkDraft] = []
    buf: list[str] = []
    pages: list[int] = []
    size = 0

    def emit():
        nonlocal buf, pages, size
        content = "\n\n".join(buf).strip()
        if content:
            chunks.append(
                ChunkDraft(content, "text", min(pages) if pages else None, max(pages) if pages else None, section, url)
            )
        tail = _tail(content)
        buf = [tail] if tail else []
        pages = pages[-1:] if tail and pages else []
        size = len(tail)

    for text, page in pieces:
        if size and size + len(text) > TEXT_TARGET:
            emit()
        buf.append(text)
        if page is not None:
            pages.append(page)
        size += len(text) + 2
    # Avoid emitting a chunk that is only the overlap tail of the previous one.
    if buf and (not chunks or "\n\n".join(buf).strip() != _tail(chunks[-1].content)):
        emit()
    return chunks


# --------------------------------------------------------------------------- tables


def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def _chunk_table(t: TableBlock, table_no: int) -> list[ChunkDraft]:
    label = t.caption or t.section or f"Table {table_no}"
    if t.page_start:
        pages = f"page {t.page_start}" if t.page_start == t.page_end else f"pages {t.page_start}-{t.page_end}"
        label = f"{label} ({pages})"
    head = [f"Table: {label}", _md_row(t.header), _md_row(["---"] * len(t.header))]
    head_len = sum(len(h) + 1 for h in head)

    rows = t.rows or [[""] * len(t.header)]
    chunks: list[ChunkDraft] = []
    group: list[str] = []
    size = head_len
    total = len(rows)
    start = 0
    for i, r in enumerate(rows):
        line = _md_row(r)
        if group and size + len(line) > TABLE_TARGET:
            chunks.append(_table_chunk(head, group, start, i, total, t))
            group, size, start = [], head_len, i
        group.append(line)
        size += len(line) + 1
    if group:
        chunks.append(_table_chunk(head, group, start, total, total, t))
    return chunks


def _table_chunk(head, group, start, end, total, t: TableBlock) -> ChunkDraft:
    lines = list(head)
    if total > len(group):
        lines[0] += f" - rows {start + 1}-{end} of {total}"
    content = "\n".join(lines + group)
    return ChunkDraft(content, "table", t.page_start, t.page_end, t.section, t.url)
