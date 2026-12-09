"""Shared helpers and fixtures for the LineageLens test suite."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from lineagelens.graph import LineageGraph
from lineagelens.ingest import build_graph
from lineagelens.model import ModelRecord, Relation

FIXTURES = Path(__file__).parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_DIR = REPO_ROOT / "data" / "snapshot"


def make_graph(edges, extra_nodes=(), licenses=None) -> LineageGraph:
    """Build a graph from ``(parent, child[, relation])`` tuples; ids are used verbatim."""
    licenses = licenses or {}
    graph = LineageGraph()
    nodes = set(extra_nodes)
    for edge in edges:
        nodes.update(edge[:2])
    for n in sorted(nodes):
        graph.add_model(ModelRecord(n, license=licenses.get(n)))
    for edge in edges:
        relation = edge[2] if len(edge) > 2 else Relation.FINETUNE
        graph.add_edge(edge[0], edge[1], relation)
    return graph


def random_dag(n: int, seed: int, extra_parent_p: float = 0.15) -> list[tuple[str, str, Relation]]:
    """A random DAG on nodes m0..m{n-1}: every node but m0 picks a parent with a
    smaller index; with probability ``extra_parent_p`` it also picks a second
    one (a merge), so diamonds are common."""
    rng = random.Random(seed)
    edges = []
    for i in range(1, n):
        parents = {rng.randrange(i)}
        if i > 2 and rng.random() < extra_parent_p:
            parents.add(rng.randrange(i))
        rel = Relation.MERGE if len(parents) > 1 else rng.choice(
            [Relation.FINETUNE, Relation.QUANTIZED, Relation.ADAPTER])
        edges.extend((f"m{p}", f"m{i}", rel) for p in parents)
    return edges


@pytest.fixture
def api_rows() -> list[dict]:
    with open(FIXTURES / "api_rows.jsonl", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


@pytest.fixture
def fixture_graph(api_rows):
    graph, _report = build_graph(api_rows)
    return graph


@pytest.fixture
def diamond() -> LineageGraph:
    """base -> a, base -> b, a -> m, b -> m (merge), m -> q."""
    return make_graph([
        ("base", "a"), ("base", "b"),
        ("a", "m", Relation.MERGE), ("b", "m", Relation.MERGE),
        ("m", "q", Relation.QUANTIZED),
    ])
