"""The falsification line from SPEC.md, checked on the committed real snapshot.

SPEC.md, section 4:
    If, for any model in the committed snapshot, ``LineageGraph.descendants(m, k)``
    returns a different set of models or different hop distances than an
    independent breadth-first search over the raw edges file, the lineage
    contract is broken.

The oracle below reads ``edges.csv.gz`` with the csv module and runs its own
BFS; it shares no code with ``LineageGraph`` or ``load_snapshot``. Models are
checked exhaustively at k = 1 and on a fixed random sample (plus the largest
families and every merge parent in the sample) at k = 2, 3 and unbounded.
"""

from __future__ import annotations

import csv
import gzip
import io
import random
from collections import deque

import pytest

from lineagelens.baseline import tree_style_counts
from lineagelens.snapshot import load_snapshot

from .conftest import SNAPSHOT_DIR

pytestmark = pytest.mark.skipif(not (SNAPSHOT_DIR / "meta.json").exists(),
                                reason="committed snapshot not present")


@pytest.fixture(scope="module")
def snapshot():
    graph, meta = load_snapshot(SNAPSHOT_DIR)
    return graph, meta


@pytest.fixture(scope="module")
def oracle_adjacency():
    """child lists built straight from edges.csv.gz, independent of the package."""
    adjacency: dict[str, list[str]] = {}
    with gzip.open(SNAPSHOT_DIR / "edges.csv.gz", "rb") as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8")):
            adjacency.setdefault(row["parent_id"].lower(), []).append(row["child_id"].lower())
    return adjacency


def oracle_bfs(adjacency, start, max_hops=None):
    dist = {start: 0}
    queue = deque([start])
    while queue:
        v = queue.popleft()
        if max_hops is not None and dist[v] == max_hops:
            continue
        for w in adjacency.get(v, ()):
            if w not in dist:
                dist[w] = dist[v] + 1
                queue.append(w)
    del dist[start]
    return dist


def test_snapshot_invariants_hold(snapshot):
    graph, meta = snapshot
    assert graph.check_invariants() == []
    assert meta["counts"] == {"models": len(graph), "edges": graph.num_edges}


def test_one_hop_matches_oracle_for_every_model(snapshot, oracle_adjacency):
    graph, _ = snapshot
    for key in graph.internal_keys():
        assert graph.descendants(key, max_hops=1) == oracle_bfs(oracle_adjacency, key, 1), key


def test_k_hop_and_full_descendants_match_oracle_on_sample(snapshot, oracle_adjacency):
    graph, _ = snapshot
    internal = sorted(graph.internal_keys())
    rng = random.Random(507)
    sample = set(rng.sample(internal, min(300, len(internal))))
    reach = graph.reach_all()
    sample |= set(sorted(reach, key=lambda k: -reach[k])[:15])            # the largest families
    sample |= {p for k in list(sample) for c in graph.child_keys(k)       # parents of merges
               if graph.in_degree(c) >= 2 for p in graph.parents_of(c)}
    for key in sorted(sample):
        for k in (2, 3, None):
            assert graph.descendants(key, max_hops=k) == oracle_bfs(oracle_adjacency, key, k), (key, k)


def test_tree_count_errors_are_explained_by_merges_and_cycles(snapshot):
    """The alternative's errors on real data have exactly the two causes SPEC.md names.

    Where a model's descendants can all be ordered, the tree-style count can
    only over-count (it counts paths); wherever it under-counts, some
    descendant sits in or below a cycle in the declared metadata.
    """
    graph, _ = snapshot
    reach = graph.reach_all()
    tree = tree_style_counts(graph)
    _, blocked = graph.topological_order()
    for key, r in reach.items():
        assert r <= len(graph) - 1
        if key in tree and tree[key] < r:
            assert any(d in blocked for d in graph.descendants(key)), key
