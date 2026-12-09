"""The alternative: a flat table (correct but scans) and tree-style counting (fast but wrong on merges)."""

import pytest

from lineagelens.baseline import (
    FlatLineageTable, bfs_levels_oracle, reachable_by_fixpoint, tree_style_counts,
)
from lineagelens.graph import OpCounter
from lineagelens.model import Relation

from .conftest import make_graph, random_dag


def test_flat_table_matches_graph_on_fixture(fixture_graph):
    table = FlatLineageTable.from_graph(fixture_graph)
    for key in fixture_graph.keys():
        for hops in (None, 1, 2):
            assert table.descendants(key, max_hops=hops) == fixture_graph.descendants(key, max_hops=hops)


def test_flat_table_children_and_relation_filter():
    g = make_graph([("a", "b", Relation.FINETUNE), ("a", "c", Relation.QUANTIZED), ("c", "d", Relation.QUANTIZED)])
    t = FlatLineageTable.from_graph(g)
    assert sorted(t.children_of("A")) == ["b", "c"]
    assert t.descendants("a", relations=[Relation.QUANTIZED]) == {"c": 1, "d": 2}
    with pytest.raises(ValueError):
        t.descendants("a", max_hops=-1)


def test_flat_table_scans_whole_table_every_hop():
    g = make_graph([("a", "b"), ("b", "c"), ("c", "d")], extra_nodes=["z"])
    t = FlatLineageTable.from_graph(g)
    counter = OpCounter()
    t.descendants("a", counter=counter)
    assert counter.edges_examined == len(t) * 4  # 3 productive hops + 1 hop that finds nothing


def test_tree_style_counts_exact_on_trees_wrong_on_merges():
    tree = make_graph([("r", "a"), ("r", "b"), ("a", "c"), ("a", "d")])
    counts = tree_style_counts(tree)
    assert all(counts[k] == tree.reach(k) for k in tree.keys())
    dag = make_graph([("r", "a"), ("r", "b"), ("a", "m", Relation.MERGE), ("b", "m", Relation.MERGE)])
    assert tree_style_counts(dag)["r"] == 4 and dag.reach("r") == 3


def test_tree_style_counts_skip_cycles(fixture_graph):
    counts = tree_style_counts(fixture_graph)
    assert not {"cyc/a", "cyc/b", "cyc/c"} & counts.keys()
    assert counts["meta-llama/llama-3.1-8b"] == 10 and fixture_graph.reach("meta-llama/Llama-3.1-8B") == 8


@pytest.mark.parametrize("seed", range(8))
def test_three_independent_implementations_agree_on_random_dags(seed):
    g = make_graph(random_dag(80, seed))
    table = FlatLineageTable.from_graph(g)
    edges = list(g.edges())
    for key in list(g.keys())[::7]:
        expected = reachable_by_fixpoint(edges, key)
        assert set(g.descendants(key)) == expected
        assert set(table.descendants(key)) == expected
        assert g.descendants(key) == bfs_levels_oracle(edges, key)


@pytest.mark.parametrize("seed", range(8))
def test_tree_count_equals_number_of_paths_not_number_of_models(seed):
    """Characterizes the alternative exactly: it counts derivation *paths*.

    So it equals the true reach if and only if no descendant is reachable
    along two different paths, and otherwise over-counts by the surplus paths.
    """
    g = make_graph(random_dag(80, seed))
    counts = tree_style_counts(g)
    order, _ = g.topological_order()
    for key in g.keys():
        npaths = {key: 1}
        for v in order:
            if v in npaths:
                for c in g.child_keys(v):
                    npaths[c] = npaths.get(c, 0) + npaths[v]
        del npaths[key]
        assert counts[key] == sum(npaths.values())
        assert g.reach(key) == len(npaths)
        assert (counts[key] == g.reach(key)) == all(n == 1 for n in npaths.values())
