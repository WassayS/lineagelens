"""Download the Hugging Face Hub's public model listing into data/raw/.

Usage:
    python scripts/fetch_data.py                 # full crawl (resumable; about 1 hour)
    python scripts/fetch_data.py --max-pages 2   # quick check that the API is reachable

Optional: export HF_TOKEN=hf_... to use a free account's larger rate budget.
You only need this to rebuild the snapshot; the committed data/snapshot is
enough to run the tests and both interfaces.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lineagelens.crawl import HubClient, crawl_listing  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "raw", help="crawl directory")
    parser.add_argument("--max-pages", type=int, default=None, help="stop after this many pages (resume later)")
    parser.add_argument("--min-interval", type=float, default=0.6,
                        help="seconds between requests (0.6 s = 500 calls per 5 minutes)")
    args = parser.parse_args()
    import os
    client = HubClient(token=os.environ.get("HF_TOKEN"), min_interval=args.min_interval)
    state = crawl_listing(args.out, client=client, max_pages=args.max_pages)
    print(f"pages={state.get('pages')} rows={state.get('rows')} finished={state.get('finished_at')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
