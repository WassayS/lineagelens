"""Build the committed snapshot (data/snapshot/) from a crawl in data/raw/.

Usage:
    python scripts/build_snapshot.py                       # every model with declared lineage
    python scripts/build_snapshot.py --top-families 50     # the 50 largest families only

Steps: parse every raw row, apply the cleaning rules in lineagelens.ingest,
optionally keep only the largest families, write sorted checksummed CSVs plus
meta.json (provenance, scope, cleaning report), and save a small verbatim sample
of raw rows to tests/fixtures/real_rows.jsonl for the ingestion tests.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lineagelens.crawl import API_URL, EXPAND_FIELDS, RawRows, iter_raw_rows  # noqa: E402
from lineagelens.ingest import build_graph, restrict_to_families  # noqa: E402
from lineagelens.snapshot import write_snapshot  # noqa: E402


def sample_real_rows(raw_dir: Path, out: Path, k: int = 400, seed: int = 507) -> None:
    """Reservoir-sample k raw rows that declare a base model, verbatim, for tests."""
    rng = random.Random(seed)
    reservoir: list[dict] = []
    seen = 0
    for row in iter_raw_rows(raw_dir):
        if not any(isinstance(t, str) and t.startswith("base_model:") for t in row.get("tags") or []):
            continue
        seen += 1
        if len(reservoir) < k:
            reservoir.append(row)
        else:
            j = rng.randrange(seen)
            if j < k:
                reservoir[j] = row
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        for row in sorted(reservoir, key=lambda r: str(r.get("id") or r.get("modelId") or "")):
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "snapshot")
    parser.add_argument("--sample-out", type=Path, default=ROOT / "tests" / "fixtures" / "real_rows.jsonl",
                        help="where to save the verbatim sample of raw rows used by the ingestion tests")
    parser.add_argument("--top-families", type=int, default=None,
                        help="keep only the N listed roots with the largest distinct reach (and their families)")
    args = parser.parse_args()

    state_path = args.raw / "crawl_state.json"
    if not state_path.exists():
        print(f"error: no crawl at {args.raw}; run scripts/fetch_data.py first", file=sys.stderr)
        return 2
    state = json.loads(state_path.read_text())
    if not state.get("finished_at"):
        print("warning: the crawl is not finished; building from the pages fetched so far", file=sys.stderr)

    graph, report = build_graph(RawRows(args.raw))
    scope = "every model on the Hub listing that declares a base model or is declared as one"
    if args.top_families:
        roots = [k for k in graph.root_keys() if graph.record(k).listed]
        reach = graph.reach_all(roots)
        chosen = sorted(roots, key=lambda k: (-reach[k], k))[: args.top_families]
        graph = restrict_to_families(graph, chosen)
        scope = (f"the {args.top_families} root models with the largest distinct reach, every model "
                 f"descending from them, and every ancestor of those models")

    meta = {
        "description": "Hugging Face Hub model lineage (base_model tags)",
        "scope": scope,
        "source": {
            "endpoint": API_URL,
            "expand": list(EXPAND_FIELDS),
            "crawl_started": state.get("started_at"),
            "crawl_finished": state.get("finished_at"),
            "pages": state.get("pages"),
            "rows": state.get("rows"),
            "terms": "Public model metadata from the Hugging Face Hub API; see https://huggingface.co/terms-of-service",
        },
        "cleaning_report": report.as_dict(),
    }
    write_snapshot(graph, args.out, meta)
    for name in ("models.csv.gz", "edges.csv.gz"):
        size_mb = (args.out / name).stat().st_size / 1e6
        print(f"{name}: {size_mb:.1f} MB")
        if size_mb > 90:
            print(f"warning: {name} is over 90 MB; GitHub rejects files over 100 MB. "
                  "Rebuild with --top-families N to keep the largest families only.", file=sys.stderr)
    sample_real_rows(args.raw, args.sample_out)
    print(json.dumps({"models": len(graph), "edges": graph.num_edges, **report.as_dict()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
