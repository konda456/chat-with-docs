"""Read one web page, or a whole website (same host only), into pages of blocks.

A crawl is breadth-first from the start page, then fills up from the sitemap. It obeys robots.txt,
waits between requests, and stops at a page limit and a time limit.
The result is stored as one JSON file per version, so re-indexing never needs the network.
"""
from __future__ import annotations

import dataclasses
import html
import json
import logging
import re
import time
from collections import deque
from typing import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from .blocks import Block, ParseError, TableBlock, TextBlock
from .fetch import USER_AGENT, FetchError, fetch, normalize_url
from .webpage import Page, parse_html, parse_text_page

log = logging.getLogger("cwd")

DELAY = 0.5  # seconds between requests to the same site
MAX_SECONDS = 600
MIN_TEXT = 40  # less than this is an empty shell, usually a page built by JavaScript
MAX_SITEMAPS = 5
MAX_SITEMAP_URLS = 1000

NO_TEXT = "No readable text found. The page may need JavaScript or a login, which is not supported."
_NOT_PAGES = re.compile(
    r"\.(pdf|jpe?g|png|gif|webp|svg|ico|css|js|json|xml|zip|gz|rar|7z|exe|dmg|apk|mp[34]|webm|mov|avi|wav|"
    r"docx?|xlsx?|pptx?|csv|woff2?|ttf)$",
    re.I,
)


class Cancelled(Exception):
    """The version was deleted while its pages were being read."""


def fetch_page(url: str, keep_footer: bool = True) -> Page:
    res = fetch(url)
    if res.content_type in ("text/html", "application/xhtml+xml"):
        try:
            return parse_html(res.body, res.url, res.charset, keep_footer)
        except RecursionError as e:
            raise FetchError("This page is too complex to read.") from e
    if res.content_type == "text/plain":
        try:
            text = res.body.decode(res.charset or "utf-8", errors="replace")
        except LookupError:  # unknown charset name
            text = res.body.decode("utf-8", errors="replace")
        return parse_text_page(text, res.url)
    raise FetchError("This link is not a web page. If it is a document, download it and upload the file instead.")


def read_web(url: str, whole_site: bool, max_pages: int, on_page: Callable[[int], bool] = lambda n: True) -> list[Page]:
    """`on_page(count)` is called after each page; returning False stops with Cancelled."""
    if whole_site:
        pages = _crawl(url, max_pages, on_page)
    else:
        pages = [p for p in [fetch_page(url)] if p.text_size >= MIN_TEXT]
        if pages and not on_page(1):
            raise Cancelled
    if not pages:
        raise ParseError(NO_TEXT)
    return pages


# --------------------------------------------------------------------------- crawl


def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _key(url: str) -> str:
    """Same page for our purposes: http/https, www and a trailing slash don't matter."""
    p = urlsplit(url)
    return f"{_site(url)}{p.path.rstrip('/')}?{p.query}"


def _robots(url: str) -> RobotFileParser:
    p = urlsplit(url)
    robots = RobotFileParser()
    try:
        robots.parse(fetch(f"{p.scheme}://{p.netloc}/robots.txt").body.decode("utf-8", errors="replace").splitlines())
    except FetchError as e:
        if e.status is None or not 400 <= e.status < 500:
            raise FetchError("Could not read the website's robots.txt, so its pages were not read. Try again later.") from e
        robots.parse([])  # no robots.txt: everything is allowed
    return robots


def _sitemap_urls(start: str, robots: RobotFileParser) -> list[str]:
    p = urlsplit(start)
    todo = deque(robots.site_maps() or [f"{p.scheme}://{p.netloc}/sitemap.xml"])
    seen: set[str] = set()
    urls: list[str] = []
    while todo and len(seen) < MAX_SITEMAPS and len(urls) < MAX_SITEMAP_URLS:
        loc = todo.popleft()
        if loc in seen:
            continue
        seen.add(loc)
        try:
            text = fetch(loc).body.decode("utf-8", errors="replace")
        except FetchError:
            continue
        # A regex, not an XML parser: we only need <loc>, and it is immune to XML entity bombs.
        found = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", text)
        (todo if "<sitemapindex" in text else urls).extend(html.unescape(u) for u in found)
    return urls[:MAX_SITEMAP_URLS]


def _crawl(start: str, max_pages: int, on_page: Callable[[int], bool]) -> list[Page]:
    began = time.monotonic()
    first = fetch_page(start)
    site = _site(first.url)
    robots = _robots(first.url)
    if not robots.can_fetch(USER_AGENT, first.url):
        raise FetchError("This website does not allow automated reading (robots.txt).")
    delay = max(DELAY, float(robots.crawl_delay(USER_AGENT) or 0))

    pages: list[Page] = []
    seen_urls = {_key(start), _key(first.url)}
    seen_text: set[int] = set()
    queue: deque[str] = deque()

    def add_links(links: list[str]) -> None:
        for link in links:
            try:
                link = normalize_url(link)
            except FetchError:
                continue
            key = _key(link)
            if _site(link) != site or key in seen_urls or _NOT_PAGES.search(urlsplit(link).path):
                continue
            seen_urls.add(key)
            if robots.can_fetch(USER_AGENT, link):
                queue.append(link)

    def keep(page: Page) -> None:
        # The same content under two addresses is kept once.
        text = hash(tuple(b.text if isinstance(b, TextBlock) else str(b.rows) for b in page.blocks))
        if page.text_size >= MIN_TEXT and text not in seen_text:
            seen_text.add(text)
            pages.append(page)
            if not on_page(len(pages)):
                raise Cancelled

    keep(first)
    add_links(first.links)
    sitemap_read = False
    requests = 1
    while len(pages) < max_pages and requests < max_pages * 3 and time.monotonic() - began + delay < MAX_SECONDS:
        if not queue:
            if sitemap_read:
                break
            sitemap_read = True
            add_links(_sitemap_urls(first.url, robots))
            continue
        url = queue.popleft()
        time.sleep(delay)
        requests += 1
        try:
            page = fetch_page(url, keep_footer=not pages)
        except FetchError as e:
            if e.status == 429:  # asked to slow down: keep what we have
                log.info("Crawl of %s stopped early: rate limited", site)
                break
            continue
        if page.url != url:  # redirected: it may have left the site, or reached a page we have
            key = _key(page.url)
            if _site(page.url) != site or (key != _key(url) and key in seen_urls):
                continue
            if not robots.can_fetch(USER_AGENT, page.url):
                continue
            seen_urls.add(key)
        keep(page)
        add_links(page.links)
    return pages


# --------------------------------------------------------------------------- storage


def dump_pages(pages: list[Page]) -> bytes:
    data = [
        {
            "url": p.url,
            "title": p.title,
            "blocks": [{"kind": "table" if isinstance(b, TableBlock) else "text", **dataclasses.asdict(b)} for b in p.blocks],
        }
        for p in pages
    ]
    return json.dumps({"pages": data}, ensure_ascii=False).encode("utf-8", errors="replace")


def load_blocks(data: bytes) -> tuple[list[Block], int]:
    """Stored file -> (blocks of every page, page count)."""
    pages = json.loads(data)["pages"]
    blocks: list[Block] = []
    for p in pages:
        for b in p["blocks"]:
            kind = b.pop("kind")
            blocks.append(TableBlock(**b) if kind == "table" else TextBlock(**b))
    return blocks, len(pages)
