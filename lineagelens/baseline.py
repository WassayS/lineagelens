"""The straightforward alternative that LineageLens is compared against.

Lineage arrives from the Hub as a flat list of (parent, child, relation) rows.
The obvious way to use it is to keep it that way:

* ``FlatLineageTable`` answers "who descends from X?" by scanning the whole
  table once per hop. It is *correct* (it keeps a visited set) but its cost
  grows with the size of the table, not with the size of the answer.

* ``tree_style_counts`` is the "one pass over a topological order" count that
  the pre-proposal planned: count(v) = sum over children c of (1 + count(c)).
  It is fast, and exact on a tree, but lineage is not a tree: a merge child
  with two parents inside one family is counted once per path, so the count
  over-states reach. Models on or below a cycle get no count at all.

Both exist so the tests and benchmarks can show, on real data, what goes wrong
without the indexed graph and the visited set.
"""

from __future__ import annotations

from collections import deque
from typing import Iterable

from .graph import LineageGraph, OpCounter
from .model import Relation, canonical_key


class FlatLineageTable:
    """Lineage as a flat list of ``(parent_key, child_key, relation)`` rows.

    Invariant: rows are unique and contain canonical keys (it is built from a
    ``LineageGraph``, which already enforces both).
    """

    def __init__(self, rows: Iterable[tuple[str, str, Relation]]) -> None:
        self.rows: list[tuple[str, str, Relation]] = list(rows)

    @classmethod
    def from_graph(cls, graph: LineageGraph) -> "FlatLineageTable":
        return cls(graph.edges())

    def __len__(self) -> int:
        return len(self.rows)

    def children_of(self, model_id: str, counter: OpCounter | None = None) -> list[str]:
        """Direct children by full scan: O(E)."""
        key = canonical_key(model_id)
        out = []
        for p, c, _ in self.rows:
            if counter is not None:
                counter.edges_examined += 1
            if p == key:
                out.append(c)
        return out

    def descendants(
        self,
        model_id: str,
        max_hops: int | None = None,
        relations: Iterable[Relation] | None = None,
        counter: OpCounter | None = None,
    ) -> dict[str, int]:
        """Same contract as ``LineageGraph.descendants``, one full table scan per hop.

        Cost: O(h * E) where h is the number of hops explored, because every
        level re-reads every row to find the children of the current frontier.
        """
        if max_hops is not None and max_hops < 0:
            raise ValueError("max_hops must be >= 0")
        rels = frozenset(relations) if relations is not None else None
        start = canonical_key(model_id)
        dist = {start: 0}
        frontier = {start}
        hop = 0
        while frontier and (max_hops is None or hop < max_hops):
            nxt: set[str] = set()
            for p, c, rel in self.rows:
                if counter is not None:
                    counter.edges_examined += 1
                if p in frontier and c not in dist and (rels is None or rel in rels):
                    dist[c] = hop + 1
                    nxt.add(c)
            if counter is not None:
                counter.nodes_visited += len(frontier)
            frontier = nxt
            hop += 1
        del dist[start]
        return dist


def tree_style_counts(graph: LineageGraph) -> dict[str, int]:
    """Descendant counts computed as if lineage were a tree (the flawed alternative).

    Processes nodes children-first and sets count(v) = sum(1 + count(c)) over
    the children of v. Runs in O(V + E). Exact when no model is reachable from
    v along two different paths; otherwise it counts such a model once per
    path. Nodes that are in, or downstream of, a cycle cannot be ordered and
    are omitted from the result.
    """
    order, _blocked = graph.topological_order()
    counts: dict[str, int] = {}
    for v in reversed(order):
        total = 0
        for c in graph.child_keys(v):
            total += 1 + counts.get(c, 0)
        counts[v] = total
    return counts


def reachable_by_fixpoint(rows: Iterable[tuple[str, str, Relation]], start: str) -> set[str]:
    """Reference oracle for tests: descendants by repeated relaxation until nothing changes.

    Deliberately shares no code with either implementation above. O(E * depth).
    """
    edges = list(rows)
    seen: set[str] = set()
    changed = True
    frontier = {start}
    while changed:
        changed = False
        for p, c, _ in edges:
            if (p in frontier or p in seen) and c not in seen and c != start:
                seen.add(c)
                changed = True
    return seen


def bfs_levels_oracle(rows: Iterable[tuple[str, str, Relation]], start: str) -> dict[str, int]:
    """Reference oracle for hop distances: textbook BFS over a freshly built adjacency list."""
    adjacency: dict[str, list[str]] = {}
    for p, c, _ in rows:
        adjacency.setdefault(p, []).append(c)
    dist = {start: 0}
    queue = deque([start])
    while queue:
        v = queue.popleft()
        for w in adjacency.get(v, []):
            if w not in dist:
                dist[w] = dist[v] + 1
                queue.append(w)
    del dist[start]
    return dist
