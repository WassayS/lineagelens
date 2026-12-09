"""Command-line interface: ``python -m lineagelens <command> ...``.

Commands (each is one way to explore the snapshot):

  stats                     provenance and whole-graph statistics
  search TEXT               find model ids containing TEXT
  info MODEL                one model: metadata, parents, roots, license check
  descendants MODEL         BFS: everything derived from MODEL, optionally within --hops
  leaderboard               base models ranked by distinct reach vs tree-style count
  relate A B                nearest common ancestors of two models and the paths to them
  licenses [ROOT ...]       declared-license drift between roots and their descendants
  quality                   cleaning report, cyclic metadata and missing parents
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Sequence

from . import analysis
from .graph import LineageGraph, UnknownModelError
from .model import Relation
from .snapshot import SnapshotError, load_snapshot


def format_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Plain-text table with columns sized to their widest cell; numbers right-aligned."""
    cells = [[str(h) for h in headers]] + [["" if v is None else str(v) for v in row] for row in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]
    numeric = [all(_is_number(r[i]) for r in cells[1:]) and len(cells) > 1 for i in range(len(headers))]
    lines = []
    for n, row in enumerate(cells):
        parts = [c.rjust(w) if numeric[i] else c.ljust(w) for i, (c, w) in enumerate(zip(row, widths))]
        lines.append("  ".join(parts).rstrip())
        if n == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def _is_number(text: str) -> bool:
    try:
        float(text.replace(",", "").rstrip("%x"))
        return True
    except ValueError:
        return text == ""


def _resolve(graph: LineageGraph, model_id: str) -> str:
    try:
        return graph.key_of(model_id)
    except UnknownModelError:
        hits = graph.search(model_id.split("/")[-1], limit=5)
        hint = ("\n  did you mean: " + ", ".join(graph.display_id(h) for h in hits)) if hits else ""
        raise SystemExit(f"error: model not in snapshot: {model_id}{hint}")


def _name(graph: LineageGraph, key: str) -> str:
    rec = graph.record(key)
    return rec.model_id if rec.listed else f"{rec.model_id} (unlisted)"


# ------------------------------------------------------------------- commands
def cmd_stats(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    s = analysis.summarize(graph)
    src = meta.get("source", {})
    print(f"Snapshot: {meta.get('description', 'LineageLens snapshot')}")
    if src:
        print(f"Source:   {src.get('endpoint', '')}  crawled {src.get('crawl_started', '?')} .. {src.get('crawl_finished', '?')}")
    print(f"Scope:    {meta.get('scope', 'n/a')}\n")
    rows = [
        ("listed models in graph", f"{s.listed_models:,}"),
        ("unlisted parent ids (placeholders)", f"{s.placeholders:,}"),
        ("lineage edges", f"{s.edges:,}"),
        ("root models (listed, no parent, >=1 child)", f"{s.listed_roots:,}"),
        ("models with 2+ parents (merges)", f"{s.merge_children:,}"),
        ("cycles in declared metadata", f"{s.cycles:,}"),
        ("models in/after a cycle", f"{s.nodes_blocked_by_cycles:,}"),
    ]
    print(format_table(["measure", "value"], rows))
    print("\nEdges by relation:")
    print(format_table(["relation", "edges"], [(k, f"{v:,}") for k, v in s.relations.items()]))
    print("\nModels by generation (shortest hops from a root):")
    print(format_table(["generation", "models"], [(g, f"{n:,}") for g, n in s.generation_histogram.items()]))
    chain = " -> ".join(_name(graph, k) for k in s.longest_chain)
    print(f"\nLongest derivation chain ({max(len(s.longest_chain) - 1, 0)} hops):\n  {chain}")


def cmd_search(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    hits = graph.search(args.text, limit=args.limit)
    if not hits:
        print("no matches")
        return
    rows = [(_name(graph, k), f"{graph.record(k).downloads:,}", graph.in_degree(k), graph.out_degree(k)) for k in hits]
    print(format_table(["model", "downloads", "parents", "children"], rows))


def cmd_info(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    key = _resolve(graph, args.model)
    rec = graph.record(key)
    print(f"{rec.model_id}{'' if rec.listed else '  [unlisted: referenced as a parent but not in the listing]'}")
    if rec.listed:
        print(format_table(["field", "value"], [
            ("author", rec.author), ("created", rec.created_at), ("downloads (30d)", f"{rec.downloads:,}"),
            ("likes", f"{rec.likes:,}"), ("task", rec.pipeline_tag), ("library", rec.library),
            ("license", f"{rec.license} ({rec.license_family.value})"),
        ]))
    parents = sorted(graph.parents_of(key))
    if not parents:
        print("\nParents: none declared, so this is a root model.")
    else:
        print(f"\nParents ({len(parents)}):")
    for p in parents:
        print(f"  {_name(graph, p)}  [{graph.relation(p, key).value}]")
    roots = sorted(graph.roots_of(key) - {key})
    if parents:
        print(f"\nRoot ancestors ({len(roots)}):" if roots else "\nRoot ancestors: none (every ancestor is in a cycle).")
    for r in roots:
        path = graph.lineage_path(r, key) or []
        print(f"  {_name(graph, r)}  ({len(path) - 1} hops): " + " -> ".join(_name(graph, k) for k in path))
    findings = analysis.license_findings_for(graph, key)
    if findings and rec.listed:
        print("\nDeclared license vs each root:")
        print(format_table(["root", "root license", "this model", "finding"],
                           [(r, lic, rec.license, f) for r, lic, f in findings]))
    desc = graph.descendants(key)
    kids = graph.children_of(key)
    by_rel = Counter(rel.value for rel in kids.values())
    print(f"\nDirect children: {len(kids):,} {dict(by_rel) if kids else ''}")
    print(f"Distinct descendants (all hops): {len(desc):,}")


def cmd_descendants(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    key = _resolve(graph, args.model)
    rels = [Relation(r) for r in args.relation] if args.relation else None
    found = graph.descendants(key, max_hops=args.hops, relations=rels)
    scope = f"within {args.hops} hops" if args.hops is not None else "at any depth"
    rel_note = f" via {', '.join(r.value for r in rels)} edges only" if rels else ""
    print(f"{len(found):,} distinct models derive from {_name(graph, key)} {scope}{rel_note}.\n")
    per_hop = Counter(found.values())
    print(format_table(["hops", "models"], [(h, f"{n:,}") for h, n in sorted(per_hop.items())]))
    ranked = sorted(found, key=lambda k: (found[k], -graph.record(k).downloads, k))[: args.limit]
    if ranked:
        print(f"\nFirst {len(ranked)} by hops, then downloads:")
        rows = []
        for k in ranked:
            kind = graph.node_kind(k)
            rows.append((found[k], _name(graph, k), kind.value if kind else "", f"{graph.record(k).downloads:,}",
                         graph.record(k).license))
        print(format_table(["hops", "model", "kind", "downloads", "license"], rows))


def cmd_leaderboard(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    rows = analysis.leaderboard(graph, top=args.top, roots_only=args.roots_only)
    print("Base models ranked by DISTINCT reach (BFS with a visited set).")
    print("'tree count' is what a tree-style sum over children reports. It counts derivation paths, so")
    print("merges are counted more than once (+); models below a cycle in the metadata are missed (-).\n")
    table = []
    for i, r in enumerate(rows, 1):
        tree = "cycle" if r.tree_count is None else analysis.format_count(r.tree_count)
        err = r.count_error
        infl = "" if err is None else ("0" if not err else ("+" if err > 0 else "") + analysis.format_count(err))
        table.append((i, r.model_id, f"{r.distinct_reach:,}", tree, infl, f"{r.direct_children:,}", r.license))
    print(format_table(["#", "model", "distinct reach", "tree count", "tree error", "children", "license"], table))


def cmd_relate(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    a, b = _resolve(graph, args.a), _resolve(graph, args.b)
    common = graph.common_ancestors(a, b)
    if not common:
        print(f"{_name(graph, a)} and {_name(graph, b)} share no declared lineage.")
        return
    print(f"Nearest common ancestor(s) of {_name(graph, a)} and {_name(graph, b)}:")
    for ca in common:
        print(f"\n  {_name(graph, ca.key)}  ({ca.hops_from_a} hops to A, {ca.hops_from_b} hops to B)")
        for target in (a, b):
            path = graph.lineage_path(ca.key, target) or [ca.key]
            print("    " + " -> ".join(_name(graph, k) for k in path))


def cmd_licenses(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    roots = [_resolve(graph, r) for r in args.roots] if args.roots else None
    rows = analysis.license_drift(graph, roots)[: args.top]
    print("Declared licenses of descendants compared with their root's license.")
    print("'permissive from restricted' = root has a vendor/non-commercial/copyleft license and the")
    print("descendant declares a permissive one. This compares metadata; it is not legal advice.\n")
    table = []
    for r in rows:
        share = f"{100 * r.permissive_share_of_declared:.1f}%" if r.root_family.is_restricted and r.declared else "n/a"
        table.append((graph.display_id(r.root), r.root_license, f"{r.descendants:,}", f"{r.no_license:,}",
                      f"{r.same_license:,}", f"{r.permissive_from_restricted:,}", f"{r.other_different:,}", share))
    print(format_table(["root", "root license", "descendants", "no license", "same", "permissive from restricted",
                        "other differs", "permissive share of declared"], table))


def cmd_quality(graph: LineageGraph, meta: dict, args: argparse.Namespace) -> None:
    report = meta.get("cleaning_report", {})
    if report:
        print("Cleaning decisions while building the snapshot (see SPEC.md, data contract):")
        print(format_table(["rule", "count"], [(k, f"{v:,}") for k, v in report.items()]))
    cycles = graph.cycles()
    print(f"\nCycles in declared lineage: {len(cycles)}")
    for comp in cycles[: args.limit]:
        print("  " + " <-> ".join(_name(graph, k) for k in comp))
    print("\nMost-referenced unlisted parent ids:")
    print(format_table(["unlisted id", "children declaring it"],
                       [(m, f"{n:,}") for m, n in analysis.top_placeholders(graph, args.limit)]))
    problems = graph.check_invariants()
    print(f"\nGraph invariants I1-I5: {'all hold' if not problems else f'{len(problems)} violations'}")


COMMANDS = {
    "stats": cmd_stats, "search": cmd_search, "info": cmd_info, "descendants": cmd_descendants,
    "leaderboard": cmd_leaderboard, "relate": cmd_relate, "licenses": cmd_licenses, "quality": cmd_quality,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lineagelens", description="Explore Hugging Face model lineage.")
    parser.add_argument("--snapshot", type=Path, default=None,
                        help="snapshot directory (default: $LINEAGELENS_SNAPSHOT or data/snapshot)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("stats", help="provenance and whole-graph statistics")
    p = sub.add_parser("search", help="find model ids containing TEXT")
    p.add_argument("text")
    p.add_argument("--limit", type=int, default=15)
    p = sub.add_parser("info", help="details, parents, roots and license check for one model")
    p.add_argument("model")
    p = sub.add_parser("descendants", help="everything derived from MODEL (BFS)")
    p.add_argument("model")
    p.add_argument("--hops", type=int, default=None, help="only models within this many hops")
    p.add_argument("--relation", action="append", choices=[r.value for r in Relation],
                   help="traverse only edges of this relation (repeatable)")
    p.add_argument("--limit", type=int, default=15, help="how many descendants to list")
    p = sub.add_parser("leaderboard", help="rank base models by distinct reach")
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--roots-only", action="store_true", help="only models with no declared parent")
    p = sub.add_parser("relate", help="nearest common ancestors of two models")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("licenses", help="declared-license drift from roots to descendants")
    p.add_argument("roots", nargs="*")
    p.add_argument("--top", type=int, default=15)
    p = sub.add_parser("quality", help="cleaning report, cycles and missing parents")
    p.add_argument("--limit", type=int, default=10)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "hops", None) is not None and args.hops < 0:
        print("error: --hops must be >= 0", file=sys.stderr)
        return 2
    try:
        graph, meta = load_snapshot(args.snapshot)
    except SnapshotError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    COMMANDS[args.command](graph, meta, args)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
