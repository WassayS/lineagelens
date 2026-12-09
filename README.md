# LineageLens

**A family tree of open AI models.** Most models on the Hugging Face Hub are not trained from scratch. They are fine-tunes, adapters, quantizations or merges of a few base models, and each model card can declare its parents in a `base_model` field. LineageLens crawls those declarations, builds a lineage graph, and answers questions a table of models cannot:

- What was derived from a base model, within *k* hops? Which base models reach the most models?
- How are two models related, and through which common ancestor?
- Do derivatives keep their base model's license, or do they relabel a restricted license as a permissive one?
- How clean is the self-reported lineage metadata (cycles, missing parents)?

SI 507 capstone project by Wassay Sajjad. The contract is in **[SPEC.md](SPEC.md)**, and the build log of all AI assistance is in **[AI_LOG.md](AI_LOG.md)**.

## Quick start

Requires Python 3.10 or newer. The real data snapshot is committed in `data/snapshot/`, so no download is needed.

```bash
git clone <this repository URL> lineagelens
cd lineagelens
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest                               # run the test suite
python -m lineagelens stats          # command-line interface
streamlit run app/streamlit_app.py   # web interface, opens http://localhost:8501
```

The `lineagelens` package itself uses only the standard library. `requirements.txt` adds Streamlit (interface), matplotlib (figures) and pytest (tests).

## Ways to explore the data

| Question | Command line | Streamlit tab |
|---|---|---|
| Overview of the whole graph | `python -m lineagelens stats` | Overview |
| Find a model id | `python -m lineagelens search qwen2.5-7b` | (search box on every tab) |
| One model: metadata, parents, roots, license check | `python -m lineagelens info meta-llama/Llama-3.1-8B-Instruct` | Model explorer |
| Everything derived from a model within *k* hops (BFS) | `python -m lineagelens descendants meta-llama/Llama-3.1-8B --hops 2 --relation quantized` | Descendants (BFS) |
| Base models ranked by distinct reach vs tree-style count | `python -m lineagelens leaderboard --top 15 --roots-only` | Reach leaderboard |
| Nearest common ancestor of two models | `python -m lineagelens relate <model A> <model B>` | Relate two models |
| License drift from roots to descendants | `python -m lineagelens licenses --top 15` | License drift |
| Cleaning report, cycles, missing parents | `python -m lineagelens quality` | Data quality |

Every command accepts `--snapshot DIR` to use another snapshot, and so does the app through the `LINEAGELENS_SNAPSHOT` environment variable.

## Results

<!-- generated:snapshot -->
*(Filled in by `scripts/make_report.py` once a real snapshot has been built.)*
<!-- /generated:snapshot -->

<!-- generated:findings -->
*(Filled in by `scripts/make_report.py` once `scripts/analyze.py` and `scripts/benchmark.py` have run on the real snapshot.)*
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

`pytest` runs about 170 tests in a few seconds. Highlights:

- **Discriminating tests** (`tests/test_mutants.py`). Five plausible broken implementations must each be caught:
  - depth-limited DFS that misses models within *k* hops;
  - an off-by-one hop limit;
  - tree-style summing;
  - relation filtering applied after traversal;
  - BFS without a visited set, which loops forever on cyclic metadata.
- **Independent oracles** (`tests/test_baseline.py`). Three implementations that share no code must agree on random merge-heavy graphs. A property test proves the tree-style count equals the number of derivation *paths*.
- **Complexity, tested without a clock** (`tests/test_complexity.py`). Operation counts show a graph query's cost does not change when 10,000 unrelated edges are added, while the flat table's cost grows linearly.
- **The falsification line** (`tests/test_falsification.py`). Checks the committed real snapshot against an oracle that reads `edges.csv.gz` with nothing but the `csv` module.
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
docs/                 video script
SPEC.md  AI_LOG.md
```

## Data, licenses and related work

- **Data.** Model metadata comes from the public Hugging Face Hub API (see the Hub's terms of service). Lineage is what model cards *declare*; LineageLens does not verify it against model weights.
- **License comparison.** The license comparison compares declared license identifiers. It is not legal advice.
- **Code license.** MIT ([LICENSE](LICENSE)).
- **Related work.** A November 2026 preprint by Akil Hassane, *"Who Seeds Open AI? A Census of 3.27 Million Hugging Face Models"* (code at github.com/akilhassane/open-model-lineage), builds a similar family tree from the same `base_model` tags to study which organizations and countries seed the ecosystem. LineageLens was built independently; that repository's graph-building script was read only to confirm the format of the Hub's `base_model:` tags (logged in AI_LOG.md). LineageLens focuses on a different question: which data structure and algorithm give correct, efficient answers. Distinct reach vs path counting, *k*-hop correctness, cycle handling and license drift per family are where it differs.
