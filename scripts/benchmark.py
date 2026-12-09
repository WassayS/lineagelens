"""Measure the DS&A decision: indexed graph + BFS vs flat table scanned per hop.

Usage:
    python scripts/benchmark.py [--snapshot DIR] [--out results] [--flat-budget 60]

Three experiments, all on the real snapshot:

  B1  Per-query cost. Models sampled from five reach buckets; each answered by
      both implementations; results must be identical (checked); wall time and
      edges examined recorded.
  B2  Table-size scaling. Three fixed query models; the table grows from 12.5%
      to 100% of the snapshot's edges (the queried families always included),
      showing which cost depends on the size of the data and which on the
      size of the answer.
  B3  Ranking every model with children (the leaderboard). The graph does one
      BFS per model; the flat table is run under a time budget and the number
      of models it finished is reported. Any total for the flat table beyond
      the budget is an explicitly labeled linear extrapolation.

Outputs: results/benchmark_queries.csv, results/benchmark_scaling.csv,
results/benchmark.json, results/figures/benchmark_*.png
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import figstyle  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from lineagelens.baseline import FlatLineageTable, tree_style_counts  # noqa: E402
from lineagelens.graph import LineageGraph, OpCounter  # noqa: E402
from lineagelens.snapshot import load_snapshot  # noqa: E402

BUCKETS = [(1, 9), (10, 99), (100, 999), (1_000, 9_999), (10_000, 10**9)]


def timed(fn, repeats: int = 1) -> tuple[float, object]:
    best, result = float("inf"), None
    for _ in range(repeats):
        t0 = time.perf_counter()
        result = fn()
        best = min(best, time.perf_counter() - t0)
    return best, result


def sample_queries(graph: LineageGraph, reach: dict[str, int], per_bucket: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    chosen = []
    for lo, hi in BUCKETS:
        pool = sorted(k for k, r in reach.items() if lo <= r <= hi and graph.record(k).listed)
        chosen.extend(rng.sample(pool, min(per_bucket, len(pool))))
    return chosen


def b1_queries(graph, table, queries, reach):
    rows = []
    for k in queries:
        t_graph, res_g = timed(lambda: graph.descendants(k), repeats=3)
        t_flat, res_f = timed(lambda: table.descendants(k))
        if res_g != res_f:
            raise AssertionError(f"implementations disagree on {k}")
        cg, cf = OpCounter(), OpCounter()
        graph.descendants(k, counter=cg)
        table.descendants(k, counter=cf)
        rows.append({"model": graph.display_id(k), "distinct_reach": reach[k],
                     "max_hops": max(res_g.values()) if res_g else 0,
                     "graph_seconds": t_graph, "flat_seconds": t_flat,
                     "graph_edges_examined": cg.edges_examined, "flat_edges_examined": cf.edges_examined,
                     "speedup": t_flat / t_graph if t_graph else None})
    return rows


def b2_scaling(graph, queries, fractions, seed):
    rng = random.Random(seed)
    edges = list(graph.edges())
    keep_always = set()
    for q in queries:
        cone = set(graph.descendants(q)) | {q}
        keep_always |= cone
    family = [e for e in edges if e[0] in keep_always]
    others = [e for e in edges if e[0] not in keep_always]
    rng.shuffle(others)
    rows = []
    for f in fractions:
        rows_f = family + others[: int(len(others) * f)]
        sub = LineageGraph()
        nodes = {p for p, _, _ in rows_f} | {c for _, c, _ in rows_f} | keep_always
        for n in nodes:
            sub.add_model(graph.record(n))
        for p, c, rel in rows_f:
            sub.add_edge(p, c, rel)
        table = FlatLineageTable(rows_f)
        for q in queries:
            t_graph, res_g = timed(lambda: sub.descendants(q), repeats=3)
            t_flat, res_f = timed(lambda: table.descendants(q))
            assert res_g == res_f == graph.descendants(q)
            rows.append({"model": graph.display_id(q), "fraction": f, "table_rows": len(rows_f),
                         "distinct_reach": len(res_g), "graph_seconds": t_graph, "flat_seconds": t_flat})
    return rows


def b3_ranking(graph, table, budget, seed):
    t_graph, reach = timed(lambda: graph.reach_all())
    t_tree, _ = timed(lambda: tree_style_counts(graph))
    order = sorted(reach)
    random.Random(seed).shuffle(order)
    done, t0 = 0, time.perf_counter()
    for k in order:
        if time.perf_counter() - t0 >= budget:
            break
        if len(table.descendants(k)) != reach[k]:
            raise AssertionError(f"flat ranking disagrees on {k}")
        done += 1
    elapsed = time.perf_counter() - t0
    finished = done == len(order)
    return {
        "models_ranked": len(order),
        "graph_seconds_all": round(t_graph, 3),
        "tree_style_seconds_all": round(t_tree, 3),
        "flat_budget_seconds": budget,
        "flat_models_finished": done,
        "flat_seconds_used": round(elapsed, 2),
        "flat_finished_all": finished,
        "flat_seconds_all_estimated_by_linear_extrapolation":
            None if finished or not done else round(elapsed / done * len(order), 1),
    }


def fig_queries(rows, path):
    fig, ax = plt.subplots(figsize=(8, 4.4))
    x = [r["distinct_reach"] for r in rows]
    ax.scatter(x, [r["flat_seconds"] for r in rows], s=36, color=figstyle.ORANGE,
               label="flat table, scanned per hop", edgecolor="white", linewidth=1, zorder=3)
    ax.scatter(x, [r["graph_seconds"] for r in rows], s=36, color=figstyle.BLUE,
               label="indexed graph, BFS", edgecolor="white", linewidth=1, zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("size of the answer: distinct descendants (log)")
    ax.set_ylabel("seconds per query (log)")
    ax.legend(loc="lower right", fontsize=9)
    ax.set_title("One descendant query, two data structures", pad=22)
    figstyle.subtitle(ax, "Graph cost tracks the size of the answer; the flat table pays a full scan per hop even for tiny answers")
    fig.savefig(path)
    plt.close(fig)


def fig_scaling(rows, path):
    fig, ax = plt.subplots(figsize=(8, 4.4))
    models = list(dict.fromkeys(r["model"] for r in rows))
    for impl, color, label in (("flat_seconds", figstyle.ORANGE, "flat table"),
                               ("graph_seconds", figstyle.BLUE, "indexed graph")):
        for j, m in enumerate(models):
            pts = [r for r in rows if r["model"] == m]
            ax.plot([p["table_rows"] for p in pts], [p[impl] for p in pts], color=color, marker="o", markersize=5,
                    linestyle=["-", "--", ":"][j % 3], label=f"{label}: {m} (reach {pts[0]['distinct_reach']:,})")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.xaxis.set_minor_formatter(plt.NullFormatter())
    ax.set_xticks(sorted({r["table_rows"] for r in rows}))
    ax.tick_params(axis="x", labelrotation=20, labelsize=8)
    ax.set_xlabel("rows in the lineage table (log)")
    ax.set_ylabel("seconds per query (log)")
    ax.legend(fontsize=7, loc="center left", bbox_to_anchor=(1.01, 0.5))
    ax.set_title("Same queries, growing data", pad=22)
    figstyle.subtitle(ax, "Answers are identical at every size; only the flat table slows down as unrelated rows are added")
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--per-bucket", type=int, default=6)
    parser.add_argument("--flat-budget", type=float, default=60.0, help="seconds allowed for the flat ranking")
    parser.add_argument("--seed", type=int, default=507)
    args = parser.parse_args()
    (args.out / "figures").mkdir(parents=True, exist_ok=True)
    figstyle.apply()

    graph, meta = load_snapshot(args.snapshot)
    table = FlatLineageTable.from_graph(graph)
    reach = graph.reach_all()
    queries = sample_queries(graph, reach, args.per_bucket, args.seed)
    print(f"B1: {len(queries)} queries on {len(table):,} edges")
    q_rows = b1_queries(graph, table, queries, reach)

    # B2 needs families that are a small part of the data (< 1% of edges), so
    # that growing the table means adding *unrelated* rows: small, middle, large.
    small = sorted((k for k in queries if 10 <= reach[k] and reach[k] * 100 <= len(table)), key=lambda k: reach[k])
    picks = [small[0], small[len(small) // 2], small[-1]] if len(small) >= 3 else small
    print("B2: scaling with", [graph.display_id(k) for k in picks])
    s_rows = b2_scaling(graph, picks, [1 / 16, 1 / 8, 1 / 4, 1 / 2, 1.0], args.seed)

    print(f"B3: ranking all models with children (flat budget {args.flat_budget}s)")
    ranking = b3_ranking(graph, table, args.flat_budget, args.seed)

    for name, rows in (("benchmark_queries.csv", q_rows), ("benchmark_scaling.csv", s_rows)):
        with open(args.out / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    speedups = [r["speedup"] for r in q_rows if r["speedup"]]
    report = {
        "machine": {"python": platform.python_version(), "platform": platform.platform(),
                    "processor": platform.processor() or platform.machine(), "cpu_count": os.cpu_count()},
        "snapshot_counts": meta.get("counts"),
        "B1_queries": {"n": len(q_rows), "all_results_identical": True,
                       "median_speedup": round(statistics.median(speedups), 1) if speedups else None,
                       "min_speedup": round(min(speedups), 1) if speedups else None,
                       "max_speedup": round(max(speedups), 1) if speedups else None,
                       "graph_seconds_max": round(max(r["graph_seconds"] for r in q_rows), 5),
                       "flat_seconds_min": round(min(r["flat_seconds"] for r in q_rows), 5)},
        "B2_scaling": {"queries": [graph.display_id(k) for k in picks], "all_results_identical": True},
        "B3_ranking": ranking,
    }
    with open(args.out / "benchmark.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")
    fig_queries(q_rows, args.out / "figures" / "benchmark_query_time.png")
    fig_scaling(s_rows, args.out / "figures" / "benchmark_table_scaling.png")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
