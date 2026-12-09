"""Ingestion: every cleaning rule in the data contract, checked on API-shaped rows.

``fixtures/api_rows.jsonl`` is hand-written in the exact shape of
``GET /api/models?expand[]=tags...`` rows so that each rule is exercised once.
``fixtures/real_rows.jsonl`` (when present) holds rows copied verbatim from the
real crawl and is checked for the same contract.
"""

import json

import pytest

from lineagelens.ingest import build_graph, parse_api_row
from lineagelens.model import Relation

from .conftest import FIXTURES


def test_parse_reads_relations_license_and_metadata():
    row = {"id": "a/child", "author": "a", "createdAt": "2024-01-01T00:00:00.000Z", "downloads": 12,
           "likes": "3", "pipeline_tag": "text-generation", "library_name": "peft",
           "tags": ["base_model:adapter:Org/Base", "base_model:Org/Base", "license:Apache-2.0", "x"]}
    p = parse_api_row(row)
    assert p.record.model_id == "a/child" and p.record.license == "apache-2.0"
    assert p.record.downloads == 12 and p.record.likes == 3 and p.record.library == "peft"
    # explicit relation beats the plain tag for the same parent
    assert p.parents == {"org/base": ("Org/Base", Relation.ADAPTER)}


def test_parse_plain_tag_is_unspecified_and_ignores_junk():
    p = parse_api_row({"id": "a/b", "tags": ["base_model:org/x", "base_model:", "base_model:bad id", 7, None]})
    assert p.parents == {"org/x": ("org/x", Relation.UNSPECIFIED)}


def test_parse_drops_self_reference_and_flags_conflict():
    p = parse_api_row({"id": "A/B", "tags": ["base_model:a/b", "base_model:finetune:o/p", "base_model:adapter:o/p"]})
    assert p.self_reference and "a/b" not in p.parents
    assert p.relation_conflict and p.parents["o/p"][1] is Relation.ADAPTER


@pytest.mark.parametrize("row", [{}, {"id": ""}, {"id": "   "}, {"id": "has space"}, {"modelId": None}])
def test_parse_rejects_rows_without_usable_id(row):
    assert parse_api_row(row) is None


def test_parse_tolerates_missing_and_bad_numbers():
    p = parse_api_row({"modelId": "legacy-id", "downloads": None, "likes": "n/a"})
    assert p.record.model_id == "legacy-id" and p.record.downloads == 0 and p.record.likes == 0
    assert p.record.author == "legacy-id"


def test_cleaning_report_counts_every_rule(api_rows):
    graph, report = build_graph(api_rows)
    r = report.as_dict()
    assert r["rows_read"] == 21
    assert r["rows_without_id"] == 1
    assert r["duplicate_rows"] == 1
    assert r["self_references"] == 1
    assert r["relation_conflicts"] == 1
    assert r["multi_license_models"] == 1
    assert r["declared_edges"] == 15
    assert r["edges_exact_match"] == 11
    assert r["edges_case_normalized"] == 1
    assert r["alias_resolved"] == 1
    assert r["alias_ambiguous"] == 1
    assert r["dangling_edges"] == 2
    assert r["placeholders"] == 2
    assert r["isolated_models"] == 3
    # every declared edge is accounted for by exactly one rule
    assert r["declared_edges"] == (r["edges_exact_match"] + r["edges_case_normalized"]
                                   + r["alias_resolved"] + r["dangling_edges"])
    assert r["models_in_graph"] == len(graph) == 18
    assert r["edges_in_graph"] == graph.num_edges == 15
    assert graph.check_invariants() == []


def test_first_listing_wins_for_duplicates(fixture_graph):
    rec = fixture_graph.record("someone/llama-chat-ft")
    assert rec.license == "apache-2.0" and rec.downloads == 300


def test_case_mismatched_parent_joins_the_listed_model(fixture_graph):
    assert fixture_graph.parents_of("x/case-ft") == {"meta-llama/llama-3.1-8b-instruct"}
    assert fixture_graph.display_id("meta-llama/llama-3.1-8b-instruct") == "meta-llama/Llama-3.1-8B-Instruct"


def test_legacy_alias_resolved_only_when_unique(fixture_graph):
    assert fixture_graph.parents_of("z/gpt2-ft") == {"openai-community/gpt2"}
    # two canonical namespaces list bert-base-uncased -> ambiguous -> kept as a placeholder
    assert fixture_graph.parents_of("w/bert-ft") == {"bert-base-uncased"}
    assert not fixture_graph.record("bert-base-uncased").listed


def test_dangling_parent_becomes_placeholder_not_a_dropped_edge(fixture_graph):
    ph = fixture_graph.record("deleted-org/gone-model")
    assert not ph.listed and ph.model_id == "Deleted-Org/gone-model"
    assert "y/orphan-ft" in fixture_graph.descendants("Deleted-Org/gone-model")


def test_isolated_models_are_not_in_graph(fixture_graph):
    assert "solo/model" not in fixture_graph
    assert "google-bert/bert-base-uncased" not in fixture_graph


def test_merge_with_plain_and_explicit_tags_keeps_merge(fixture_graph):
    assert fixture_graph.relation("meta-llama/Llama-3.1-8B-Instruct", "merger/llama-merge") is Relation.MERGE
    assert fixture_graph.parents_of("merger/llama-merge") == {
        "meta-llama/llama-3.1-8b-instruct", "someone/llama-chat-ft"}


def test_alias_pointing_back_at_child_is_dropped():
    rows = [{"id": "openai-community/gpt2", "tags": ["base_model:gpt2"]},
            {"id": "u/x", "tags": ["base_model:openai-community/gpt2"]}]
    graph, report = build_graph(rows)
    assert report.self_references == 1
    assert graph.parents_of("u/x") == {"openai-community/gpt2"} and graph.check_invariants() == []


def test_real_rows_sample_satisfies_contract():
    path = FIXTURES / "real_rows.jsonl"
    if not path.exists():
        pytest.skip("real crawl sample not present")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    graph, report = build_graph(rows)
    assert report.rows_read == len(rows) and report.rows_without_id == 0
    assert report.declared_edges == (report.edges_exact_match + report.edges_case_normalized
                                     + report.alias_resolved + report.dangling_edges)
    assert graph.check_invariants() == []
    for row in rows:
        for tag in row.get("tags", []):
            if tag.startswith("base_model:") and row["id"] in graph:
                parent = tag.split(":")[-1]
                if parent.lower() != row["id"].lower() and parent in graph:
                    assert graph.key_of(parent) in graph.parents_of(row["id"])


def test_restrict_to_families_keeps_exact_answers_inside_the_family(fixture_graph):
    from lineagelens.ingest import restrict_to_families
    sub = restrict_to_families(fixture_graph, ["meta-llama/Llama-3.1-8B"])
    assert len(sub) == 9 and sub.num_edges == 9 and sub.check_invariants() == []
    for key in sub.keys():
        assert sub.descendants(key) == fixture_graph.descendants(key)
        assert sub.ancestors(key) == fixture_graph.ancestors(key)


def test_restrict_to_families_keeps_other_parents_of_merges():
    from lineagelens.ingest import restrict_to_families
    from .conftest import make_graph
    g = make_graph([("r1", "x"), ("r2", "y"), ("x", "m"), ("y", "m"), ("r2", "z")])
    sub = restrict_to_families(g, ["r1"])
    assert set(sub.keys()) == {"r1", "x", "m", "y", "r2"}
    assert sub.parents_of("m") == {"x", "y"}
    # an ancestor kept only for context may have descendants outside the scope
    assert sub.reach("r2") == 2 and g.reach("r2") == 3


def test_build_graph_same_result_from_list_generator_and_reiterable(api_rows):
    class Reiterable:
        def __iter__(self):
            return iter(api_rows)

    g_list, r_list = build_graph(api_rows)
    g_gen, r_gen = build_graph(row for row in api_rows)
    g_re, r_re = build_graph(Reiterable())
    assert r_list == r_gen == r_re
    assert sorted(g_list.edges()) == sorted(g_gen.edges()) == sorted(g_re.edges())
    assert sorted(g_list.records(), key=lambda r: r.key) == sorted(g_re.records(), key=lambda r: r.key)
