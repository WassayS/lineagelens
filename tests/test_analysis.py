"""Analyses built on the graph: leaderboard, double counting, license drift, summaries."""

import pytest

from lineagelens import analysis
from lineagelens.baseline import tree_style_counts
from lineagelens.model import LicenseFamily

from .conftest import make_graph


def test_leaderboard_ranks_by_distinct_reach_and_reports_overcount(fixture_graph):
    rows = analysis.leaderboard(fixture_graph, top=3)
    assert [r.model_id for r in rows] == [
        "meta-llama/Llama-3.1-8B", "meta-llama/Llama-3.1-8B-Instruct", "cyc/a"]
    top = rows[0]
    assert (top.distinct_reach, top.tree_count, top.count_error, top.direct_children) == (8, 10, 2, 3)
    assert rows[2].tree_count is None and rows[2].count_error is None  # cyclic metadata: no tree count


def test_leaderboard_excludes_placeholders_and_can_restrict_to_roots(fixture_graph):
    everything = analysis.leaderboard(fixture_graph, top=100)
    assert all(fixture_graph.record(r.key).listed for r in everything)
    roots = analysis.leaderboard(fixture_graph, top=100, roots_only=True)
    assert {r.model_id for r in roots} == {"meta-llama/Llama-3.1-8B", "openai-community/gpt2"}


def test_inflation_summary(fixture_graph):
    s = analysis.inflation_summary(fixture_graph.reach_all(), tree_style_counts(fixture_graph), worst=5)
    # The base and the instruct model each reach the merge (and its GGUF) along two paths;
    # the chat fine-tune reaches them along one path only, so it is not inflated.
    assert (s.overcounted, s.undercounted) == (2, 0)
    assert s.worst_over[0][0] == "meta-llama/llama-3.1-8b"
    assert s.total_tree - s.total_true == 2 + 2
    assert 0 < s.share_wrong < 1


def test_tree_count_undercounts_when_a_child_sits_below_a_cycle():
    # r -> a -> x -> d, and x also has a parent y that is in a cycle y <-> z.
    # a can be ordered, x cannot, so the tree-style pass treats x as a leaf.
    g = make_graph([("r", "a"), ("a", "x"), ("x", "d"), ("y", "x"), ("y", "z"), ("z", "y")])
    tree = tree_style_counts(g)
    assert g.reach("a") == 2 and tree["a"] == 1
    s = analysis.inflation_summary(g.reach_all(), tree)
    assert s.undercounted == 2 and s.worst_under[0][0] in {"a", "r"}


@pytest.mark.parametrize("root,child,expected", [
    ("llama3.1", None, "no_license"),
    ("llama3.1", "llama3.1", "same_license"),
    ("llama3.1", "apache-2.0", "permissive_from_restricted"),
    ("cc-by-nc-4.0", "mit", "permissive_from_restricted"),
    ("apache-2.0", "mit", "other_different"),          # permissive -> permissive is not drift
    ("llama3.1", "llama3", "other_different"),
    ("llama3.1", "other", "other_different"),
    (None, "mit", "other_different"),
])
def test_classify_against_root(root, child, expected):
    assert analysis.classify_against_root(root, child) == expected


def test_license_drift_on_fixture_family(fixture_graph):
    rows = {r.root: r for r in analysis.license_drift(fixture_graph)}
    llama = rows["meta-llama/llama-3.1-8b"]
    assert llama.root_family is LicenseFamily.VENDOR
    assert (llama.descendants, llama.same_license, llama.permissive_from_restricted,
            llama.no_license, llama.other_different) == (8, 5, 2, 1, 0)
    assert llama.permissive_share_of_declared == pytest.approx(2 / 7)
    assert "deleted-org/gone-model" not in rows  # placeholders are not roots for license analysis


def test_license_drift_counts_cross_family_merges_under_each_root():
    g = make_graph([("r1", "m"), ("r2", "m")], licenses={"r1": "gemma", "r2": "apache-2.0", "m": "mit"})
    rows = {r.root: r for r in analysis.license_drift(g)}
    assert rows["r1"].permissive_from_restricted == 1
    assert rows["r2"].other_different == 1


def test_license_findings_for_model(fixture_graph):
    [(root, lic, finding)] = analysis.license_findings_for(fixture_graph, "someone/llama-chat-ft")
    assert (root, lic, finding) == ("meta-llama/Llama-3.1-8B", "llama3.1", "permissive_from_restricted")


def test_summary_and_placeholders(fixture_graph):
    s = analysis.summarize(fixture_graph)
    assert (s.listed_models, s.placeholders, s.edges) == (16, 2, 15)
    assert s.cycles == 1 and s.nodes_blocked_by_cycles == 3
    assert s.merge_children == 1
    assert s.relations["merge"] == 2 and sum(s.relations.values()) == 15
    # Llama-3.1-8B -> Instruct -> chat fine-tune -> merge -> merge GGUF
    assert s.longest_chain == ["meta-llama/llama-3.1-8b", "meta-llama/llama-3.1-8b-instruct",
                               "someone/llama-chat-ft", "merger/llama-merge", "merger/llama-merge-gguf"]
    assert analysis.top_placeholders(fixture_graph) == [("Deleted-Org/gone-model", 1), ("bert-base-uncased", 1)]


def test_cone_composition(fixture_graph):
    kinds = analysis.cone_composition(fixture_graph, "meta-llama/Llama-3.1-8B")
    assert sum(kinds.values()) == 8 and kinds["merge"] == 1 and kinds["quantized"] == 2
