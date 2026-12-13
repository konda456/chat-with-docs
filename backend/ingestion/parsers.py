"""File -> ordered list of TextBlock / TableBlock.

The key goal is keeping tables intact: cells stay in rows with their column headers,
instead of being flattened into a stream of words.
"""
from __future__ import annotations

import csv
import io
import re
import statistics
from pathlib import Path

from .blocks import Block, ParseError, TableBlock, TextBlock

SUPPORTED_TYPES = {"pdf", "md", "txt", "csv"}
_EXT_MAP = {".pdf": "pdf", ".md": "md", ".markdown": "md", ".txt": "txt", ".text": "txt", ".csv": "csv"}


def detect_type(filename: str) -> str | None:
    return _EXT_MAP.get(Path(filename).suffix.lower())


def parse_file(path: Path, file_type: str, display_name: str = "") -> tuple[list[Block], int | None]:
    """Returns (blocks, page_count). page_count is None for non-paged formats.
    `display_name` is the user's original filename (files are stored under random names)."""
    if file_type == "pdf":
        return parse_pdf(path)
    text = _read_text(path)
    if file_type == "md":
        blocks = parse_markdown(text)
    elif file_type == "csv":
        blocks = parse_csv(text, caption=display_name or path.name)
    else:
        blocks = parse_plain(text)
    if not blocks:
        raise ParseError("The file is empty or has no readable text.")
    return blocks, None


# --------------------------------------------------------------------------- helpers


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _clean_cell(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _normalize_table(raw_rows: list[list]) -> tuple[list[str], list[list[str]]] | None:
    """Clean cells, drop empty rows/columns, pick a header. None if it isn't really a table."""
    rows = [[_clean_cell(c) for c in r] for r in raw_rows if r]
    rows = [r for r in rows if any(r)]
    if len(rows) < 2:
        return None
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [i for i in range(width) if any(r[i] for r in rows)]
    if len(keep) < 2:
        return None
    rows = [[r[i] for i in keep] for r in rows]
    header, body = rows[0], rows[1:]
    # Fill blank header cells (often merged cells) so every value keeps a column name.
    header = [h or f"Column {i + 1}" for i, h in enumerate(header)]
    return header, body


class _SectionTracker:
    """Keeps a heading path. Larger (or equal-level) headings pop smaller ones."""

    def __init__(self):
        self.stack: list[tuple[float, str]] = []  # (rank, title); higher rank = bigger heading

    def push(self, rank: float, title: str) -> None:
        while self.stack and self.stack[-1][0] <= rank:
            self.stack.pop()
        self.stack.append((rank, title))

    @property
    def path(self) -> str:
        return " > ".join(t for _, t in self.stack)


# --------------------------------------------------------------------------- PDF


def parse_pdf(path: Path) -> tuple[list[Block], int]:
    import pdfplumber

    blocks: list[Block] = []
    sections = _SectionTracker()
    try:
        pdf = pdfplumber.open(path)
    except Exception as e:  # corrupt / encrypted
        raise ParseError(f"Could not open PDF: {e}") from e

    with pdf:
        page_count = len(pdf.pages)
        body_size = _body_font_size(pdf.pages[: min(5, page_count)])
        open_table: TableBlock | None = None  # a table that ended its page; may continue on the next

        for pno, page in enumerate(pdf.pages, start=1):
            tables = page.find_tables()
            bboxes = [t.bbox for t in tables]

            def outside_tables(obj, bboxes=bboxes):
                if obj.get("object_type") != "char":
                    return True
                cx = (obj["x0"] + obj["x1"]) / 2
                cy = (obj["top"] + obj["bottom"]) / 2
                return not any(x0 <= cx <= x1 and top <= cy <= bottom for x0, top, x1, bottom in bboxes)

            text_page = page.filter(outside_tables) if bboxes else page
            items: list[tuple[float, str, object]] = []
            for line in text_page.extract_text_lines(return_chars=True, strip=True):
                items.append((line["top"], "line", line))
            for t in tables:
                items.append((t.bbox[1], "table", t))
            items.sort(key=lambda x: x[0])

            para: list[str] = []
            prev_line = None

            def flush():
                nonlocal para
                text = " ".join(para).strip()
                if text:
                    blocks.append(TextBlock(text=_dehyphenate(text), page=pno, section=sections.path))
                para = []

            for idx, (_, kind, obj) in enumerate(items):
                if kind == "table":
                    flush()
                    prev_line = None
                    norm = _normalize_table(obj.extract())
                    if norm is None:
                        continue
                    header, body = norm
                    # Continuation of a table that ended the previous page: same width, near the top
                    # of this page (allowing up to 2 short running-header lines above it).
                    lines_above = [o for _, k, o in items[:idx] if k == "line"]
                    near_top = len(lines_above) <= 2 and all(len(o["text"]) < 80 for o in lines_above)
                    if open_table is not None and near_top and len(header) == len(open_table.header):
                        if header != open_table.header:
                            body = [header] + body  # this page has no repeated header row
                        open_table.rows.extend(body)
                        open_table.page_end = pno
                    else:
                        tb = TableBlock(header=header, rows=body, page_start=pno, page_end=pno, section=sections.path)
                        blocks.append(tb)
                        open_table = tb
                    continue

                line = obj
                text = line["text"].strip()
                if not text:
                    continue
                size = _line_size(line)
                if _is_heading(line, text, size, body_size):
                    flush()
                    sections.push(size, text)
                    prev_line = None
                    continue
                if prev_line is not None:
                    gap = line["top"] - prev_line["bottom"]
                    height = max(prev_line["bottom"] - prev_line["top"], 1)
                    if gap > 0.8 * height:
                        flush()
                para.append(text)
                prev_line = line
            flush()

            # Only a table that is the last thing on its page can continue onto the next page.
            if not items or items[-1][1] != "table":
                open_table = None

    if not any(isinstance(b, TableBlock) or b.text for b in blocks):
        raise ParseError(
            "No extractable text found. This looks like a scanned/image-only PDF; OCR is not supported."
        )
    return blocks, page_count


def _body_font_size(pages) -> float:
    sizes = [round(c["size"], 1) for p in pages for c in p.chars if c.get("text", "").strip()]
    return statistics.median(sizes) if sizes else 10.0


def _line_size(line) -> float:
    chars = [c for c in line.get("chars", []) if c.get("text", "").strip()]
    return statistics.mean(c["size"] for c in chars) if chars else 0.0


def _is_heading(line, text: str, size: float, body_size: float) -> bool:
    if len(text) > 120 or not re.search(r"[A-Za-z]", text) or text.endswith((".", ",", ";")):
        return False
    if size >= body_size * 1.2:
        return True
    chars = [c for c in line.get("chars", []) if c.get("text", "").strip()]
    is_bold = bool(chars) and all("bold" in c.get("fontname", "").lower() for c in chars)
    return is_bold and len(text) < 80 and size >= body_size * 0.95


def _dehyphenate(text: str) -> str:
    return re.sub(r"(\w)- (\w)", r"\1\2", text)


# --------------------------------------------------------------------------- Markdown

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_MD_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _md_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [_clean_cell(c) for c in re.split(r"(?<!\\)\|", s)]


def parse_markdown(text: str) -> list[Block]:
    blocks: list[Block] = []
    sections = _SectionTracker()
    lines = text.splitlines()
    para: list[str] = []
    in_code = False

    def flush():
        nonlocal para
        t = "\n".join(para).strip()
        if t:
            blocks.append(TextBlock(text=t, page=None, section=sections.path))
        para = []

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            in_code = not in_code
            para.append(line)
            i += 1
            continue
        if in_code:
            para.append(line)
            i += 1
            continue
        m = _MD_HEADING.match(line)
        if m:
            flush()
            sections.push(7 - len(m.group(1)), m.group(2))
            i += 1
            continue
        # Pipe table: header line followed by a |---|---| separator.
        if "|" in line and i + 1 < len(lines) and _MD_TABLE_SEP.match(lines[i + 1]):
            flush()
            raw = [_md_cells(line)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                raw.append(_md_cells(lines[i]))
                i += 1
            norm = _normalize_table(raw)
            if norm:
                blocks.append(TableBlock(header=norm[0], rows=norm[1], page_start=None, page_end=None, section=sections.path))
            continue
        if not line.strip():
            flush()
        else:
            para.append(line)
        i += 1
    flush()
    return blocks


# --------------------------------------------------------------------------- Plain text / CSV


def parse_plain(text: str) -> list[Block]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text)]
    return [TextBlock(text=p, page=None, section="") for p in paras if p]


def parse_csv(text: str, caption: str) -> list[Block]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    norm = _normalize_table(rows)
    if norm is None:
        return parse_plain(text)
    return [TableBlock(header=norm[0], rows=norm[1], page_start=None, page_end=None, section="", caption=caption)]
