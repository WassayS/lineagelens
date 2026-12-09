# Video plan (3–5 minutes)

The course asks for four parts, **in this order**: the system running, the DS&A decision, the falsification line, and one limitation. This plan shows what to put on screen and the facts to cover. Say it in your own words. The video is where you show you understand the project, so practise until you can explain each point without reading.

**Before recording:**
- Open the repository in a terminal at a large font size.
- Run `streamlit run app/streamlit_app.py` once in advance so the first slow load (20–40 s) is not on camera.
- Have `tests/test_falsification.py` and `SPEC.md` open in an editor.

**Target length:** about 4 minutes (1:30 + 1:00 + 1:00 + 0:30).

---

## 1. The system running (about 1:30)

**On screen:** the Streamlit app.

1. **Overview tab.** The snapshot is the Hugging Face Hub's public listing crawled on 9 Dec 2026. Point out:
   - 3.3 million models were crawled.
   - About 1 million models declare lineage, with 1,005,255 parent links.
   - There are 43,237 root models.
   - The metadata contains 11 cycles.
2. **Mode 1: Model explorer.** Search `Meta-Llama-3-8B-Instruct`. Show its metadata, its direct children by relation, and that it has 6,053 distinct descendants.
3. **Mode 2: Descendants (BFS).** Search `meta-llama/Llama-3.1-8B`. Set *k* = 2 and keep only `quantized` edges. This is the BFS over the graph: it finds 611 models within 2 hops through quantization edges only.
4. **Mode 3: Reach leaderboard.** Show distinct reach next to the tree-style count. Point at `meta-llama/Llama-3.1-8B`, where the orange tree-count bar reaches about 6 × 10^27 while the true reach is 22,132.
5. *(If time allows)* **License drift tab.** About 34% of descendants of restricted-license roots that declare any license declare a permissive one.

## 2. The DS&A decision (about 1:00)

**On screen:** `SPEC.md` section 3, then the leaderboard tab or `results/figures/leaderboard_distinct_vs_tree.png`.

- **Chosen:** a lineage graph stored as two hash maps (parent → children, child → parents), queried by breadth-first search with a visited set.
- **Alternative:** keep the flat (parent, child) table the API gives you. Scan it once per hop, and count descendants in one pass over a topological order, as if lineage were a tree. That one-pass count was my own pre-proposal plan.
- **One input where they behave differently:** `meta-llama/Meta-Llama-3-8B`.
  - The graph finds **10,229** distinct descendants.
  - The tree-style count reports about **5.5 × 10^29**, because it counts derivation *paths*. Each merge of two models from the same family doubles the paths below it, and the community has long chains of merges of merges.
  - The tiny version of the same failure is a diamond: base → a, base → b, a → m, b → m. Model m is counted twice.
- **One data size where they behave differently:** ranking all 97,355 models with children.
  - The graph takes **1.4 s**.
  - The flat table finished only 480 models in 60 s, which extrapolates to about **3.4 hours**, because every hop rescans a million rows.
- **Why the graph is better:** its cost depends on the size of the answer, not the size of the data (`results/figures/benchmark_table_scaling.png`).

## 3. The falsification line (about 1:00)

**On screen:** `SPEC.md` section 4, then `tests/test_falsification.py`, then the terminal.

- **Read the line:** "If, for any model in the committed snapshot, `LineageGraph.descendants(m, k)` returns a different set of models or different hop distances than an independent breadth-first search over the raw `edges.csv.gz` file, the lineage contract is broken."
- **Show the oracle** in the test file. It reads `edges.csv.gz` with the plain `csv` module and runs its own BFS; it shares no code with the graph. It checks every model with children at k = 1, and a fixed random sample plus the largest families at k = 2, 3 and unbounded.
- **Run** `pytest tests/test_falsification.py -v`. It takes about 30 s; show the passing tests.
- **Optional, about 10 s:** run `pytest tests/test_mutants.py -q` and say these are five plausible broken implementations the tests must reject, for example a depth-limited DFS that misses models within *k* hops.

## 4. One limitation (about 0:30)

Pick one; the first is the most important.

- **Lineage is self-declared.** If a model card does not declare its `base_model`, the edge does not exist, so reach is a lower bound. A wrong declaration becomes a wrong edge. The system guarantees correct answers *about the declared metadata*, not about how models were actually trained.
- **The snapshot is frozen** at 9 Dec 2026; the Hub changes daily.
- **The license comparison compares strings**, not legal terms. For example, "other" licenses are not read.
