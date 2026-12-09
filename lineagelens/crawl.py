"""Download the public model listing of the Hugging Face Hub.

``GET https://huggingface.co/api/models`` returns at most 1000 models per page
and a ``Link: <...>; rel="next"`` header pointing at the next page. The crawler
follows those links and writes every page to ``<out>/pages/page_NNNNN.jsonl.gz``.

* Resumable: the next-page URL is saved after each page; re-running continues.
* Polite: it waits after HTTP 429/5xx (honouring ``Retry-After``), and spaces
  requests so a run stays under the Hub's documented anonymous budget of
  500 API calls per 5 minutes (one call every 0.6 s by default).
* Optional token: set ``HF_TOKEN`` to use a (free) account's higher budget.
* No third-party dependencies: it uses ``urllib`` so it runs anywhere Python does.

The HTTP layer is injectable (``opener``) so the pagination and retry logic is
tested offline in ``tests/test_crawl.py``.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import urlencode

API_URL = "https://huggingface.co/api/models"
EXPAND_FIELDS = ("author", "createdAt", "downloads", "likes", "pipeline_tag", "library_name", "tags")
USER_AGENT = "lineagelens/1.0 (SI 507 course project; model lineage research)"

_LINK_NEXT = re.compile(r'<([^>]+)>\s*;\s*rel="?next"?')


def first_page_url(page_size: int = 1000) -> str:
    """URL of the first listing page with the fields LineageLens needs."""
    params = [("limit", str(page_size))] + [("expand[]", f) for f in EXPAND_FIELDS]
    return f"{API_URL}?{urlencode(params)}"


def parse_next_link(link_header: str | None) -> str | None:
    """Extract the rel="next" URL from an HTTP Link header, if any."""
    if not link_header:
        return None
    match = _LINK_NEXT.search(link_header)
    return match.group(1) if match else None


@dataclass
class Response:
    status: int
    body: bytes
    headers: dict[str, str]


Opener = Callable[[str, dict[str, str]], Response]


_SSL_CONTEXT: ssl.SSLContext | None = None


def ssl_context() -> ssl.SSLContext:
    """TLS settings: $SSL_CERT_FILE if set, else certifi's bundle if installed, else the system's.

    The certifi fallback matters on macOS, where a python.org build of Python
    has no CA certificates until "Install Certificates.command" is run.
    """
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        cafile = os.environ.get("SSL_CERT_FILE")
        if not cafile:
            try:
                import certifi
                cafile = certifi.where()
            except ImportError:
                cafile = None
        _SSL_CONTEXT = ssl.create_default_context(cafile=cafile)
    return _SSL_CONTEXT


def urllib_opener(url: str, headers: dict[str, str]) -> Response:
    """Default HTTP GET using the standard library (respects HTTPS_PROXY)."""
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120, context=ssl_context()) as resp:
            return Response(resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()})
    except urllib.error.HTTPError as err:
        body = err.read() if hasattr(err, "read") else b""
        return Response(err.code, body, {k.lower(): v for k, v in (err.headers or {}).items()})


class CrawlError(Exception):
    """The Hub kept failing for one page after every retry."""


class HubClient:
    """Minimal paginating client for the Hub listing endpoint."""

    def __init__(
        self,
        token: str | None = None,
        opener: Opener = urllib_opener,
        sleep: Callable[[float], None] = time.sleep,
        min_interval: float = 0.6,
        max_retries: int = 8,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.opener = opener
        self.sleep = sleep
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.clock = clock
        self._last_request = -1e18
        self.requests_made = 0

    def _wait_turn(self) -> None:
        gap = self.clock() - self._last_request
        if gap < self.min_interval:
            self.sleep(self.min_interval - gap)
        self._last_request = self.clock()

    def get_page(self, url: str) -> tuple[list[dict], str | None]:
        """Fetch one page; returns (rows, next_url). Retries 429/5xx with backoff."""
        for attempt in range(self.max_retries + 1):
            self._wait_turn()
            self.requests_made += 1
            try:
                resp = self.opener(url, self.headers)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
                if attempt == self.max_retries:
                    raise CrawlError(f"network error on {url}: {err}") from err
                self.sleep(min(300.0, 5.0 * 2 ** attempt))
                continue
            if resp.status == 200:
                rows = json.loads(resp.body.decode("utf-8"))
                if not isinstance(rows, list):
                    raise CrawlError(f"unexpected payload (not a list) from {url}")
                return rows, parse_next_link(resp.headers.get("link"))
            if resp.status == 429 or resp.status >= 500:
                retry_after = resp.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.isdigit() else min(300.0, 10.0 * 2 ** attempt)
                if attempt == self.max_retries:
                    raise CrawlError(f"HTTP {resp.status} after {attempt + 1} tries: {url}")
                self.sleep(delay)
                continue
            raise CrawlError(f"HTTP {resp.status} from {url}: {resp.body[:200]!r}")
        raise CrawlError(f"gave up on {url}")  # pragma: no cover - loop always returns or raises


def crawl_listing(
    out_dir: str | Path,
    client: HubClient | None = None,
    max_pages: int | None = None,
    page_size: int = 1000,
    log: Callable[[str], None] = print,
) -> dict[str, object]:
    """Crawl (or resume crawling) the full listing into ``out_dir``. Returns a status dict."""
    out = Path(out_dir)
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    cursor_file = out / "next_url.txt"
    state_file = out / "crawl_state.json"
    client = client or HubClient(token=os.environ.get("HF_TOKEN"))

    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if state.get("finished_at"):
        log(f"crawl already finished at {state['finished_at']}; delete {out} to re-crawl")
        return state
    state.setdefault("started_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    state.setdefault("source", API_URL)
    state.setdefault("expand", list(EXPAND_FIELDS))
    url = cursor_file.read_text().strip() if cursor_file.exists() else first_page_url(page_size)
    page_no = len(list(pages_dir.glob("page_*.jsonl.gz")))
    rows_total = int(state.get("rows", 0))
    fetched = 0
    while url and (max_pages is None or fetched < max_pages):
        rows, next_url = client.get_page(url)
        tmp = pages_dir / f"page_{page_no:05d}.jsonl.gz.tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            for row in rows:
                row.pop("_id", None)
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        tmp.replace(pages_dir / f"page_{page_no:05d}.jsonl.gz")
        cursor_file.write_text(next_url or "")
        page_no += 1
        fetched += 1
        rows_total += len(rows)
        state.update(pages=page_no, rows=rows_total)
        state_file.write_text(json.dumps(state, indent=2))
        if page_no % 50 == 0:
            log(f"{time.strftime('%H:%M:%S')} pages={page_no} rows={rows_total}")
        url = next_url
    if not url:
        state["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        state_file.write_text(json.dumps(state, indent=2))
        log(f"crawl finished: {page_no} pages, {rows_total} rows")
    else:
        log(f"stopped after {fetched} pages this run ({page_no} total); run again to resume")
    return state


def iter_raw_rows(raw_dir: str | Path) -> Iterator[dict]:
    """Yield every row of a crawl directory, page by page, in page order."""
    for path in sorted((Path(raw_dir) / "pages").glob("page_*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)


class RawRows:
    """Re-iterable view of a crawl directory: every iteration re-reads the pages from disk.

    Lets ``ingest.build_graph`` make two passes over millions of rows without
    holding them all in memory.
    """

    def __init__(self, raw_dir: str | Path) -> None:
        self.raw_dir = Path(raw_dir)

    def __iter__(self) -> Iterator[dict]:
        return iter_raw_rows(self.raw_dir)
