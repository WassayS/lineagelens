"""Write the measured numbers into README.md and SPEC.md.

Usage:
    python scripts/make_report.py

README.md and SPEC.md contain marker blocks:

    <!-- generated:NAME -->  ...  <!-- /generated:NAME -->

This script replaces each block's contents with text built from
results/summary.json, results/benchmark.json and the results CSVs, so every
number in the documentation comes from a file the analysis scripts produced.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load_json(name: str) -> dict:
    with open(RESULTS / name, encoding="utf-8") as fh:
        return json.load(fh)


def load_csv(name: str) -> list[dict]:
    with open(RESULTS / name, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def n(value) -> str:
    return f"{int(value):,}"


def pct(value) -> str:
    return f"{100 * float(value):.1f}%"


def secs(value) -> str:
    v = float(value)
    if v < 1e-3:
        return f"{v * 1e6:.0f} µs"
    if v < 1:
        return f"{v * 1e3:.1f} ms"
    if v < 120:
        return f"{v:.1f} s"
    if v < 7200:
        return f"{v / 60:.0f} minutes"
    return f"{v / 3600:.1f} hours"


def times(value) -> str:
    v = float(value)
    return f"{v:,.0f}×" if v >= 100 else f"{v:.1f}×"


def md_table(headers: list[str], rows: list[list[str]], align: str = "") -> str:
    align = align or "l" * len(headers)
    sep = ["---:" if a == "r" else "---" for a in align]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(sep) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def block_snapshot(s: dict) -> str:
    src = s["snapshot"]["source"] or {}
    g = s["graph"]
    cr = s["cleaning_report"] or {}
    rows = [
        ["Hub models crawled", n(cr.get("rows_read", 0) - cr.get("duplicate_rows", 0) - cr.get("rows_without_id", 0))],
        ["listed models with declared lineage (in the graph)", n(g["listed_models"])],
        ["lineage edges", n(g["edges"])],
        ["root models (no parent, at least one child)", n(g["listed_roots"])],
        ["models with two or more parents (merges)", n(g["models_with_2plus_parents"])],
        ["unlisted parent ids kept as placeholders", n(g["placeholders"])],
        ["cycles in declared metadata", n(g["cycles"])],
        ["longest derivation chain", f"{g['longest_chain_hops']} hops"],
    ]
    head = (f"Snapshot crawled from `{src.get('endpoint', '')}` between {src.get('crawl_started', '?')} and "
            f"{src.get('crawl_finished', '?')} ({n(src.get('pages', 0))} pages). Scope: {s['snapshot']['scope']}.\n\n")
    return head + md_table(["measure", "value"], rows, "lr")


def big(value) -> str:
    """Exact with separators below 10^12, otherwise 'about 1.2 × 10^29'."""
    v = int(value)
    if abs(v) < 10**12:
        return f"{v:,}"
    exponent = len(str(abs(v))) - 1
    return f"about {abs(v) / 10**exponent:.1f} × 10^{exponent}"


def block_findings(s: dict, b: dict) -> str:
    tc = s["tree_counting"]
    ld = s["license_drift"]
    g = s["graph"]
    r = s["reach"]
    b1 = b["B1_queries"]
    b3 = b["B3_ranking"]
    worst = tc["worst_over"][0]
    lines = []
    lines.append(
        f"**1. Counting lineage as a tree is wrong, sometimes astronomically.** The one-pass sum over children that "
        f"this project's pre-proposal planned counts derivation *paths*, not models. It is wrong for "
        f"{n(tc['models_wrong'])} of the {n(tc['models_compared'])} models with children ({pct(tc['share_wrong'])}), "
        f"including {tc['wrong_among_top_20_roots']} of the 20 largest root families. "
        f"Chains of merges multiply paths: for `{worst['model']}` it reports {big(worst['tree_count'])} "
        f"descendants where the true number is {n(worst['distinct_reach'])}. It also fails the other way: "
        f"{n(tc['models_undercounted'])} models are under-counted because {n(g['cycles'])} cycles in the declared "
        f"metadata ({n(g['models_in_or_after_cycles'])} models) cannot be ordered, so it silently treats them as "
        f"leaves. BFS with a visited set counts every model once and stops on cycles.")
    lines.append("")
    top = s["top_roots"][:10]
    lines.append(md_table(
        ["root model", "distinct reach (BFS)", "tree-style count", "license"],
        [[f"`{t['model']}`", n(t["distinct_reach"]),
          big(t["tree_count"]) if t["tree_count"] is not None else "cycle", t["license"] or ""] for t in top],
        "lrrl"))
    lines.append("")
    if ld.get("share_permissive_of_declared") is not None:
        lic = [row for row in load_csv("license_by_root_license.csv")
               if float(row["permissive_share_of_declared"]) > 0][:6]
        lines.append(
            f"**2. Derivatives often relabel a restricted license as a permissive one.** Across "
            f"{n(ld['restricted_roots_with_descendants'])} root models with a vendor, non-commercial or copyleft "
            f"license, {n(ld['declare_permissive'])} of the {n(ld['descendants_declaring_a_license'])} descendants "
            f"that declare any license ({pct(ld['share_permissive_of_declared'])}) declare a permissive one such as "
            f"Apache-2.0 or MIT instead. This compares metadata (counted once per root); it is not a legal finding.")
        lines.append("")
        lines.append(md_table(
            ["root license", "roots", "descendants", "declare a license", "declare permissive", "share"],
            [[f"`{row['root_license']}`", n(row["roots"]), n(row["descendants"]),
              n(int(row["descendants"]) - int(row["no_license"])), n(row["permissive_from_restricted"]),
              pct(row["permissive_share_of_declared"])] for row in lic], "lrrrrr"))
        lines.append("")
    gen = {int(k): v for k, v in g["generation_histogram"].items()}
    total = sum(gen.values())
    lines.append(
        f"**3. The family tree is wide and shallow, with a few extreme chains.** {pct(gen.get(1, 0) / total)} of models "
        f"are one hop from a root, and there are {n(r['closure_pairs'])} ancestor–descendant pairs in all "
        f"({r['closure_pairs_per_model']} per model). The longest declared chain, though, is "
        f"{g['longest_chain_hops']} hops, starting at `{g['longest_chain'][0]}`: "
        f"{g['longest_chain_relations'].get('merge', 0)} of its links are merges, and "
        f"{g['longest_chain_top_owner'][1]} of its models come from one account, a long series of iterative merges. "
        f"{n(g['placeholders'])} parent ids are declared but no longer listed; the most-referenced is "
        f"`{s['top_unlisted_parents'][0][0]}`, named as a parent by {n(s['top_unlisted_parents'][0][1])} models.")
    lines.append("")
    est = b3.get("flat_seconds_all_estimated_by_linear_extrapolation")
    lines.append(
        f"**4. The indexed graph is what makes these questions answerable.** One BFS per model ranks all "
        f"{n(b3['models_ranked'])} models with children in {secs(b3['graph_seconds_all'])}. "
        + (f"The flat table finished {n(b3['flat_models_finished'])} of them in a {secs(b3['flat_budget_seconds'])} "
           f"budget; a linear extrapolation puts the full ranking at about {secs(est)}. "
           if not b3["flat_finished_all"] else f"The flat table needed {secs(b3['flat_seconds_used'])}. ")
        + f"Per query, the median speed-up over {b1['n']} sampled queries was {times(b1['median_speedup'])} "
          f"(range {times(b1['min_speedup'])} to {times(b1['max_speedup'])}), "
          f"with identical answers every time.")
    return "\n".join(lines)


def block_evidence(s: dict, b: dict) -> str:
    q = load_csv("benchmark_queries.csv")
    sc = load_csv("benchmark_scaling.csv")
    q.sort(key=lambda r: int(r["distinct_reach"]))
    picks = [q[0], q[len(q) // 4], q[len(q) // 2], q[3 * len(q) // 4], q[-1]] if len(q) >= 5 else q
    lines = [f"Measured with `scripts/benchmark.py` on {b['machine']['platform']} ({b['machine']['cpu_count']} CPUs), "
             f"Python {b['machine']['python']}, single-threaded "
             f"(results/benchmark.json, results/benchmark_queries.csv).", ""]
    lines.append(md_table(
        ["query model", "distinct reach", "hops", "graph BFS", "flat table", "edges examined (graph / flat)"],
        [[f"`{r['model']}`", n(r["distinct_reach"]), r["max_hops"], secs(r["graph_seconds"]), secs(r["flat_seconds"]),
          f"{n(r['graph_edges_examined'])} / {n(r['flat_edges_examined'])}"] for r in picks], "lrrrrr"))
    lines.append("")
    models = list(dict.fromkeys(r["model"] for r in sc))
    rows = []
    for m in models:
        pts = [r for r in sc if r["model"] == m]
        rows.append([f"`{m}` (reach {n(pts[0]['distinct_reach'])})",
                     f"{n(pts[0]['table_rows'])} → {n(pts[-1]['table_rows'])}",
                     f"{secs(pts[0]['graph_seconds'])} → {secs(pts[-1]['graph_seconds'])}",
                     f"{secs(pts[0]['flat_seconds'])} → {secs(pts[-1]['flat_seconds'])}"])
    lines.append("Growing the table with unrelated rows (B2):")
    lines.append("")
    lines.append(md_table(["query", "table rows", "graph BFS", "flat table"], rows, "lrrr"))
    b3 = b["B3_ranking"]
    lines.append("")
    lines.append(
        f"Ranking every model with children (B3): graph {secs(b3['graph_seconds_all'])} for "
        f"{n(b3['models_ranked'])} BFS runs; tree-style count {secs(b3['tree_style_seconds_all'])} (fast, but wrong "
        f"for {n(s['tree_counting']['models_wrong'])} models); flat table "
        + (f"{n(b3['flat_models_finished'])} models in {secs(b3['flat_seconds_used'])} before its budget ran out "
           f"(about {secs(b3['flat_seconds_all_estimated_by_linear_extrapolation'])} for all, by linear extrapolation)."
           if not b3["flat_finished_all"] else f"{secs(b3['flat_seconds_used'])}."))
    return "\n".join(lines)


def block_cleaning(s: dict) -> str:
    cr = s["cleaning_report"] or {}
    labels = [
        ("rows_read", "rows read from the crawl"),
        ("duplicate_rows", "rule 2: duplicate rows dropped (model listed twice)"),
        ("rows_without_id", "rows without a usable id"),
        ("self_references", "rule 3: self-references dropped"),
        ("relation_conflicts", "rule 4: parents declared with two different explicit relations"),
        ("multi_license_models", "rule 8: models with several license tags (first kept)"),
        ("declared_edges", "declared parent links"),
        ("edges_exact_match", "  matched a listed id exactly"),
        ("edges_case_normalized", "  rule 1: matched only case-insensitively"),
        ("alias_resolved", "  rule 5: legacy bare id resolved to a canonical namespace"),
        ("alias_ambiguous", "  rule 5: legacy bare id matched several namespaces (not resolved)"),
        ("dangling_edges", "  rule 6: parent not listed (kept as placeholder)"),
        ("placeholders", "distinct unlisted parent ids"),
        ("isolated_models", "rule 7: listed models with no lineage (not stored)"),
        ("models_in_graph", "models in the graph (listed + placeholders)"),
        ("edges_in_graph", "edges in the graph"),
    ]
    return md_table(["cleaning step", "count"], [[label, n(cr.get(k, 0))] for k, label in labels], "lr")


def replace_block(text: str, name: str, body: str) -> str:
    pattern = re.compile(rf"(<!-- generated:{name} -->\n).*?(\n<!-- /generated:{name} -->)", re.S)
    if not pattern.search(text):
        raise SystemExit(f"marker block '{name}' not found")
    return pattern.sub(lambda m: m.group(1) + body + m.group(2), text)


def main() -> int:
    try:
        s, b = load_json("summary.json"), load_json("benchmark.json")
    except FileNotFoundError as err:
        print(f"error: {err}; run scripts/analyze.py and scripts/benchmark.py first", file=sys.stderr)
        return 2
    blocks = {
        "README.md": {"snapshot": block_snapshot(s), "findings": block_findings(s, b)},
        "SPEC.md": {"cleaning": block_cleaning(s), "evidence": block_evidence(s, b),
                    "spec-snapshot": block_snapshot(s)},
    }
    for filename, parts in blocks.items():
        path = ROOT / filename
        text = path.read_text(encoding="utf-8")
        for name, body in parts.items():
            text = replace_block(text, name, body)
        path.write_text(text, encoding="utf-8")
        print(f"updated {filename}: {', '.join(parts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
