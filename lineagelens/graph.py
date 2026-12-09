"""The lineage graph: who was derived from whom.

Edges point from a *parent* (base model) to a *child* (derived model). The graph
is stored as two adjacency maps so that both directions cost O(degree):

* ``children[p]`` maps each child of ``p`` to the ``Relation`` of the edge p -> c;
* ``parents[c]`` is the set of parents of ``c``.

Every traversal is breadth-first with a *visited* map, which is what makes the
answers correct on a DAG with merges (a model reachable through two parents is
reported once, at its shortest hop distance) and makes every traversal stop on
cyclic metadata. See SPEC.md for the contract and complexity table.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterable, Iterator

from .model import RELATION_PRIORITY, ModelRecord, Relation, canonical_key


class UnknownModelError(KeyError):
    """Raised when a model id is not a node of the graph."""

    def __init__(self, model_id: str) -> None:
        super().__init__(model_id)
        self.model_id = model_id

    def __str__(self) -> str:  # KeyError would otherwise print the repr
        return f"model not in snapshot: {self.model_id}"


@dataclass
class OpCounter:
    """Counts the work done by a traversal so complexity can be tested without a clock.

    ``nodes_visited`` counts nodes taken off the BFS queue; ``edges_examined``
    counts adjacency entries (or table rows) inspected.
    """

    nodes_visited: int = 0
    edges_examined: int = 0


@dataclass(frozen=True)
class CommonAncestor:
    """A nearest common ancestor of two models and its hop distance to each."""

    key: str
    hops_from_a: int
    hops_from_b: int

    @property
    def total_hops(self) -> int:
        return self.hops_from_a + self.hops_from_b


class LineageGraph:
    """Directed lineage graph over model repositories.

    Invariants (verified by ``check_invariants``; the constructor API keeps them):
      I1  Mirror: ``c in children[p]`` if and only if ``p in parents[c]``.
      I2  No self-loops: no model is recorded as its own parent.
      I3  Closed: both endpoints of every edge are nodes of the graph.
      I4  Every edge carries exactly one ``Relation``.
      I5  Keys are canonical (lower-case) ids; each node's record has that key.

    Cycles *between different models* are allowed to exist, because the data
    is self-reported metadata; ``cycles()`` reports them and every traversal
    terminates on them.
    """

    def __init__(self) -> None:
        self._records: dict[str, ModelRecord] = {}
        self._children: dict[str, dict[str, Relation]] = {}
        self._parents: dict[str, set[str]] = {}
        self._num_edges = 0

    # ------------------------------------------------------------------ build
    def add_model(self, record: ModelRecord) -> str:
        """Add a node and return its key.

        Adding a record whose key already exists keeps the existing record,
        except that a listed record replaces an unlisted placeholder.
        """
        key = record.key
        existing = self._records.get(key)
        if existing is None or (not existing.listed and record.listed):
            self._records[key] = record
        return key

    def add_edge(self, parent_id: str, child_id: str, relation: Relation = Relation.UNSPECIFIED) -> None:
        """Add the edge ``parent -> child``.

        Both endpoints must already be nodes (I3) and must differ (I2). If the
        edge exists, the relation with the higher priority in
        ``RELATION_PRIORITY`` is kept, so the result does not depend on the
        order in which duplicate declarations arrive.
        """
        p, c = canonical_key(parent_id), canonical_key(child_id)
        if p == c:
            raise ValueError(f"self-loop rejected: {parent_id}")
        if p not in self._records:
            raise UnknownModelError(parent_id)
        if c not in self._records:
            raise UnknownModelError(child_id)
        kids = self._children.setdefault(p, {})
        old = kids.get(c)
        if old is None:
            kids[c] = relation
            self._parents.setdefault(c, set()).add(p)
            self._num_edges += 1
        elif RELATION_PRIORITY[relation] < RELATION_PRIORITY[old]:
            kids[c] = relation

    # ----------------------------------------------------------------- basics
    def __len__(self) -> int:
        return len(self._records)

    def __contains__(self, model_id: object) -> bool:
        return isinstance(model_id, str) and model_id.strip().lower() in self._records

    @property
    def num_edges(self) -> int:
        return self._num_edges

    def keys(self) -> Iterator[str]:
        return iter(self._records)

    def records(self) -> Iterator[ModelRecord]:
        return iter(self._records.values())

    def edges(self) -> Iterator[tuple[str, str, Relation]]:
        """Yield every edge as ``(parent_key, child_key, relation)``."""
        for p, kids in self._children.items():
            for c, rel in kids.items():
                yield p, c, rel

    def key_of(self, model_id: str) -> str:
        """Return the canonical key for ``model_id`` or raise ``UnknownModelError``."""
        key = model_id.strip().lower()
        if key not in self._records:
            raise UnknownModelError(model_id)
        return key

    def record(self, model_id: str) -> ModelRecord:
        return self._records[self.key_of(model_id)]

    def display_id(self, key: str) -> str:
        """The original spelling of a node's id."""
        return self._records[key].model_id

    def children_of(self, model_id: str) -> dict[str, Relation]:
        """Direct children of a model with the relation of each edge (a copy)."""
        return dict(self._children.get(self.key_of(model_id), {}))

    def parents_of(self, model_id: str) -> set[str]:
        """Direct parents of a model (a copy)."""
        return set(self._parents.get(self.key_of(model_id), set()))

    def relation(self, parent_id: str, child_id: str) -> Relation:
        """Relation of the edge ``parent -> child``; raises KeyError if there is no such edge."""
        return self._children[self.key_of(parent_id)][self.key_of(child_id)]

    def child_keys(self, key: str) -> Iterable[str]:
        """Read-only view of the children of a canonical key (no copy, no lookup by id)."""
        return self._children.get(key, {}).keys()

    def in_degree(self, key: str) -> int:
        return len(self._parents.get(key, ()))

    def out_degree(self, key: str) -> int:
        return len(self._children.get(key, ()))

    def internal_keys(self) -> list[str]:
        """Keys of every node that has at least one child."""
        return [k for k, kids in self._children.items() if kids]

    def root_keys(self) -> list[str]:
        """Keys of every node with no parent and at least one child."""
        return [k for k, kids in self._children.items() if kids and not self._parents.get(k)]

    def node_kind(self, key: str) -> Relation | None:
        """How a node was derived: the highest-priority relation among its incoming edges.

        Returns ``None`` for nodes without parents.
        """
        parents = self._parents.get(key)
        if not parents:
            return None
        rels = (self._children[p][key] for p in parents)
        return min(rels, key=RELATION_PRIORITY.__getitem__)

    # ------------------------------------------------------------- traversals
    def _bfs(
        self,
        start: str,
        downward: bool,
        max_hops: int | None,
        relations: frozenset[Relation] | None,
        counter: OpCounter | None,
    ) -> dict[str, int]:
        """Breadth-first search from ``start``; returns {key: shortest hop distance}.

        The start node is never part of the result, even when cyclic metadata
        leads back to it. Only edges whose relation is in ``relations`` are
        traversed (all edges when ``relations`` is None).
        """
        if max_hops is not None and max_hops < 0:
            raise ValueError("max_hops must be >= 0")
        dist: dict[str, int] = {start: 0}
        queue: deque[str] = deque([start])
        children = self._children
        parents = self._parents
        while queue:
            node = queue.popleft()
            d = dist[node]
            if counter is not None:
                counter.nodes_visited += 1
            if max_hops is not None and d >= max_hops:
                continue
            neighbors: Iterable[str] = children.get(node, {}) if downward else parents.get(node, ())
            for nxt in neighbors:
                if counter is not None:
                    counter.edges_examined += 1
                if relations is not None:
                    rel = children[node][nxt] if downward else children[nxt][node]
                    if rel not in relations:
                        continue
                if nxt not in dist:
                    dist[nxt] = d + 1
                    queue.append(nxt)
        del dist[start]
        return dist

    def descendants(
        self,
        model_id: str,
        max_hops: int | None = None,
        relations: Iterable[Relation] | None = None,
        counter: OpCounter | None = None,
    ) -> dict[str, int]:
        """Every model derived (directly or transitively) from ``model_id``.

        Returns ``{key: hops}`` where ``hops`` is the length of the *shortest*
        derivation chain. With ``max_hops=k`` the result is exactly the models
        whose shortest chain has length <= k. Each model appears once, however
        many paths lead to it. Cost: O(n_reached + edges out of reached nodes).
        """
        rels = frozenset(relations) if relations is not None else None
        return self._bfs(self.key_of(model_id), True, max_hops, rels, counter)

    def ancestors(
        self,
        model_id: str,
        max_hops: int | None = None,
        counter: OpCounter | None = None,
    ) -> dict[str, int]:
        """Every model that ``model_id`` was derived from, with shortest hop distance."""
        return self._bfs(self.key_of(model_id), False, max_hops, None, counter)

    def reach(self, model_id: str) -> int:
        """Number of distinct models derived from ``model_id`` (its descendant count)."""
        return len(self.descendants(model_id))

    def reach_all(self, keys: Iterable[str] | None = None, counter: OpCounter | None = None) -> dict[str, int]:
        """Distinct reach for each key (default: every node with a child).

        One BFS per key. The total cost is the sum of the reached sets, i.e.
        the number of (ancestor, descendant) pairs among the requested keys,
        which is small when lineage chains are shallow.
        """
        targets = self.internal_keys() if keys is None else [self.key_of(k) for k in keys]
        return {k: len(self._bfs(k, True, None, None, counter)) for k in targets}

    def roots_of(self, model_id: str) -> set[str]:
        """The ancestors of ``model_id`` (or the model itself) that have no parent.

        A model inside a cycle with no parent outside the cycle has no root and
        gets an empty set.
        """
        key = self.key_of(model_id)
        if not self._parents.get(key):
            return {key}
        return {a for a in self._bfs(key, False, None, None, None) if not self._parents.get(a)}

    def lineage_path(self, ancestor_id: str, descendant_id: str) -> list[str] | None:
        """A shortest derivation chain from ancestor to descendant (inclusive), or None."""
        src, dst = self.key_of(ancestor_id), self.key_of(descendant_id)
        if src == dst:
            return [src]
        prev: dict[str, str] = {src: src}
        queue: deque[str] = deque([src])
        while queue:
            node = queue.popleft()
            for nxt in self._children.get(node, {}):
                if nxt in prev:
                    continue
                prev[nxt] = node
                if nxt == dst:
                    path = [dst]
                    while path[-1] != src:
                        path.append(prev[path[-1]])
                    return path[::-1]
                queue.append(nxt)
        return None

    def common_ancestors(self, a_id: str, b_id: str) -> list[CommonAncestor]:
        """The nearest models that both ``a`` and ``b`` descend from (each model counts as its own ancestor).

        "Nearest" minimizes hops_from_a + hops_from_b; all ties are returned,
        sorted by key. Returns [] when the two models share no lineage.
        """
        a, b = self.key_of(a_id), self.key_of(b_id)
        up_a = self._bfs(a, False, None, None, None)
        up_a[a] = 0
        up_b = self._bfs(b, False, None, None, None)
        up_b[b] = 0
        shared = up_a.keys() & up_b.keys()
        if not shared:
            return []
        best = min(up_a[k] + up_b[k] for k in shared)
        return [CommonAncestor(k, up_a[k], up_b[k]) for k in sorted(shared) if up_a[k] + up_b[k] == best]

    # ------------------------------------------------------ whole-graph checks
    def cycles(self) -> list[list[str]]:
        """Strongly connected components with more than one model (iterative Tarjan).

        Each component is a sorted list of keys; the list of components is
        sorted. O(V + E). Iterative, so deep chains cannot overflow the stack.
        """
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        found: list[list[str]] = []
        counter = 0
        for start in self._children:
            if start in index:
                continue
            index[start] = low[start] = counter
            counter += 1
            stack.append(start)
            on_stack.add(start)
            work: list[tuple[str, Iterator[str]]] = [(start, iter(self._children.get(start, {})))]
            while work:
                v, it = work[-1]
                pushed = False
                for w in it:
                    if w not in index:
                        index[w] = low[w] = counter
                        counter += 1
                        stack.append(w)
                        on_stack.add(w)
                        work.append((w, iter(self._children.get(w, {}))))
                        pushed = True
                        break
                    if w in on_stack and index[w] < low[v]:
                        low[v] = index[w]
                if pushed:
                    continue
                work.pop()
                if work:
                    u = work[-1][0]
                    if low[v] < low[u]:
                        low[u] = low[v]
                if low[v] == index[v]:
                    component = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        component.append(w)
                        if w == v:
                            break
                    if len(component) > 1:
                        found.append(sorted(component))
        return sorted(found)

    def topological_order(self) -> tuple[list[str], set[str]]:
        """Kahn's algorithm. Returns (order, blocked).

        ``order`` lists every node that does not depend on a cycle, parents
        before children. ``blocked`` holds the nodes that cannot be ordered:
        members of a cycle and everything downstream of one. O(V + E).
        """
        indegree = {k: len(self._parents.get(k, ())) for k in self._records}
        queue = deque(sorted(k for k, d in indegree.items() if d == 0))
        order: list[str] = []
        while queue:
            v = queue.popleft()
            order.append(v)
            for c in self._children.get(v, {}):
                indegree[c] -= 1
                if indegree[c] == 0:
                    queue.append(c)
        blocked = {k for k, d in indegree.items() if d > 0}
        return order, blocked

    def generations(self) -> dict[str, int]:
        """Shortest hop distance from any root to each node reachable from a root.

        Roots (and isolated nodes) are generation 0. Nodes reachable only
        through a cycle are absent. Multi-source BFS, O(V + E).
        """
        gen = {k: 0 for k in self._records if not self._parents.get(k)}
        queue = deque(gen)
        while queue:
            v = queue.popleft()
            for c in self._children.get(v, {}):
                if c not in gen:
                    gen[c] = gen[v] + 1
                    queue.append(c)
        return gen

    def longest_chain(self) -> list[str]:
        """One longest derivation chain among acyclic nodes (dynamic programming over the topological order)."""
        order, _ = self.topological_order()
        best_len: dict[str, int] = {}
        best_prev: dict[str, str | None] = {}
        for v in order:
            if v not in best_len:
                best_len[v], best_prev[v] = 0, None
            for c in self._children.get(v, {}):
                if best_len[v] + 1 > best_len.get(c, -1):
                    best_len[c], best_prev[c] = best_len[v] + 1, v
        if not best_len:
            return []
        end = max(best_len, key=lambda k: (best_len[k], k))
        chain = [end]
        while best_prev[chain[-1]] is not None:
            chain.append(best_prev[chain[-1]])  # type: ignore[arg-type]
        return chain[::-1]

    def check_invariants(self) -> list[str]:
        """Return a list of invariant violations (empty when I1-I5 hold)."""
        problems: list[str] = []
        count = 0
        for key, rec in self._records.items():
            if rec.key != key:
                problems.append(f"I5: record {rec.model_id!r} stored under key {key!r}")
        for p, kids in self._children.items():
            if p not in self._records:
                problems.append(f"I3: parent {p!r} is not a node")
            for c, rel in kids.items():
                count += 1
                if c == p:
                    problems.append(f"I2: self-loop on {p!r}")
                if c not in self._records:
                    problems.append(f"I3: child {c!r} is not a node")
                if p not in self._parents.get(c, ()):
                    problems.append(f"I1: {p!r}->{c!r} missing from parents map")
                if not isinstance(rel, Relation):
                    problems.append(f"I4: edge {p!r}->{c!r} has relation {rel!r}")
        for c, ps in self._parents.items():
            for p in ps:
                if c not in self._children.get(p, {}):
                    problems.append(f"I1: {p!r}->{c!r} missing from children map")
        if count != self._num_edges:
            problems.append(f"edge count {self._num_edges} != stored edges {count}")
        return problems

    # ------------------------------------------------------------------- misc
    def search(self, text: str, limit: int = 20) -> list[str]:
        """Keys containing ``text`` (case-insensitive), most-downloaded first. O(V)."""
        needle = text.strip().lower()
        if not needle:
            return []
        hits = [k for k in self._records if needle in k]
        hits.sort(key=lambda k: (k != needle, -self._records[k].downloads, k))
        return hits[:limit]

    def induced_edges(self, keys: Iterable[str]) -> list[tuple[str, str, Relation]]:
        """Edges whose two endpoints are both in ``keys``."""
        chosen = set(keys)
        return [
            (p, c, rel)
            for p in chosen
            for c, rel in self._children.get(p, {}).items()
            if c in chosen
        ]
