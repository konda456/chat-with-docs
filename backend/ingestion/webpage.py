"""HTML -> TextBlock / TableBlock, plus the links on the page.

Menus, scripts and form fields are dropped. Headings become section paths under the page title,
and tables keep their header row, like every other format.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from .blocks import Block, TableBlock, TextBlock
from .parsers import SectionTracker, normalize_table, parse_plain

_DROP = (
    "title script style noscript template svg iframe nav select textarea object canvas".split()
)
_HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
_BLOCK = set(
    "address article aside blockquote body dd details div dl dt fieldset figcaption figure footer form header "
    "hr li main ol p section summary ul table thead tbody tfoot tr td th caption".split()
)
TITLE_RANK = 10  # above every heading, so the page title stays at the root of the section path


@dataclass
class Page:
    url: str
    title: str
    blocks: list[Block] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def text_size(self) -> int:
        return sum(len(b.text) if isinstance(b, TextBlock) else 100 for b in self.blocks)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_text_page(text: str, url: str) -> Page:
    blocks = parse_plain(text)
    for b in blocks:
        b.url = url
    return Page(url=url, title="", blocks=blocks)


def parse_html(data: bytes, url: str, charset: str | None = None, keep_footer: bool = True) -> Page:
    """`keep_footer`: a crawl keeps the site footer (address, phone) from its first page only."""
    soup = BeautifulSoup(data, "html.parser", from_encoding=charset)
    title = _squash(soup.title.get_text()) if soup.title else ""
    if not title:
        h1 = soup.find("h1")
        title = _squash(h1.get_text(" ")) if h1 else ""
    title = title[:200]
    links = _links(soup, url)

    for el in soup.find_all(_DROP) + soup.find_all(attrs={"role": "navigation"}):
        el.extract()
    for el in soup.find_all(["header", "footer"]):
        if el.find_parent(["article", "main", "section"]):
            continue
        if (el.name == "header" and not el.find("h1")) or (el.name == "footer" and not keep_footer):
            el.extract()

    walker = _Walker(url, title)
    walker.walk(soup.body or soup)
    walker.finish()
    return Page(url=url, title=title, blocks=walker.blocks, links=links)


def _links(soup: BeautifulSoup, url: str) -> list[str]:
    base_tag = soup.find("base", href=True)
    out: list[str] = []
    for a in soup.find_all("a", href=True):
        try:
            base = urljoin(url, str(base_tag["href"])) if base_tag else url
            link = urljoin(base, str(a["href"]).strip())
        except ValueError:
            continue
        if link.lower().startswith(("http://", "https://")):
            out.append(link)
    return list(dict.fromkeys(out))


class _Walker:
    def __init__(self, url: str, title: str):
        self.url = url
        self.blocks: list[Block] = []
        self.sections = SectionTracker()
        if title:
            self.sections.push(TITLE_RANK, title)
        self.inline: list[str] = []
        self.prefix = ""
        # A heading nothing has been written under yet: (rank, title, parent section).
        self.empty_heading: tuple[int, str, str] | None = None

    def _add(self, block: Block) -> None:
        block.url = self.url
        self.blocks.append(block)
        self.empty_heading = None

    def flush(self) -> None:
        lines = [_squash(line) for line in "".join(self.inline).split("\n")]
        text = "\n".join(line for line in lines if line)
        self.inline = []
        if text:
            self._add(TextBlock(text=self.prefix + text, page=None, section=self.sections.path))
            self.prefix = ""

    def _keep_empty_heading(self) -> None:
        # Headings used as a plain list (cards of names) have no text below them. Keep them as text.
        if self.empty_heading:
            _, title, parent = self.empty_heading
            self._add(TextBlock(text=title, page=None, section=parent))

    def finish(self) -> None:
        self.flush()
        self._keep_empty_heading()

    def _heading(self, el: Tag) -> None:
        text = _squash(el.get_text(" "))
        if not text:
            return
        rank = 7 - int(el.name[1])
        if self.empty_heading and rank >= self.empty_heading[0]:
            self._keep_empty_heading()
        self.sections.push(rank, text)
        parent = " > ".join(t for _, t in self.sections.stack[:-1])
        self.empty_heading = (rank, text, parent)

    def _table(self, el: Tag) -> bool:
        """False when it is not a data table (layout table, single column): the caller walks into it."""
        if el.find(["table", *_HEADINGS]):
            return False
        rows = []
        for tr in el.find_all("tr"):
            row: list[str] = []
            for cell in tr.find_all(["td", "th"], recursive=False):
                span = str(cell.get("colspan", "1"))
                row.append(cell.get_text(" "))
                row += [""] * (min(int(span), 50) - 1 if span.isdecimal() else 0)
            rows.append(row)
        norm = normalize_table(rows)
        if norm is None:
            return False
        caption = _squash(el.caption.get_text(" ")) if el.caption else ""
        self._add(TableBlock(norm[0], norm[1], None, None, self.sections.path, caption))
        return True

    def walk(self, el: Tag) -> None:
        after_tag = False
        for child in el.children:
            if not isinstance(child, Tag):
                if type(child) is NavigableString:  # not comments, doctypes or CDATA
                    self.inline.append(re.sub(r"\s+", " ", str(child)))
                    after_tag = False
                continue
            name = child.name
            if name == "br":
                self.inline.append("\n")
            elif name in _HEADINGS:
                self.flush()
                self._heading(child)
            elif name == "pre":
                self.flush()
                text = child.get_text().strip("\n")
                if text.strip():
                    self._add(TextBlock(text=text, page=None, section=self.sections.path))
            elif name in _BLOCK:
                self.flush()
                if name == "table" and self._table(child):
                    continue
                if name == "li":
                    self.prefix = "- "
                self.walk(child)
                self.flush()
                if name == "li":
                    self.prefix = ""
            else:
                if after_tag:  # <span>From</span><span>500</span> is two words on screen
                    self.inline.append(" ")
                self.walk(child)
            after_tag = True
