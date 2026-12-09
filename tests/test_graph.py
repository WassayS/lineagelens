"""LineageGraph: construction invariants and the traversal contracts in SPEC.md."""

import pytest

from lineagelens.graph import LineageGraph, UnknownModelError
from lineagelens.model import ModelRecord, Relation

from .conftest import make_graph


# ------------------------------------------------------------ construction
def test_add_edge_requires_both_endpoints_and_rejects_self_loops():
    g = LineageGraph()
    g.add_model(ModelRecord("a/x"))
    with pytest.raises(UnknownModelError):
        g.add_edge("a/x", "b/y")
    with pytest.raises(ValueError):
        g.add_edge("a/x", "A/X")


def test_duplicate_edge_keeps_highest_priority_relation_regardless_of_order():
    g1 = make_graph([("p", "c", Relation.FINETUNE)])
    g1.add_edge("p", "c", Relation.MERGE)
    g2 = make_graph([("p", "c", Relation.MERGE)])
    g2.add_edge("p", "c", Relation.FINETUNE)
    assert g1.relation("p", "c") is g2.relation("p", "c") is Relation.MERGE
    assert g1.num_edges == g2.num_edges == 1


def test_listed_record_replaces_placeholder_but_not_vice_versa():
    g = LineageGraph()
    g.add_model(ModelRecord.placeholder("Org/M"))
    g.add_model(ModelRecord("org/m", license="mit"))
    assert g.record("ORG/M").listed and g.record("org/m").license == "mit"
    g.add_model(ModelRecord.placeholder("org/m"))
    assert g.record("org/m").listed


def test_invariants_hold_and_detect_corruption(diamond):
    assert diamond.check_invariants() == []
    diamond._parents["m"].discard("a")  # simulate a broken mirror
    assert any(p.startswith("I1") for p in diamond.check_invariants())


def test_lookup_is_case_insensitive_and_unknown_ids_raise(fixture_graph):
    assert "META-LLAMA/llama-3.1-8b" in fixture_graph
    with pytest.raises(UnknownModelError) as err:
        fixture_graph.descendants("nobody/nothing")
    assert "nobody/nothing" in str(err.value)


# --------------------------------------------------------------- descendants
def test_merge_child_is_counted_once_at_shortest_distance(diamond):
    assert diamond.descendants("base") == {"a": 1, "b": 1, "m": 2, "q": 3}
    assert diamond.reach("base") == 4


def test_khop_includes_exactly_k_and_excludes_k_plus_1():
    chain = make_graph([("n0", "n1"), ("n1", "n2"), ("n2", "n3"), ("n3", "n4")])
    for k in range(5):
        assert set(chain.descendants("n0", max_hops=k)) == {f"n{i}" for i in range(1, k + 1)}
    assert chain.descendants("n0", max_hops=0) == {}
    with pytest.raises(ValueError):
        chain.descendants("n0", max_hops=-1)


def test_khop_uses_shortest_distance_when_a_long_path_is_seen_first():
    # root -> a-long -> x (long) and root -> x (short); x -> y.
    # Within 2 hops the answer must contain y (via the short path) and x at distance 1.
    g = make_graph([("root", "a-long"), ("a-long", "x"), ("root", "x"), ("x", "y")])
    assert g.descendants("root", max_hops=2) == {"a-long": 1, "x": 1, "y": 2}


def test_relation_filter_restricts_traversed_edges_not_output():
    g = make_graph([("a", "b", Relation.FINETUNE), ("b", "c", Relation.QUANTIZED),
                    ("a", "d", Relation.QUANTIZED), ("d", "e", Relation.QUANTIZED)])
    assert g.descendants("a", relations=[Relation.QUANTIZED]) == {"d": 1, "e": 2}
    assert g.descendants("a", relations=[Relation.FINETUNE, Relation.QUANTIZED]) == {
        "b": 1, "d": 1, "c": 2, "e": 2}


def test_leaf_and_placeholder_queries(fixture_graph):
    assert fixture_graph.descendants("merger/llama-merge-GGUF") == {}
    assert fixture_graph.reach("Deleted-Org/gone-model") == 1


def test_fixture_family_reach_counts_merges_once(fixture_graph):
    desc = fixture_graph.descendants("meta-llama/Llama-3.1-8B")
    assert len(desc) == 8
    assert desc["merger/llama-merge"] == 2 and desc["merger/llama-merge-gguf"] == 3


# ----------------------------------------------------------------- ancestors
def test_ancestors_and_roots_with_merge_of_two_families():
    g = make_graph([("r1", "x"), ("r2", "y"), ("x", "m", Relation.MERGE), ("y", "m", Relation.MERGE)])
    assert g.ancestors("m") == {"x": 1, "y": 1, "r1": 2, "r2": 2}
    assert g.roots_of("m") == {"r1", "r2"}
    assert g.roots_of("r1") == {"r1"}


def test_roots_of_pure_cycle_is_empty(fixture_graph):
    assert fixture_graph.roots_of("cyc/c") == set()


def test_lineage_path_is_shortest():
    g = make_graph([("r", "a"), ("a", "b"), ("b", "t"), ("r", "t")])
    assert g.lineage_path("r", "t") == ["r", "t"]
    assert g.lineage_path("a", "t") == ["a", "b", "t"]
    assert g.lineage_path("t", "r") is None
    assert g.lineage_path("a", "a") == ["a"]


def test_common_ancestors_nearest_and_ties():
    g = make_graph([("root", "a"), ("root", "b"), ("a", "a1"), ("a", "a2"), ("b", "b1")])
    [ca] = g.common_ancestors("a1", "a2")
    assert (ca.key, ca.hops_from_a, ca.hops_from_b) == ("a", 1, 1)
    [ca] = g.common_ancestors("a1", "b1")
    assert ca.key == "root" and ca.total_hops == 4
    [ca] = g.common_ancestors("a", "a1")  # a model is its own ancestor
    assert (ca.key, ca.hops_from_a, ca.hops_from_b) == ("a", 0, 1)
    tie = make_graph([("p", "m"), ("q", "m"), ("p", "n"), ("q", "n")])
    assert [c.key for c in tie.common_ancestors("m", "n")] == ["p", "q"]
    assert make_graph([("x", "y")], extra_nodes=["z"]).common_ancestors("y", "z") == []


# --------------------------------------------------------------- whole graph
def test_cycles_found_and_traversals_terminate(fixture_graph):
    assert fixture_graph.cycles() == [["cyc/a", "cyc/b"]]
    assert fixture_graph.descendants("cyc/a") == {"cyc/b": 1, "cyc/c": 2}  # never itself
    order, blocked = fixture_graph.topological_order()
    assert blocked == {"cyc/a", "cyc/b", "cyc/c"}
    assert len(order) + len(blocked) == len(fixture_graph)


def test_topological_order_respects_every_edge(diamond):
    order, blocked = diamond.topological_order()
    position = {k: i for i, k in enumerate(order)}
    assert not blocked
    assert all(position[p] < position[c] for p, c, _ in diamond.edges())


def test_tarjan_finds_separate_and_nested_cycles():
    g = make_graph([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("d", "e"), ("e", "d"), ("e", "f")])
    assert g.cycles() == [["a", "b", "c"], ["d", "e"]]
    assert make_graph([("a", "b"), ("b", "c")]).cycles() == []


def test_cycle_detection_survives_deep_chains():
    n = 20_000  # deeper than Python's default recursion limit
    g = make_graph([(f"n{i}", f"n{i + 1}") for i in range(n)] + [(f"n{n}", "n0")])
    [component] = g.cycles()
    assert len(component) == n + 1


def test_generations_and_longest_chain(diamond):
    assert diamond.generations() == {"base": 0, "a": 1, "b": 1, "m": 2, "q": 3}
    assert diamond.longest_chain() in (["base", "a", "m", "q"], ["base", "b", "m", "q"])


def test_node_kind_prefers_merge_over_other_relations():
    g = make_graph([("p", "c", Relation.FINETUNE), ("q", "c", Relation.MERGE)])
    assert g.node_kind("c") is Relation.MERGE and g.node_kind("p") is None


def test_search_ranks_exact_then_downloads():
    g = LineageGraph()
    for mid, dl in [("org/llama", 5), ("x/llama-ft", 50), ("y/llama-big", 500), ("z/other", 1)]:
        g.add_model(ModelRecord(mid, downloads=dl))
    assert g.search("LLAMA") == ["y/llama-big", "x/llama-ft", "org/llama"]
    assert g.search("org/llama")[0] == "org/llama"
    assert g.search("  ") == []


def test_induced_edges(diamond):
    assert sorted((p, c) for p, c, _ in diamond.induced_edges(["base", "a", "m"])) == [("a", "m"), ("base", "a")]
