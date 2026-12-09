"""Smoke-test the Streamlit app headlessly with Streamlit's AppTest harness."""

from pathlib import Path

import pytest

from lineagelens.snapshot import write_snapshot

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")


@pytest.fixture
def app(fixture_graph, tmp_path, monkeypatch):
    write_snapshot(fixture_graph, tmp_path, {"description": "fixture", "scope": "tests",
                                             "cleaning_report": {"dangling_edges": 2}})
    monkeypatch.setenv("LINEAGELENS_SNAPSHOT", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_app_renders_every_tab_without_errors(app):
    assert not app.exception
    assert [t.label for t in app.tabs] == ["Overview", "Model explorer", "Descendants (BFS)",
                                          "Reach leaderboard", "License drift", "Relate two models", "Data quality"]
    labels = {m.label: m.value for m in app.metric}
    assert labels["Lineage edges"] == "15"
    assert labels["Cycles in metadata"] == "1"


def test_descendants_view_counts_merge_once(app):
    app.text_input(key="desc_q").set_value("meta-llama/llama-3.1-8b").run()
    app.selectbox(key="desc_sel").set_value("meta-llama/llama-3.1-8b").run()
    app.checkbox[0].check().run()  # "Any depth"
    assert not app.exception
    values = {m.label: m.value for m in app.metric}
    assert values["Distinct models at any depth"] == "8"


def test_relate_view_finds_common_ancestor(app):
    app.text_input(key="rel_a_q").set_value("x/case-ft").run()
    app.text_input(key="rel_b_q").set_value("merger/llama-merge-gguf").run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "Nearest common ancestor:** `meta-llama/Llama-3.1-8B-Instruct`" in text
