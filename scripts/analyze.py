"""Compute every number and figure reported in README.md and SPEC.md.

Usage:
    python scripts/analyze.py [--snapshot DIR] [--out results]

Outputs (all regenerated from the snapshot, nothing typed by hand):
    results/summary.json                 headline numbers, cleaning report, double-counting summary
    results/leaderboard.csv              top models by distinct reach, with tree-style counts
    results/license_drift.csv            every root's license comparison
    results/license_by_root_license.csv  the same, aggregated by the root's license id
    results/figures/*.png                the four analysis figures
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import figstyle  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from lineagelens import analysis  # noqa: E402
from lineagelens.baseline import tree_style_counts  # noqa: E402
from lineagelens.snapshot import load_snapshot  # noqa: E402


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def fig_leaderboard(rows, path: Path, n: int = 12) -> None:
    rows = rows[:n][::-1]
    fig, ax = plt.subplots(figsize=(9, 0.42 * n + 1.4))
    y = range(len(rows))
    h = 0.38
    # Tree-style counts reach 10^29 on real data: plot as floats on a log axis.
    ax.barh([i + h / 2 for i in y], [float(r.distinct_reach) for r in rows], height=h, color=figstyle.BLUE,
            label="distinct reach (BFS + visited set)")
    ax.barh([i - h / 2 for i in y], [float(r.tree_count or 0) for r in rows], height=h, color=figstyle.ORANGE,
            label="tree-style count (sum over children)")
    ax.set_yticks(list(y), [r.model_id for r in rows], fontsize=8.5)
    ax.set_xscale("log")
    ax.set_xlabel("models derived from it (log scale)")
    top = max(float(max(r.tree_count or 0, r.distinct_reach)) for r in rows)
    ax.set_xlim(left=1e3, right=top * 1e5)
    for i, r in enumerate(rows):
        if r.tree_count and r.count_error:
            ratio = r.tree_count / r.distinct_reach
            text = f"{r.count_error:+,}" if ratio < 1000 else f"×{ratio:.0e}".replace("e+", "e")
            ax.text(float(max(r.tree_count, r.distinct_reach)) * 2, i - h / 2, text,
                    va="center", fontsize=8, color=figstyle.INK_2)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", fontsize=8.5)
    ax.set_title("The largest model families, counted two ways", pad=22)
    figstyle.subtitle(ax, "Tree-style counting counts derivation paths, and chains of merges multiply them (labels: excess, or ratio when huge)")
    fig.savefig(path)
    plt.close(fig)


def fig_generations(hist: dict[int, int], path: Path, cap: int = 10) -> None:
    gens = sorted(hist)
    labels = [str(g) for g in gens if g < cap] + [f"{cap}+"]
    values = [hist[g] for g in gens if g < cap] + [sum(v for g, v in hist.items() if g >= cap)]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.bar(labels, values, color=figstyle.BLUE, width=0.7)
    ax.set_yscale("log")
    ax.set_ylim(top=max(values) * 4)
    ax.set_xlabel("generation (shortest hops from a root model)")
    ax.set_ylabel("models (log scale)")
    ax.grid(axis="x", visible=False)
    for x, v in zip(labels, values):
        ax.text(x, v * 1.2, f"{v / 1000:.0f}k" if v >= 10_000 else f"{v:,}", ha="center", fontsize=8,
                color=figstyle.INK_2)
    ax.set_title("How deep do derivation chains go?", pad=22)
    figstyle.subtitle(ax, f"Models by generation (shortest distance from any root); deepest generation: {max(gens)}")
    fig.savefig(path)
    plt.close(fig)


def fig_relations(relations: dict[str, int], path: Path) -> None:
    items = sorted(relations.items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(7.5, 3))
    ax.barh([k for k, _ in items], [v for _, v in items], color=figstyle.BLUE, height=0.6)
    total = sum(relations.values())
    for k, v in items:
        ax.text(v, k, f"  {v:,} ({100 * v / total:.1f}%)", va="center", fontsize=8.5, color=figstyle.INK_2)
    ax.set_xlabel("lineage edges")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(relations.values()) * 1.3)
    ax.set_title("How models are derived from their parents", pad=22)
    figstyle.subtitle(ax, "Edges by the relation declared in the base_model tag")
    fig.savefig(path)
    plt.close(fig)


def fig_license(rows, graph, path: Path, n: int = 12) -> None:
    rows = rows[:n][::-1]
    parts = [("same_license", "same license as root", figstyle.BLUE),
             ("permissive_from_restricted", "permissive, root restricted", figstyle.ORANGE),
             ("other_different", "other different license", figstyle.AQUA),
             ("no_license", "no license declared", figstyle.GRAY)]
    fig, ax = plt.subplots(figsize=(9.5, 0.42 * n + 1.6))
    left = [0.0] * len(rows)
    for attr, label, color in parts:
        vals = [getattr(r, attr) / r.descendants if r.descendants else 0 for r in rows]
        ax.barh(range(len(rows)), vals, left=left, color=color, label=label, height=0.62,
                edgecolor="white", linewidth=1)
        left = [a + b for a, b in zip(left, vals)]
    ax.set_yticks(range(len(rows)),
                  [f"{graph.display_id(r.root)}  [{r.root_license}, n={r.descendants:,}]" for r in rows], fontsize=8)
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{100 * v:.0f}%"))
    ax.set_xlabel("share of listed descendants")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.12), ncol=4, fontsize=8)
    ax.set_title("Do derivatives keep their base model's license?", pad=22)
    figstyle.subtitle(ax, "Largest families whose root declares a vendor, non-commercial or copyleft license")
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    figs = args.out / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    figstyle.apply()

    t0 = time.perf_counter()
    graph, meta = load_snapshot(args.snapshot)
    t_load = time.perf_counter() - t0

    t0 = time.perf_counter()
    reach = graph.reach_all()
    t_reach = time.perf_counter() - t0
    t0 = time.perf_counter()
    tree = tree_style_counts(graph)
    t_tree = time.perf_counter() - t0

    summary = analysis.summarize(graph)
    infl = analysis.inflation_summary(reach, tree, worst=15)
    board = analysis.leaderboard(graph, top=50, reach=reach, tree=tree)
    root_board = analysis.leaderboard(graph, top=50, roots_only=True, reach=reach, tree=tree)
    drift = analysis.license_drift(graph)

    write_csv(args.out / "leaderboard.csv",
              ["rank", "model_id", "distinct_reach", "tree_count", "tree_count_error", "direct_children", "license", "is_root"],
              [[i, r.model_id, r.distinct_reach, r.tree_count, r.count_error, r.direct_children, r.license or "",
                int(graph.in_degree(r.key) == 0)] for i, r in enumerate(board, 1)])
    write_csv(args.out / "license_drift.csv",
              ["root", "root_license", "root_family", "descendants", "no_license", "same_license",
               "permissive_from_restricted", "other_different", "permissive_share_of_declared"],
              [[graph.display_id(r.root), r.root_license or "", r.root_family.value, r.descendants, r.no_license,
                r.same_license, r.permissive_from_restricted, r.other_different,
                round(r.permissive_share_of_declared, 4)] for r in drift if r.descendants])

    by_license: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for r in drift:
        if not r.descendants:
            continue
        acc = by_license[r.root_license or "(none)"]
        for i, v in enumerate([1, r.descendants, r.no_license, r.same_license,
                               r.permissive_from_restricted, r.other_different]):
            acc[i] += v
    lic_rows = sorted(by_license.items(), key=lambda kv: -kv[1][1])
    write_csv(args.out / "license_by_root_license.csv",
              ["root_license", "roots", "descendants", "no_license", "same_license",
               "permissive_from_restricted", "other_different", "permissive_share_of_declared"],
              [[lic, *v, round(v[4] / (v[1] - v[2]), 4) if v[1] - v[2] else 0] for lic, v in lic_rows])

    restricted = [r for r in drift if r.root_family.is_restricted and r.descendants]
    restricted_declared = sum(r.declared for r in restricted)
    restricted_permissive = sum(r.permissive_from_restricted for r in restricted)

    result = {
        "snapshot": {"description": meta.get("description"), "scope": meta.get("scope"),
                     "source": meta.get("source"), "counts": meta.get("counts")},
        "cleaning_report": meta.get("cleaning_report"),
        "graph": {
            "listed_models": summary.listed_models, "placeholders": summary.placeholders,
            "edges": summary.edges, "edges_by_relation": summary.relations,
            "listed_roots": summary.listed_roots, "models_with_2plus_parents": summary.merge_children,
            "cycles": summary.cycles, "models_in_or_after_cycles": summary.nodes_blocked_by_cycles,
            "generation_histogram": summary.generation_histogram,
            "longest_chain_hops": max(len(summary.longest_chain) - 1, 0),
            "longest_chain": [graph.display_id(k) for k in summary.longest_chain],
            "longest_chain_relations": dict(Counter(
                graph.relation(p, c).value for p, c in zip(summary.longest_chain, summary.longest_chain[1:]))),
            "longest_chain_top_owner": list(Counter(
                graph.record(k).owner for k in summary.longest_chain).most_common(1)[0])
            if summary.longest_chain else None,
            "cycle_members": [[graph.display_id(k) for k in comp] for comp in graph.cycles()],
        },
        "reach": {
            "models_with_children": len(reach),
            "closure_pairs": sum(reach.values()),
            "closure_pairs_per_model": round(sum(reach.values()) / max(len(graph), 1), 3),
            "seconds_reach_all": round(t_reach, 3), "seconds_tree_counts": round(t_tree, 3),
            "seconds_load_snapshot": round(t_load, 3),
        },
        "tree_counting": {
            "models_compared": infl.compared,
            "models_overcounted": infl.overcounted, "models_undercounted": infl.undercounted,
            "models_wrong": infl.wrong, "share_wrong": round(infl.share_wrong, 4),
            "sum_true_reach": infl.total_true, "sum_tree_counts": infl.total_tree,
            "worst_over": [{"model": graph.display_id(k), "distinct_reach": t, "tree_count": c,
                            "ratio": round(c / t, 3) if t else None} for k, t, c in infl.worst_over],
            "worst_under": [{"model": graph.display_id(k), "distinct_reach": t, "tree_count": c}
                            for k, t, c in infl.worst_under],
            "wrong_among_top_20_roots": sum(1 for r in root_board[:20] if r.count_error),
        },
        "license_drift": {
            "restricted_roots_with_descendants": len(restricted),
            "their_descendants": sum(r.descendants for r in restricted),
            "descendants_declaring_a_license": restricted_declared,
            "declare_permissive": restricted_permissive,
            "share_permissive_of_declared": round(restricted_permissive / restricted_declared, 4)
            if restricted_declared else None,
            "note": "Descendants of several roots are counted once per root.",
        },
        "top_roots": [{"model": r.model_id, "distinct_reach": r.distinct_reach, "tree_count": r.tree_count,
                       "license": r.license} for r in root_board[:20]],
        "top_unlisted_parents": analysis.top_placeholders(graph, 20),
    }
    with open(args.out / "summary.json", "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
        fh.write("\n")

    fig_leaderboard(root_board, figs / "leaderboard_distinct_vs_tree.png")
    fig_generations(summary.generation_histogram, figs / "generations.png")
    fig_relations(summary.relations, figs / "relations.png")
    fig_license([r for r in restricted if r.declared], graph, figs / "license_drift.png")

    print(json.dumps({k: result[k] for k in ("graph", "reach", "tree_counting", "license_drift")}, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
