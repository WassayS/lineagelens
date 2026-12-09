# LineageLens

**A family tree of open AI models.** Most models on the Hugging Face Hub are not trained from scratch. They are fine-tunes, adapters, quantizations or merges of a few base models, and each model card can declare its parents in a `base_model` field. LineageLens crawls those declarations, builds a lineage graph, and answers questions a table of models cannot:

- What was derived from a base model, within *k* hops? Which base models reach the most models?
- How are two models related, and through which common ancestor?
- Do derivatives keep their base model's license, or do they relabel a restricted license as a permissive one?
- How clean is the self-reported lineage metadata (cycles, missing parents)?

SI 507 capstone project by Wassay Sajjad. The contract is in **[SPEC.md](SPEC.md)**; AI use is documented in **[AI_LOG.md](AI_LOG.md)**.

## Quick start

Requires Python 3.10 or newer. The real data snapshot (about a million models, 32 MB) is committed in `data/snapshot/`, so no download is needed.

```bash
git clone https://github.com/WassayS/lineagelens.git
cd lineagelens
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest                               # run the test suite (170 tests, under a minute)
python -m lineagelens stats          # command-line interface
streamlit run app/streamlit_app.py   # web interface, opens http://localhost:8501
```

Every command first loads the snapshot of about a million models, which takes roughly 5–15 seconds depending on the machine. The app's first page load also computes whole-graph statistics (20–40 seconds); after that, every interaction is cached and fast.

The `lineagelens` package itself uses only the standard library. `requirements.txt` adds Streamlit (interface), matplotlib (figures), pytest (tests) and certifi (TLS certificates for the crawler on macOS).

## Screenshots

| Overview | Reach leaderboard | Model explorer |
|---|---|---|
| ![Overview tab](docs/screenshots/overview.png) | ![Reach leaderboard tab](docs/screenshots/leaderboard.png) | ![Model explorer tab](docs/screenshots/explorer.png) |

## Ways to explore the data

| Question | Command line | Streamlit tab |
|---|---|---|
| Overview of the whole graph | `python -m lineagelens stats` | Overview |
| Find a model id | `python -m lineagelens search qwen2.5-7b` | (search box on every tab) |
| One model: metadata, parents, roots, license check | `python -m lineagelens info meta-llama/Llama-3.1-8B-Instruct` | Model explorer |
| Everything derived from a model within *k* hops (BFS) | `python -m lineagelens descendants meta-llama/Llama-3.1-8B --hops 2 --relation quantized` | Descendants (BFS) |
| Base models ranked by distinct reach vs tree-style count | `python -m lineagelens leaderboard --top 15 --roots-only` | Reach leaderboard |
| Nearest common ancestor of two models | `python -m lineagelens relate NousResearch/Hermes-3-Llama-3.1-8B dphn/Dolphin3.0-Llama3.1-8B` | Relate two models |
| License drift from roots to descendants | `python -m lineagelens licenses --top 15` | License drift |
| Cleaning report, cycles, missing parents | `python -m lineagelens quality` | Data quality |

Every command accepts `--snapshot DIR` to use another snapshot, and so does the app through the `LINEAGELENS_SNAPSHOT` environment variable.

## Results

<!-- generated:snapshot -->
Snapshot crawled from `https://huggingface.co/api/models` between 2026-12-09T04:30:53Z and 2026-12-09T05:04:32Z (3,312 pages). Scope: every model on the Hub listing that declares a base model or is declared as one.

| measure | value |
| --- | ---: |
| Hub models crawled | 3,311,815 |
| listed models with declared lineage (in the graph) | 1,013,702 |
| lineage edges | 1,005,255 |
| root models (no parent, at least one child) | 43,237 |
| models with two or more parents (merges) | 17,157 |
| unlisted parent ids kept as placeholders | 5,331 |
| cycles in declared metadata | 11 |
| longest derivation chain | 151 hops |
<!-- /generated:snapshot -->

<!-- generated:findings -->
**1. Counting lineage as a tree is wrong, sometimes astronomically.** The one-pass sum over children that this project's pre-proposal planned counts derivation *paths*, not models. It is wrong for 4,046 of the 97,306 models with children (4.2%), including 17 of the 20 largest root families. Chains of merges multiply paths: for `meta-llama/Meta-Llama-3-8B` it reports about 5.5 × 10^29 descendants where the true number is 10,229. It also fails the other way: 46 models are under-counted because 11 cycles in the declared metadata (129 models) cannot be ordered, so it silently treats them as leaves. BFS with a visited set counts every model once and stops on cycles.

| root model | distinct reach (BFS) | tree-style count | license |
| --- | ---: | ---: | --- |
| `black-forest-labs/FLUX.1-dev` | 43,678 | 43,681 | other |
| `Qwen/Qwen1.5-0.5B` | 32,561 | 32,561 | other |
| `Qwen/Qwen1.5-1.8B` | 30,658 | 30,658 | other |
| `google/gemma-2b` | 24,119 | 24,119 | gemma |
| `Qwen/Qwen2.5-7B` | 24,033 | 27,140 | apache-2.0 |
| `meta-llama/Llama-3.1-8B` | 22,132 | about 6.4 × 10^27 | llama3.1 |
| `distilbert/distilbert-base-uncased` | 13,995 | 13,996 | apache-2.0 |
| `Qwen/Qwen2.5-1.5B` | 12,185 | 12,538 | apache-2.0 |
| `Qwen/Qwen3-4B-Instruct-2507` | 11,922 | 12,355 | apache-2.0 |
| `stabilityai/stable-diffusion-xl-base-1.0` | 11,656 | 11,679 | openrail++ |

**2. Derivatives often relabel a restricted license as a permissive one.** Across 4,820 root models with a vendor, non-commercial or copyleft license, 48,137 of the 140,843 descendants that declare any license (34.2%) declare a permissive one such as Apache-2.0 or MIT instead. This compares metadata (counted once per root); it is not a legal finding.

| root license | roots | descendants | declare a license | declare permissive | share |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gemma` | 281 | 76,270 | 26,406 | 11,341 | 43.0% |
| `llama3` | 341 | 44,497 | 19,627 | 9,043 | 46.1% |
| `cc-by-nc-4.0` | 1,473 | 40,285 | 19,314 | 6,304 | 32.6% |
| `llama3.1` | 193 | 39,494 | 21,402 | 8,937 | 41.8% |
| `llama3.2` | 144 | 22,457 | 14,857 | 6,246 | 42.0% |
| `llama2` | 666 | 13,441 | 8,188 | 1,218 | 14.9% |

**3. The family tree is wide and shallow, with a few extreme chains.** 62.8% of models are one hop from a root, and there are 2,396,510 ancestor–descendant pairs in all (2.352 per model). The longest declared chain, though, is 151 hops, starting at `meta-llama/Meta-Llama-3-8B`: 141 of its links are merges, and 128 of its models come from one account, a long series of iterative merges. 5,331 parent ids are declared but no longer listed; the most-referenced is `runwayml/stable-diffusion-v1-5`, named as a parent by 3,408 models.

**4. The indexed graph is what makes these questions answerable.** One BFS per model ranks all 97,355 models with children in 1.4 s. The flat table finished 480 of them in a 60.0 s budget; a linear extrapolation puts the full ranking at about 3.4 hours. Per query, the median speed-up over 30 sampled queries was 2,570× (range 16.4× to 67,213×), with identical answers every time.
<!-- /generated:findings -->

| | |
|---|---|
| ![Largest families counted two ways](results/figures/leaderboard_distinct_vs_tree.png) | ![License drift](results/figures/license_drift.png) |
| ![Query time vs answer size](results/figures/benchmark_query_time.png) | ![Query time vs table size](results/figures/benchmark_table_scaling.png) |
| ![Generations](results/figures/generations.png) | ![Relations](results/figures/relations.png) |

All numbers above are generated. `scripts/analyze.py` and `scripts/benchmark.py` write `results/*.json` and `results/*.csv`, and `scripts/make_report.py` copies the numbers into this README and SPEC.md.

## How it works

1. **Crawl** (`lineagelens/crawl.py`). The crawler pages through `GET https://huggingface.co/api/models` and asks for each model's tags and metadata. It is resumable, rate-limited and needs no third-party library.
2. **Clean** (`lineagelens/ingest.py`). It parses `base_model:<relation>:<parent>` and `license:<name>` tags and applies eight counted cleaning rules: case-insensitive ids, duplicates, self-references, relation conflicts, legacy aliases (`gpt2` → `openai-community/gpt2`), placeholders for unlisted parents, isolated models and multiple licenses.
3. **Freeze** (`lineagelens/snapshot.py`). The cleaned graph is written to `data/snapshot/` as sorted CSVs with SHA-256 checksums. Loading rejects a corrupted snapshot.
4. **Query** (`lineagelens/graph.py`). `LineageGraph` keeps a parent→children map and a child→parents map and answers everything with breadth-first search and a visited set. Tarjan's algorithm finds cycles in the declared metadata.
5. **Compare** (`lineagelens/baseline.py`). The straightforward alternative keeps the flat (parent, child) table and counts lineage as a tree. It is kept in the code so the tests and benchmarks can show what goes wrong without the graph: answers are slow on the flat table and wrong under tree counting. SPEC.md section 3 has the argument and the complexity table.

## Tests

`pytest` runs 170 tests (doctests included) in under a minute, most of it spent loading the real snapshot once for the falsification tests. Highlights:

- **Discriminating tests** (`tests/test_mutants.py`). Five plausible broken implementations must each be caught:
  - depth-limited DFS that misses models within *k* hops;
  - an off-by-one hop limit;
  - tree-style summing;
  - relation filtering applied after traversal;
  - BFS without a visited set, which loops forever on cyclic metadata.
- **Independent oracles** (`tests/test_baseline.py`). Three implementations that share no code must agree on random merge-heavy graphs. A property test proves the tree-style count equals the number of derivation *paths*.
- **Complexity, tested without a clock** (`tests/test_complexity.py`). Operation counts show a graph query's cost does not change when 10,000 unrelated edges are added, while the flat table's cost grows linearly.
- **The falsification line** (`tests/test_falsification.py`). Checks the committed real snapshot against an oracle that reads `edges.csv.gz` with nothing but the `csv` module. Running it on real data also caught a failure the design had not anticipated: the tree-style alternative *under*-counts families that reach a cycle in the metadata. That case now has its own test, and SPEC.md documents it.
- **Ingestion, snapshots, crawler, CLI and app.** Every cleaning rule is counted. Snapshots are byte-identical on rebuild, and corrupted files are rejected. The crawler's pagination, resume and rate-limit retries are tested against a fake server. Every CLI command is run, and the Streamlit app is rendered headlessly with `streamlit.testing`.

## Rebuilding the data (optional)

```bash
python scripts/fetch_data.py --max-pages 2   # quick check that the Hub API is reachable
python scripts/fetch_data.py                 # full crawl into data/raw/ (resumable; roughly an hour)
python scripts/build_snapshot.py             # clean + write data/snapshot/
python scripts/analyze.py                    # results/summary.json, CSVs, figures
python scripts/benchmark.py                  # results/benchmark*.{json,csv}, figures
python scripts/make_report.py                # copy the numbers into README.md and SPEC.md
```

Set `HF_TOKEN` to use a free Hugging Face account's larger rate budget. A new crawl produces a newer snapshot, so the numbers will differ.

## Repository layout

```
lineagelens/          the package (standard library only)
  model.py            ModelRecord, Relation, license families (invariants in docstrings)
  graph.py            LineageGraph: indexed DAG, BFS, Tarjan, Kahn   <- the DS&A decision
  baseline.py         FlatLineageTable + tree-style counting           <- the alternative
  ingest.py           raw API rows -> cleaned graph + CleaningReport
  crawl.py            resumable Hub listing crawler
  snapshot.py         checksummed CSV snapshots
  analysis.py         leaderboard, double counting, license drift, summaries
  cli.py              python -m lineagelens ...
app/streamlit_app.py  Streamlit interface (seven views)
scripts/              fetch, build, analyze, benchmark, make_report
data/snapshot/        the committed real snapshot
results/              generated numbers and figures
tests/                pytest suite, fixtures, mutants
docs/screenshots/     app screenshots used in this README
SPEC.md  AI_LOG.md
```

## Data, licenses and related work

- **Data.** Model metadata comes from the public Hugging Face Hub API (see the Hub's terms of service). Lineage is what model cards *declare*; LineageLens does not verify it against model weights.
- **License comparison.** The license comparison compares declared license identifiers. It is not legal advice.
- **Code license.** MIT ([LICENSE](LICENSE)).
- **Related work.** A November 2026 preprint by Akil Hassane, *"Who Seeds Open AI? A Census of 3.27 Million Hugging Face Models"* (code at github.com/akilhassane/open-model-lineage), builds a similar family tree from the same `base_model` tags to study which organizations and countries seed the ecosystem. LineageLens was built independently; that repository's graph-building script was read only to confirm the format of the Hub's `base_model:` tags. LineageLens focuses on a different question: which data structure and algorithm give correct, efficient answers. Distinct reach vs path counting, *k*-hop correctness, cycle handling and license drift per family are where it differs.
