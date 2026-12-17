"""Safe HTTP GET for user-supplied URLs.

The server must never be usable as a door into private networks (SSRF: localhost, the VPC,
the cloud metadata service). So for every hop, redirects included, we resolve the host, require all
its addresses to be public, and connect to the address we checked (no second DNS lookup that
could answer differently). No cookies or credentials are ever sent.
"""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import threading
import zlib
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from .blocks import ParseError

USER_AGENT = "ChatWithDocsBot/1.0"
ALLOWED_PORTS = {80, 443}
SOCKET_TIMEOUT = 10
TOTAL_TIMEOUT = 30  # whole request, so a server that drips bytes cannot hold a worker
MAX_REDIRECTS = 5
MAX_BYTES = 5 * 1024 * 1024
MAX_URL = 1500

_TRACKING = re.compile(r"^(utm_\w+|gclid|fbclid)(=|$)", re.I)
_PATH_SAFE = "/%:@!$&'()*+,;=~-._"
# IPv6 ranges that embed an IPv4 address and could smuggle a private one past the check.
_TRANSLATED = [ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2002::/16")]


class FetchError(ParseError):
    """A page we could not download. The message is shown to the user."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class Fetched:
    url: str  # after redirects
    content_type: str
    charset: str | None
    body: bytes


def normalize_url(raw: str) -> str:
    """Canonical http(s) URL: lowercase host, no fragment, no tracking parameters. Raises FetchError."""
    raw = raw.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        p = urlsplit(raw)
        host, port = (p.hostname or "").rstrip("."), p.port
        if ":" not in host:
            host = host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError) as e:
        raise FetchError("This is not a valid web address.") from e
    if p.scheme not in ("http", "https"):
        raise FetchError("Only http:// and https:// addresses are supported.")
    if p.username is not None or p.password is not None:
        raise FetchError("Web addresses with a username or password are not supported.")
    if not re.fullmatch(r"[a-z0-9._-]+\.[a-z0-9-]+|[0-9a-f:.]*:[0-9a-f:.]*", host):
        raise FetchError("This is not a valid web address.")
    default_port = 443 if p.scheme == "https" else 80
    if (port or default_port) not in ALLOWED_PORTS:
        raise FetchError("Only the standard web ports (80 and 443) are supported.")
    netloc = f"[{host}]" if ":" in host else host
    if port and port != default_port:
        netloc += f":{port}"
    query = "&".join(q for q in p.query.split("&") if q and not _TRACKING.match(q))
    url = urlunsplit((p.scheme, netloc, quote(p.path or "/", safe=_PATH_SAFE), quote(query, safe=_PATH_SAFE + "?"), ""))
    if len(url) > MAX_URL:
        raise FetchError("This web address is too long.")
    return url


def is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    addr = getattr(addr, "ipv4_mapped", None) or addr
    if addr.version == 6 and any(addr in net for net in _TRANSLATED):
        return False
    return addr.is_global and not addr.is_multicast


def _resolve(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise FetchError(f"Could not find the website “{host}”. Check the address.") from e
    ips = list(dict.fromkeys(str(i[4][0]) for i in infos))
    if not ips or not all(is_public_ip(ip) for ip in ips):
        raise FetchError("This address points to a private network, which is not allowed.")
    return sorted(ips, key=lambda ip: ":" in ip)  # IPv4 first: many servers have no IPv6 route


def _connect(host: str, port: int, https: bool) -> socket.socket:
    error: OSError | None = None
    for ip in _resolve(host, port)[:3]:
        sock = None
        try:
            sock = socket.create_connection((ip, port), timeout=SOCKET_TIMEOUT)
            return ssl.create_default_context().wrap_socket(sock, server_hostname=host) if https else sock
        except OSError as e:  # includes ssl.SSLError
            if sock is not None:
                sock.close()
            error = e
    if isinstance(error, ssl.SSLCertVerificationError):
        raise FetchError(f"The website “{host}” has an invalid security certificate.") from error
    raise FetchError(f"Could not connect to “{host}”.") from error


def _decompress(data: bytes, limit: int) -> bytes:
    """gzip/zlib with a cap on the output, so a tiny response cannot expand to gigabytes."""
    out = zlib.decompressobj(47).decompress(data, limit + 1)  # 47: detect the header
    if len(out) > limit:
        raise FetchError("This page is too large.")
    return out


def _get_once(url: str, max_bytes: int) -> tuple[int, http.client.HTTPMessage, bytes]:
    p = urlsplit(url)
    host, https = p.hostname or "", p.scheme == "https"
    port = p.port or (443 if https else 80)
    sock = _connect(host, port, https)
    conn = (http.client.HTTPSConnection if https else http.client.HTTPConnection)(host, port)
    conn.sock = sock  # already connected to the checked address
    expired = threading.Event()

    def expire():
        expired.set()
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    timer = threading.Timer(TOTAL_TIMEOUT, expire)
    timer.daemon = True
    timer.start()
    try:
        conn.request(
            "GET",
            p.path + (f"?{p.query}" if p.query else ""),
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8,*/*;q=0.5",
                "Accept-Language": "en,*;q=0.5",
                "Accept-Encoding": "gzip",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        body = resp.read(max_bytes + 1) if resp.status == 200 else b""
        if expired.is_set():
            raise FetchError(f"“{host}” took too long to respond.")
        if len(body) > max_bytes:
            raise FetchError("This page is too large.")
        if resp.headers.get("Content-Encoding", "").lower() in ("gzip", "x-gzip", "deflate"):
            body = _decompress(body, max_bytes)
        return resp.status, resp.headers, body
    except FetchError:
        raise
    except (OSError, http.client.HTTPException, zlib.error, ValueError) as e:
        if expired.is_set() or isinstance(e, TimeoutError):
            raise FetchError(f"“{host}” took too long to respond.") from e
        raise FetchError(f"Could not read the page from “{host}”.") from e
    finally:
        timer.cancel()
        conn.close()
        sock.close()


def fetch(url: str, max_bytes: int = MAX_BYTES) -> Fetched:
    """GET a URL, following redirects. Raises FetchError for anything but a 200."""
    for _ in range(MAX_REDIRECTS + 1):
        url = normalize_url(url)
        status, headers, body = _get_once(url, max_bytes)
        location = headers.get("Location")
        if status in (301, 302, 303, 307, 308) and location:
            try:
                url = urljoin(url, location)
            except ValueError as e:
                raise FetchError("The page redirects to an invalid address.") from e
            continue
        if status == 200:
            return Fetched(url, headers.get_content_type(), headers.get_content_charset(), body)
        if status in (401, 403):
            raise FetchError(f"The website refused access (HTTP {status}). It may need a login or block bots.", status)
        if status in (404, 410):
            raise FetchError(f"Page not found (HTTP {status}).", status)
        raise FetchError(f"The website returned an error (HTTP {status}).", status)
    raise FetchError("The page redirects too many times.")
