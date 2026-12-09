"""The suite must reject plausible broken implementations, not just bless the right one.

Each contract check below is applied twice: to the real ``LineageGraph`` (must
pass) and to a mutant from ``mutants.py`` (must be caught).
"""

import pytest

from lineagelens.baseline import bfs_levels_oracle, tree_style_counts
from lineagelens.model import Relation

from . import mutants
from .conftest import make_graph, random_dag


def khop_violations(impl, graph, start, max_hops):
    """Compare an implementation of 'descendants within k hops' with a BFS oracle."""
    oracle = {k: d for k, d in bfs_levels_oracle(graph.edges(), graph.key_of(start)).items() if d <= max_hops}
    got = impl(graph, start, max_hops)
    missing = sorted(oracle.keys() - got.keys())
    extra = sorted(got.keys() - oracle.keys())
    wrong = sorted(k for k in oracle.keys() & got.keys() if oracle[k] != got[k])
    return missing + extra + wrong


def real_khop(graph, start, max_hops):
    return graph.descendants(start, max_hops=max_hops)


@pytest.fixture
def shortcut_graph():
    # 'a-long' sorts before 'x', so a DFS reaches x first through root->a-long->x
    # (depth 2) and never re-expands it from the direct edge root->x (depth 1).
    return make_graph([("root", "a-long"), ("a-long", "x"), ("root", "x"), ("x", "y"), ("y", "z")])


def test_khop_contract_passes_for_graph(shortcut_graph):
    for k in range(5):
        assert khop_violations(real_khop, shortcut_graph, "root", k) == []


def test_khop_contract_catches_depth_limited_dfs(shortcut_graph):
    # misses y (2 hops via the direct edge) and reports x at depth 2 instead of 1
    assert khop_violations(mutants.dfs_khop_with_visited, shortcut_graph, "root", 2) == ["y", "x"]
    assert khop_violations(mutants.dfs_khop_with_visited, shortcut_graph, "root", 3) == ["z", "x", "y"]


def test_khop_contract_catches_off_by_one(shortcut_graph):
    assert khop_violations(mutants.khop_off_by_one, shortcut_graph, "root", 2) != []


@pytest.mark.parametrize("seed", range(5))
def test_khop_contract_on_random_merge_dags(seed):
    g = make_graph(random_dag(60, seed))
    for k in (1, 2, 3):
        assert khop_violations(real_khop, g, "m0", k) == []


def test_distinct_reach_catches_tree_style_summing(diamond):
    assert diamond.reach("base") == 4
    # m and q are each reachable along two paths (via a and via b), so both are counted twice
    assert mutants.reach_by_summing_children(diamond, "base") == 6
    assert tree_style_counts(diamond)["base"] == 6


def test_relation_filter_contract_catches_output_filtering():
    g = make_graph([("a", "b", Relation.FINETUNE), ("b", "c", Relation.QUANTIZED)])
    assert g.descendants("a", relations=[Relation.QUANTIZED]) == {}
    assert mutants.relation_filter_on_output(g, "a", {Relation.QUANTIZED}) == {"c": 2}


def test_termination_contract_catches_missing_visited_set():
    g = make_graph([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")])
    assert g.descendants("a") == {"b": 1, "c": 2, "d": 3}
    with pytest.raises(RuntimeError):
        mutants.bfs_without_visited_set(g, "a")
