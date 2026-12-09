"""The Hub crawler, tested offline with a fake HTTP layer."""

import json

import pytest

from lineagelens.crawl import (
    CrawlError, HubClient, Response, crawl_listing, first_page_url, iter_raw_rows, parse_next_link,
)


class FakeHub:
    """Serves pages p0 -> p1 -> p2 and can inject failures."""

    def __init__(self, failures=None):
        self.pages = {
            "p0": ([{"_id": "x", "id": "a/one", "tags": []}], "p1"),
            "p1": ([{"id": "a/two", "tags": ["base_model:a/one"]}], "p2"),
            "p2": ([{"id": "a/three", "tags": []}], None),
        }
        self.failures = dict(failures or {})
        self.calls = []

    def __call__(self, url, headers):
        key = url.rsplit("/", 1)[-1] if url.startswith("https://fake/") else "p0"
        self.calls.append(key)
        if self.failures.get(key):
            self.failures[key] -= 1
            return Response(429, b"slow down", {"retry-after": "3"})
        rows, nxt = self.pages[key]
        headers = {"link": f'<https://fake/{nxt}>; rel="next"'} if nxt else {}
        return Response(200, json.dumps(rows).encode(), headers)


def make_client(fake, sleeps):
    return HubClient(opener=fake, sleep=sleeps.append, min_interval=0.0)


def test_first_page_url_requests_needed_fields():
    url = first_page_url()
    assert url.startswith("https://huggingface.co/api/models?limit=1000")
    assert "expand%5B%5D=tags" in url and "expand%5B%5D=createdAt" in url


@pytest.mark.parametrize("header,expected", [
    ('<https://huggingface.co/api/models?cursor=abc>; rel="next"', "https://huggingface.co/api/models?cursor=abc"),
    ("<https://x/y>; rel=next", "https://x/y"),
    ('<https://x/prev>; rel="prev"', None),
    (None, None),
])
def test_parse_next_link(header, expected):
    assert parse_next_link(header) == expected


def test_crawl_follows_links_and_strips_internal_ids(tmp_path):
    sleeps = []
    state = crawl_listing(tmp_path, client=make_client(FakeHub(), sleeps), log=lambda *_: None)
    assert state["pages"] == 3 and state["rows"] == 3 and state["finished_at"]
    rows = list(iter_raw_rows(tmp_path))
    assert [r["id"] for r in rows] == ["a/one", "a/two", "a/three"]
    assert "_id" not in rows[0]


def test_crawl_resumes_from_saved_cursor(tmp_path):
    fake = FakeHub()
    crawl_listing(tmp_path, client=make_client(fake, []), max_pages=1, log=lambda *_: None)
    assert fake.calls == ["p0"]
    state = crawl_listing(tmp_path, client=make_client(fake, []), log=lambda *_: None)
    assert fake.calls == ["p0", "p1", "p2"] and state["pages"] == 3
    again = crawl_listing(tmp_path, client=make_client(fake, []), log=lambda *_: None)
    assert fake.calls == ["p0", "p1", "p2"] and again["finished_at"]  # nothing re-fetched


def test_rate_limit_is_retried_with_retry_after(tmp_path):
    sleeps = []
    fake = FakeHub(failures={"p1": 2})
    crawl_listing(tmp_path, client=make_client(fake, sleeps), log=lambda *_: None)
    assert fake.calls == ["p0", "p1", "p1", "p1", "p2"]
    assert sleeps.count(3.0) == 2


def test_persistent_failure_raises():
    client = HubClient(opener=lambda u, h: Response(503, b"", {}), sleep=lambda s: None,
                       min_interval=0.0, max_retries=2)
    with pytest.raises(CrawlError, match="503"):
        client.get_page("https://fake/p0")


def test_client_error_is_not_retried():
    calls = []

    def opener(url, headers):
        calls.append(url)
        return Response(404, b"not found", {})

    with pytest.raises(CrawlError, match="404"):
        HubClient(opener=opener, sleep=lambda s: None, min_interval=0.0).get_page("https://fake/p0")
    assert len(calls) == 1


def test_requests_are_spaced_by_min_interval():
    now = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    client = HubClient(opener=FakeHub(), sleep=sleep, clock=lambda: now[0], min_interval=0.6)
    client.get_page(first_page_url())
    client.get_page("https://fake/p1")
    assert sleeps == [pytest.approx(0.6)]


def test_token_sent_as_bearer_header():
    seen = {}

    def opener(url, headers):
        seen.update(headers)
        return Response(200, b"[]", {})

    HubClient(token="hf_test", opener=opener, sleep=lambda s: None, min_interval=0.0).get_page("u")
    assert seen["Authorization"] == "Bearer hf_test"


def test_crawl_then_build_snapshot_end_to_end(tmp_path, api_rows, monkeypatch):
    """fetch -> build_snapshot -> load, offline: the full data pipeline on API-shaped pages."""
    import importlib.util
    import sys
    from pathlib import Path

    from lineagelens.crawl import RawRows
    from lineagelens.snapshot import load_snapshot

    pages = {f"p{i}": (api_rows[i * 7:(i + 1) * 7], f"p{i + 1}" if (i + 1) * 7 < len(api_rows) else None)
             for i in range((len(api_rows) + 6) // 7)}
    fake = FakeHub()
    fake.pages = pages
    raw = tmp_path / "raw"
    crawl_listing(raw, client=make_client(fake, []), log=lambda *_: None)
    assert sum(1 for _ in RawRows(raw)) == sum(1 for _ in RawRows(raw)) == len(api_rows)

    script = Path(__file__).resolve().parent.parent / "scripts" / "build_snapshot.py"
    spec = importlib.util.spec_from_file_location("build_snapshot", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out, sample = tmp_path / "snap", tmp_path / "sample.jsonl"
    monkeypatch.setattr(sys, "argv", ["build_snapshot.py", "--raw", str(raw), "--out", str(out),
                                      "--sample-out", str(sample)])
    assert module.main() == 0
    graph, meta = load_snapshot(out)
    assert meta["cleaning_report"]["rows_read"] == len(api_rows)
    assert meta["source"]["pages"] == len(pages) and meta["source"]["crawl_finished"]
    assert graph.num_edges == 15 and graph.check_invariants() == []
    assert sample.exists() and sample.read_text().count("\n") == sum(
        1 for r in api_rows if any(str(t).startswith("base_model:") for t in r.get("tags", [])))
