"""Questions answered on top of the lineage graph.

Every function here is a thin, documented composition of ``LineageGraph``
traversals; the numbers in README.md and SPEC.md are produced by these
functions via ``scripts/analyze.py``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from .baseline import tree_style_counts
from .graph import LineageGraph
from .model import LicenseFamily, Relation, license_family


def format_count(value: int | None) -> str:
    """Thousands separators, or scientific notation for counts too long to read (>= 10^12).

    Tree-style counts on real data reach 10^29, so they need the short form.

    >>> format_count(12345), format_count(10**29 * 3), format_count(None)
    ('12,345', '3.0e29', 'n/a')
    """
    if value is None:
        return "n/a"
    if abs(value) >= 10**12:
        exponent = len(str(abs(value))) - 1
        mantissa = abs(value) / 10**exponent
        return f"{'-' if value < 0 else ''}{mantissa:.1f}e{exponent}"
    return f"{value:,}"


# ---------------------------------------------------------------- leaderboard
@dataclass(frozen=True)
class LeaderboardRow:
    """One base model ranked by how many distinct models descend from it."""

    key: str
    model_id: str
    distinct_reach: int
    tree_count: int | None
    direct_children: int
    license: str | None

    @property
    def count_error(self) -> int | None:
        """Tree-style count minus true reach: positive = over-count (merges), negative =
        under-count (a cycle downstream); None when the model itself cannot be ordered."""
        return None if self.tree_count is None else self.tree_count - self.distinct_reach


def leaderboard(
    graph: LineageGraph,
    top: int = 20,
    roots_only: bool = False,
    reach: dict[str, int] | None = None,
    tree: dict[str, int] | None = None,
) -> list[LeaderboardRow]:
    """The ``top`` models by distinct reach (ties broken by id).

    ``reach`` and ``tree`` may be passed in to reuse earlier computations.
    Placeholders (unlisted ids) are excluded from the ranking.
    """
    reach = graph.reach_all() if reach is None else reach
    tree = tree_style_counts(graph) if tree is None else tree
    candidates = [k for k in reach if graph.record(k).listed]
    if roots_only:
        candidates = [k for k in candidates if graph.in_degree(k) == 0]
    candidates.sort(key=lambda k: (-reach[k], k))
    rows = []
    for k in candidates[:top]:
        rec = graph.record(k)
        rows.append(LeaderboardRow(k, rec.model_id, reach[k], tree.get(k), graph.out_degree(k), rec.license))
    return rows


def cone_composition(graph: LineageGraph, model_id: str) -> Counter[str]:
    """How the descendants of a model were made: counts of each node kind (see ``node_kind``)."""
    kinds: Counter[str] = Counter()
    for k in graph.descendants(model_id):
        kind = graph.node_kind(k)
        kinds[kind.value if kind else "none"] += 1
    return kinds


@dataclass
class InflationSummary:
    """Where the tree-style count disagrees with the true distinct reach.

    It disagrees in two directions. *Over*-counting: a model reachable along
    several derivation paths (through a merge) is counted once per path.
    *Under*-counting: models in, or downstream of, a cycle in the metadata
    cannot be ordered, so the tree-style pass silently counts them as having
    no descendants, and every ancestor inherits the shortfall.
    """

    compared: int
    overcounted: int
    undercounted: int
    total_true: int
    total_tree: int
    worst_over: list[tuple[str, int, int]] = field(default_factory=list)   # (key, true, tree)
    worst_under: list[tuple[str, int, int]] = field(default_factory=list)

    @property
    def wrong(self) -> int:
        return self.overcounted + self.undercounted

    @property
    def share_wrong(self) -> float:
        return self.wrong / self.compared if self.compared else 0.0


def inflation_summary(reach: dict[str, int], tree: dict[str, int], worst: int = 10) -> InflationSummary:
    """Compare tree-style counts with true reach on every node that has both."""
    shared = [k for k in reach if k in tree]
    over = sorted((k for k in shared if tree[k] > reach[k]), key=lambda k: (reach[k] - tree[k], k))
    under = sorted((k for k in shared if tree[k] < reach[k]), key=lambda k: (tree[k] - reach[k], k))
    return InflationSummary(
        compared=len(shared),
        overcounted=len(over),
        undercounted=len(under),
        total_true=sum(reach[k] for k in shared),
        total_tree=sum(tree[k] for k in shared),
        worst_over=[(k, reach[k], tree[k]) for k in over[:worst]],
        worst_under=[(k, reach[k], tree[k]) for k in under[:worst]],
    )


# --------------------------------------------------------------- license drift
@dataclass
class LicenseDriftRow:
    """How the declared licenses of a root's descendants compare with the root's own."""

    root: str
    root_license: str | None
    root_family: LicenseFamily
    descendants: int = 0          # listed descendants
    no_license: int = 0           # descendant declares no license
    same_license: int = 0         # identical license id to the root
    permissive_from_restricted: int = 0  # root restricted, descendant permissive
    other_different: int = 0      # every other mismatch

    @property
    def declared(self) -> int:
        return self.descendants - self.no_license

    @property
    def permissive_share_of_declared(self) -> float:
        return self.permissive_from_restricted / self.declared if self.declared else 0.0


def classify_against_root(root_license: str | None, child_license: str | None) -> str:
    """One of: no_license, same_license, permissive_from_restricted, other_different."""
    if child_license is None:
        return "no_license"
    if child_license == root_license:
        return "same_license"
    if license_family(root_license).is_restricted and license_family(child_license) is LicenseFamily.PERMISSIVE:
        return "permissive_from_restricted"
    return "other_different"


def license_drift(graph: LineageGraph, roots: Iterable[str] | None = None) -> list[LicenseDriftRow]:
    """License comparison for each root (default: every listed root), largest families first.

    A descendant of two roots (a cross-family merge) is counted under each.
    """
    keys = graph.root_keys() if roots is None else [graph.key_of(r) for r in roots]
    out = []
    for r in keys:
        rec = graph.record(r)
        if not rec.listed:
            continue
        row = LicenseDriftRow(r, rec.license, rec.license_family)
        for d in graph.descendants(r):
            drec = graph.record(d)
            if not drec.listed:
                continue
            row.descendants += 1
            bucket = classify_against_root(rec.license, drec.license)
            setattr(row, bucket, getattr(row, bucket) + 1)
        out.append(row)
    out.sort(key=lambda x: (-x.descendants, x.root))
    return out


def license_findings_for(graph: LineageGraph, model_id: str) -> list[tuple[str, str | None, str]]:
    """For one model: (root id, root license, classification) for each of its roots."""
    rec = graph.record(model_id)
    findings = []
    for r in sorted(graph.roots_of(model_id)):
        if r == rec.key:
            continue
        rrec = graph.record(r)
        findings.append((rrec.model_id, rrec.license, classify_against_root(rrec.license, rec.license)))
    return findings


# ------------------------------------------------------------------- overview
@dataclass
class GraphSummary:
    listed_models: int
    placeholders: int
    edges: int
    relations: dict[str, int]
    listed_roots: int
    merge_children: int
    cycles: int
    nodes_blocked_by_cycles: int
    generation_histogram: dict[int, int]
    longest_chain: list[str]


def summarize(graph: LineageGraph) -> GraphSummary:
    """Whole-graph statistics (one pass for counts plus the O(V+E) algorithms)."""
    relations = Counter(rel.value for _, _, rel in graph.edges())
    listed = sum(1 for r in graph.records() if r.listed)
    roots = sum(1 for k in graph.root_keys() if graph.record(k).listed)
    merges = sum(1 for k in graph.keys() if graph.in_degree(k) >= 2)
    _, blocked = graph.topological_order()
    gens = Counter(graph.generations().values())
    return GraphSummary(
        listed_models=listed,
        placeholders=len(graph) - listed,
        edges=graph.num_edges,
        relations={r.value: relations.get(r.value, 0) for r in Relation},
        listed_roots=roots,
        merge_children=merges,
        cycles=len(graph.cycles()),
        nodes_blocked_by_cycles=len(blocked),
        generation_histogram=dict(sorted(gens.items())),
        longest_chain=graph.longest_chain(),
    )


def top_placeholders(graph: LineageGraph, top: int = 10) -> list[tuple[str, int]]:
    """Unlisted parent ids ranked by how many models declare them directly."""
    rows = [(r.model_id, graph.out_degree(r.key)) for r in graph.records() if not r.listed]
    rows.sort(key=lambda x: (-x[1], x[0]))
    return rows[:top]
