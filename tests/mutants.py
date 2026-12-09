"""Plausible *broken* implementations of the traversal contracts.

Each one is a mistake someone (or a model asked to "write a function that
returns descendants within k hops") could realistically make. The tests in
``test_mutants.py`` run the same contract checks used on the real
implementation against these, and require every mutant to be caught. That is
the evidence that the suite discriminates rather than only blessing the happy
path.
"""

from __future__ import annotations

from lineagelens.graph import LineageGraph
from lineagelens.model import Relation


def dfs_khop_with_visited(graph: LineageGraph, model_id: str, max_hops: int) -> dict[str, int]:
    """Depth-limited DFS that marks a node visited the first time it is seen.

    Bug: if a node is first reached by a long path, it is marked visited with
    a large depth and never re-expanded from a shorter path, so descendants
    within k hops through the shorter path are missed.
    """
    start = graph.key_of(model_id)
    found: dict[str, int] = {}
    visited = {start}

    def dfs(node: str, depth: int) -> None:
        if depth == max_hops:
            return
        for child in sorted(graph.child_keys(node)):  # deterministic: long branch first in the test
            if child not in visited:
                visited.add(child)
                found[child] = depth + 1
                dfs(child, depth + 1)

    dfs(start, 0)
    return found


def khop_off_by_one(graph: LineageGraph, model_id: str, max_hops: int) -> dict[str, int]:
    """Uses ``<`` where ``<=`` is meant: drops the models exactly k hops away."""
    return {k: d for k, d in graph.descendants(model_id).items() if d < max_hops}


def reach_by_summing_children(graph: LineageGraph, model_id: str) -> int:
    """Counts descendants by summing over children recursively (tree assumption)."""
    key = graph.key_of(model_id)

    def count(node: str) -> int:
        return sum(1 + count(c) for c in graph.child_keys(node))

    return count(key)


def relation_filter_on_output(graph: LineageGraph, model_id: str, relations: set[Relation]) -> dict[str, int]:
    """Traverses every edge, then keeps nodes whose own derivation matches the filter.

    Bug: the contract restricts the *edges traversed*; this keeps a quantized
    grandchild reached through a fine-tune edge.
    """
    return {k: d for k, d in graph.descendants(model_id).items() if graph.node_kind(k) in relations}


def bfs_without_visited_set(graph: LineageGraph, model_id: str, step_budget: int = 10_000) -> dict[str, int]:
    """BFS that forgets to keep a visited set. On cyclic metadata it never stops;
    the step budget turns 'never stops' into an exception a test can observe."""
    start = graph.key_of(model_id)
    found: dict[str, int] = {}
    queue = [(start, 0)]
    steps = 0
    while queue:
        node, d = queue.pop(0)
        steps += 1
        if steps > step_budget:
            raise RuntimeError("traversal did not terminate")
        for child in graph.child_keys(node):
            found.setdefault(child, d + 1)
            queue.append((child, d + 1))
    found.pop(start, None)
    return found
