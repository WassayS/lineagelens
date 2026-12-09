"""Turn raw Hub API rows into a clean ``LineageGraph``.

Input: one JSON object per model as returned by ``GET /api/models`` with
``expand[]=tags`` (plus metadata fields). Lineage lives in the ``tags`` list:

* ``base_model:<relation>:<parent>`` with relation in finetune/adapter/quantized/merge
* ``base_model:<parent>`` (relation unspecified)
* ``license:<name>``

Cleaning rules (each one is counted in ``CleaningReport`` and listed in SPEC.md):

1. Ids are matched case-insensitively (``canonical_key``); the listed spelling is kept.
2. A model listed twice keeps its first row (``duplicate_rows``).
3. A tag naming the model itself is dropped (``self_references``).
4. One parent declared with several relations keeps one, by ``RELATION_PRIORITY``
   (``relation_conflicts`` counts explicit-vs-explicit disagreements).
5. A parent that is not listed but whose bare name matches exactly one listed id
   in a canonical namespace (``CANONICAL_NAMESPACES``) is resolved to it
   (``alias_resolved``). These are the Hub's legacy un-namespaced ids.
6. Any other unlisted parent is kept as a *placeholder* node so the child's
   lineage is not silently cut (``dangling_edges``, ``placeholders``).
7. Models with neither a parent nor a child are not stored in the graph; they
   are only counted (``isolated_models``).
8. A model with several license tags keeps the first (``multi_license_models``).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Iterable, Mapping

from .graph import LineageGraph
from .model import RELATION_PRIORITY, ModelRecord, Relation, canonical_key

#: Namespaces that hold the Hub's formerly un-namespaced "canonical" models
#: (``gpt2`` now lives at ``openai-community/gpt2``). A legacy bare id is
#: resolved only when exactly one of these namespaces lists it.
CANONICAL_NAMESPACES: tuple[str, ...] = (
    "openai-community",
    "google-bert",
    "facebookai",
    "distilbert",
    "google-t5",
    "albert",
)

_EXPLICIT = {r.value: r for r in Relation if r is not Relation.UNSPECIFIED}


@dataclass
class ParsedModel:
    """One API row after tag parsing, before graph assembly.

    Invariants: ``record`` is a listed ModelRecord; ``parents`` maps a parent's
    canonical key to (id as written, relation) and never contains the model's
    own key.
    """

    record: ModelRecord
    parents: dict[str, tuple[str, Relation]] = field(default_factory=dict)
    self_reference: bool = False
    relation_conflict: bool = False
    n_licenses: int = 0


@dataclass
class CleaningReport:
    """Counts of every cleaning decision taken while building a graph."""

    rows_read: int = 0
    duplicate_rows: int = 0
    rows_without_id: int = 0
    self_references: int = 0
    relation_conflicts: int = 0
    multi_license_models: int = 0
    declared_edges: int = 0
    edges_exact_match: int = 0
    edges_case_normalized: int = 0
    alias_resolved: int = 0
    alias_ambiguous: int = 0
    dangling_edges: int = 0
    placeholders: int = 0
    isolated_models: int = 0
    models_in_graph: int = 0
    edges_in_graph: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def _as_int(value: object) -> int:
    try:
        return max(0, int(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _clean_str(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def parse_api_row(row: Mapping[str, object]) -> ParsedModel | None:
    """Parse one ``/api/models`` row. Returns None when the row has no usable id."""
    raw_id = row.get("id") or row.get("modelId")
    if not isinstance(raw_id, str) or not raw_id.strip() or any(ch.isspace() for ch in raw_id.strip()):
        return None
    model_id = raw_id.strip()
    own_key = canonical_key(model_id)
    tags = [t for t in (row.get("tags") or []) if isinstance(t, str)]  # type: ignore[union-attr]

    licenses = [t[len("license:"):].strip().lower() for t in tags if t.startswith("license:")]
    licenses = [lic for lic in licenses if lic]

    parents: dict[str, tuple[str, Relation]] = {}
    conflict = False
    self_ref = False
    for tag in tags:
        if not tag.startswith("base_model:"):
            continue
        rest = tag[len("base_model:"):]
        head, sep, tail = rest.partition(":")
        if sep and head in _EXPLICIT:
            relation, parent_id = _EXPLICIT[head], tail.strip()
        else:
            relation, parent_id = Relation.UNSPECIFIED, rest.strip()
        if not parent_id or any(ch.isspace() for ch in parent_id):
            continue
        pkey = canonical_key(parent_id)
        if pkey == own_key:
            self_ref = True
            continue
        if pkey in parents:
            old = parents[pkey][1]
            if old is not Relation.UNSPECIFIED and relation is not Relation.UNSPECIFIED and old is not relation:
                conflict = True
            if RELATION_PRIORITY[relation] < RELATION_PRIORITY[old]:
                parents[pkey] = (parents[pkey][0], relation)
        else:
            parents[pkey] = (parent_id, relation)

    author = _clean_str(row.get("author")) or model_id.split("/", 1)[0]
    record = ModelRecord(
        model_id=model_id,
        author=author,
        created_at=_clean_str(row.get("createdAt")),
        downloads=_as_int(row.get("downloads")),
        likes=_as_int(row.get("likes")),
        pipeline_tag=_clean_str(row.get("pipeline_tag")),
        library=_clean_str(row.get("library_name")),
        license=licenses[0] if licenses else None,
    )
    return ParsedModel(record, parents, self_ref, conflict, len(licenses))


def _row_identity(row: Mapping[str, object]) -> tuple[str, str] | None:
    """(canonical key, listed spelling) of a row, or None when it has no usable id."""
    raw_id = row.get("id") or row.get("modelId")
    if not isinstance(raw_id, str):
        return None
    model_id = raw_id.strip()
    if not model_id or any(ch.isspace() for ch in model_id):
        return None
    return canonical_key(model_id), model_id


def _tags(row: Mapping[str, object]) -> list[str]:
    return [t for t in (row.get("tags") or []) if isinstance(t, str)]  # type: ignore[union-attr]


def build_graph(
    rows: Iterable[Mapping[str, object]],
    canonical_namespaces: Iterable[str] = CANONICAL_NAMESPACES,
) -> tuple[LineageGraph, CleaningReport]:
    """Build a clean lineage graph from raw API rows, applying the rules in the module docstring.

    Makes two passes over ``rows`` (a list, or a re-iterable such as
    ``crawl.RawRows`` that re-reads the crawl from disk). Pass 1 records every
    listed id and fully parses only rows that declare a base model; pass 2
    fetches metadata for the parents those rows point at. Memory therefore
    grows with the number of models that have lineage, not with the size of
    the whole Hub listing. A one-shot iterator is materialised first.
    """
    if iter(rows) is rows:  # a generator cannot be read twice
        rows = list(rows)
    report = CleaningReport()
    listed: set[str] = set()
    spelled: dict[str, str] = {}          # key -> listed spelling, only where it differs from the key
    children: dict[str, ParsedModel] = {}  # rows that declare at least one base model

    for row in rows:
        report.rows_read += 1
        ident = _row_identity(row)
        if ident is None:
            report.rows_without_id += 1
            continue
        key, model_id = ident
        if key in listed:
            report.duplicate_rows += 1
            continue
        listed.add(key)
        if model_id != key:
            spelled[key] = model_id
        tags = _tags(row)
        if any(t.startswith("base_model:") for t in tags):
            parsed = parse_api_row(row)
            assert parsed is not None  # the id was validated above
            children[key] = parsed
            report.self_references += parsed.self_reference
            report.relation_conflicts += parsed.relation_conflict
            report.multi_license_models += parsed.n_licenses > 1
        else:
            n_licenses = sum(1 for t in tags if t.startswith("license:") and t[len("license:"):].strip())
            report.multi_license_models += n_licenses > 1

    namespaces = {ns.lower() for ns in canonical_namespaces}

    def resolve_alias(bare: str) -> str | None:
        hits = [f"{ns}/{bare}" for ns in sorted(namespaces) if f"{ns}/{bare}" in listed]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            report.alias_ambiguous += 1
        return None

    # Resolve every declared edge to (parent_key, child_key, relation).
    edges: list[tuple[str, str, Relation]] = []
    placeholder_ids: dict[str, str] = {}
    for child_key, parsed in children.items():
        for pkey, (written, relation) in parsed.parents.items():
            report.declared_edges += 1
            if pkey in listed:
                if spelled.get(pkey, pkey) == written:
                    report.edges_exact_match += 1
                else:
                    report.edges_case_normalized += 1
                target = pkey
            elif "/" not in pkey and (alias := resolve_alias(pkey)) is not None:
                report.alias_resolved += 1
                target = alias
            else:
                report.dangling_edges += 1
                placeholder_ids.setdefault(pkey, written)
                target = pkey
            if target == child_key:  # an alias can point back at the child itself
                report.self_references += 1
                continue
            edges.append((target, child_key, relation))

    involved: set[str] = set()
    for p, c, _ in edges:
        involved.add(p)
        involved.add(c)
    involved_listed = involved & listed

    # Pass 2: metadata for listed parents that declare no base model themselves.
    records: dict[str, ModelRecord] = {k: children[k].record for k in involved_listed if k in children}
    wanted = involved_listed - records.keys()
    if wanted:
        seen: set[str] = set()
        for row in rows:
            ident = _row_identity(row)
            if ident is None or ident[0] in seen:
                continue
            seen.add(ident[0])
            if ident[0] in wanted:
                parsed = parse_api_row(row)
                assert parsed is not None
                records[ident[0]] = parsed.record

    graph = LineageGraph()
    for key in sorted(involved_listed):
        graph.add_model(records[key])
    report.isolated_models = len(listed) - len(involved_listed)
    for key, written in placeholder_ids.items():
        graph.add_model(ModelRecord.placeholder(written))
    report.placeholders = len(placeholder_ids)
    for p, c, rel in edges:
        graph.add_edge(p, c, rel)

    report.models_in_graph = len(graph)
    report.edges_in_graph = graph.num_edges
    return graph, report


def restrict_to_families(graph: LineageGraph, roots: Iterable[str]) -> LineageGraph:
    """The sub-graph needed to answer every question about the given families exactly.

    Keeps every descendant of each root (the *family*), every ancestor of a
    kept model (so a merge child's other parents stay visible), and every edge
    among kept models. Reach, k-hop and ancestry queries inside a family give
    the same answers as on the full graph, because a descendant of a family
    member is itself a family member.
    """
    keep: set[str] = set()
    for root in roots:
        key = graph.key_of(root)
        keep.add(key)
        keep.update(graph.descendants(key))
    for key in list(keep):
        keep.update(graph.ancestors(key))
    sub = LineageGraph()
    for key in keep:
        sub.add_model(graph.record(key))
    for p, c, rel in graph.induced_edges(keep):
        sub.add_edge(p, c, rel)
    return sub
