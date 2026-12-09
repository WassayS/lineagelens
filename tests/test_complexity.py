"""Complexity budget, tested by counting work instead of timing it.

SPEC.md states: a descendant query on the graph examines only the edges leaving
the models it reaches (cost independent of the rest of the snapshot), while the
flat table examines every row once per hop (cost proportional to table size).
Operation counts are deterministic, so these tests cannot flake on a slow machine.
"""

from lineagelens.baseline import FlatLineageTable
from lineagelens.graph import OpCounter
from lineagelens.model import Relation

from .conftest import make_graph, random_dag


def family_plus_noise(noise_edges: int):
    family = random_dag(40, seed=3)
    noise = [(f"n{i}", f"n{i + 1}", Relation.FINETUNE) for i in range(noise_edges)]
    return make_graph(family + noise)


def test_graph_query_cost_is_independent_of_unrelated_data():
    costs = []
    for noise in (0, 1_000, 10_000):
        g = family_plus_noise(noise)
        counter = OpCounter()
        result = g.descendants("m0", counter=counter)
        costs.append((counter.nodes_visited, counter.edges_examined, len(result)))
    assert costs[0] == costs[1] == costs[2]


def test_graph_query_examines_exactly_the_out_edges_of_reached_models():
    g = family_plus_noise(500)
    counter = OpCounter()
    result = g.descendants("m0", counter=counter)
    reached = set(result) | {"m0"}
    assert counter.nodes_visited == len(reached)
    assert counter.edges_examined == sum(g.out_degree(k) for k in reached)


def test_flat_table_cost_grows_linearly_with_table_size():
    per_row = []
    for noise in (1_000, 10_000):
        g = family_plus_noise(noise)
        table = FlatLineageTable.from_graph(g)
        counter = OpCounter()
        table.descendants("m0", counter=counter)
        hops = max(g.descendants("m0").values()) + 1  # the last scan finds nothing new
        assert counter.edges_examined == len(table) * hops
        per_row.append(counter.edges_examined / len(table))
    assert per_row[0] == per_row[1]


def test_khop_query_cost_bounded_by_reached_set():
    g = make_graph([("root", f"c{i}") for i in range(100)] + [(f"c{i}", f"g{i}") for i in range(100)])
    counter = OpCounter()
    g.descendants("root", max_hops=1, counter=counter)
    # 1 hop: the root's 100 edges are examined; the 100 children are dequeued but not expanded
    assert counter.edges_examined == 100 and counter.nodes_visited == 101


def test_reach_all_cost_equals_closure_size_plus_out_edges():
    g = make_graph(random_dag(120, seed=11))
    counter = OpCounter()
    reach = g.reach_all(counter=counter)
    closure = sum(reach.values())
    # each BFS dequeues its start plus every node it reaches
    assert counter.nodes_visited == closure + len(reach)
