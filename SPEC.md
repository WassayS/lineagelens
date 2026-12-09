# SPEC: LineageLens

LineageLens is a lineage graph of open AI models on the Hugging Face Hub. This file is its contract: what it claims, what data it relies on, which data structure it uses and why, and what evidence would prove it wrong. Every claim names the test that checks it. The measured numbers in the generated blocks come from `results/` and are written by `scripts/make_report.py`.

## 1. What the system claims to do

**Purpose.** Most open models are not trained from scratch. They are fine-tunes, adapters, quantizations or merges of a few base models, and each model card can declare its parents in a `base_model` field. LineageLens turns those declarations into a graph so that a user can ask questions a table of models cannot answer directly: how far a base model's influence reaches, how two models are related, and whether a derivative's declared license still matches its base model's.

**Inputs.**
- A frozen snapshot of the Hub's public model listing (`data/snapshot/`, see section 2).
- A query: a model id (matched case-insensitively), and depending on the question, a hop limit *k*, a set of relation types, or a second model id.

**Outputs.**

| Question | Interface | Output |
|---|---|---|
| What is this model and where does it come from? | `info`, *Model explorer* | metadata, parents with relation, every root ancestor with a shortest path, license check against each root |
| What was derived from it within *k* hops? | `descendants`, *Descendants (BFS)* | each derived model once, with its shortest hop distance; counts per hop |
| Which base models reach the most models? | `leaderboard`, *Reach leaderboard* | models ranked by distinct reach, next to the tree-style count and the over-count |
| How are two models related? | `relate`, *Relate two models* | nearest common ancestor(s), hop distance to each, both paths |
| Do derivatives keep their base model's license? | `licenses`, *License drift* | per root: same license, permissive-from-restricted, other differs, no license |
| How clean is the data? | `quality`, `stats`, *Data quality*, *Overview* | cleaning counts, cycles in the metadata, unlisted parents, invariant check |

**Claims.** Definitions: a *derivation chain* from A to B is a sequence of declared parent links A → … → B. The graph has an edge parent → child for every link.

| # | Claim | Checked by |
|---|---|---|
| C1 | `descendants(m, k)` returns exactly the models whose shortest derivation chain from *m* has length 1..*k* (any length if *k* is omitted), each once, with that shortest length. *m* itself is never included, even when the metadata contains a cycle through *m*. | `test_graph.py::test_khop_*`, `test_mutants.py`, `test_falsification.py` |
| C2 | With a relation filter, only edges of the chosen relations are traversed (a quantized grandchild reached through a fine-tune edge is *not* included). | `test_graph.py::test_relation_filter_*`, `test_mutants.py::test_relation_filter_contract_*` |
| C3 | `reach(m)` is the number of **distinct** models derived from *m*. A model reachable through several parents (a merge) is counted once. | `test_graph.py::test_merge_child_is_counted_once_*`, `test_baseline.py::test_tree_count_equals_number_of_paths_*` |
| C4 | `ancestors`, `roots_of`, `lineage_path` and `common_ancestors` follow the same BFS rules upward; `lineage_path` returns a shortest chain; `common_ancestors` returns all nearest common ancestors (minimum total hops), a model counting as its own ancestor. | `test_graph.py` (ancestors, roots, path, common-ancestor tests) |
| C5 | Every traversal terminates on any input, including cyclic metadata. `cycles()` returns every strongly connected component with more than one model; `topological_order()` leaves out exactly the cycle members and the models downstream of them. | `test_graph.py::test_cycles_*`, `test_tarjan_*`, `test_cycle_detection_survives_deep_chains` |
| C6 | Graph invariants I1–I5 hold after construction and after loading a snapshot (see `LineageGraph` docstring): mirrored adjacency, no self-loops, closed edge set, one relation per edge, canonical keys. | `test_graph.py::test_invariants_*`, `test_falsification.py::test_snapshot_invariants_hold` |
| C7 | Ingestion assigns every declared parent link to exactly one rule (exact match, case-normalized, alias-resolved, dangling) and counts every cleaning decision. | `test_ingest.py::test_cleaning_report_counts_every_rule` |
| C8 | A snapshot that is truncated, hand-edited or has the wrong columns is rejected on load, never silently analysed. | `test_snapshot.py` |
| C9 | The license comparison classifies each listed descendant of a root as exactly one of: no license, same license, permissive from restricted, other different (rules in section 2.4). | `test_analysis.py::test_classify_against_root`, `test_license_drift_*` |
| C10 | A descendant query examines only the edges leaving the models it reaches, so its cost does not depend on how much unrelated data the snapshot holds. | `test_complexity.py` |

**What the system does not guarantee.**
- **The truth of the metadata.** Lineage is what model cards *declare*. An undeclared parent is a missing edge (reach is under-counted); a wrong declaration becomes a wrong edge. LineageLens reports what was declared, consistently, and flags what it can check (cycles, unlisted parents).
- **Currency.** The snapshot is frozen at its crawl date. The Hub changes every day.
- **Legal meaning.** "Permissive from restricted" means the declared license *strings* disagree in a specific way. It is a prompt for review, not a statement about anyone's rights.
- **Completeness of aliases.** Only legacy bare ids in the namespaces listed in `CANONICAL_NAMESPACES` are resolved. Other renamed models stay as unlisted placeholders.
- **Exact relation labels.** When a card declares the same parent with two relations, one is kept by a fixed priority (merge > adapter > quantized > finetune > unspecified). This is a convention.

## 2. Data contract

### 2.1 Source

| | |
|---|---|
| Endpoint | `GET https://huggingface.co/api/models?limit=1000&expand[]=author&expand[]=createdAt&expand[]=downloads&expand[]=likes&expand[]=pipeline_tag&expand[]=library_name&expand[]=tags` |
| Access | Public, no key. Pages are followed through the `Link: <…>; rel="next"` header. The crawler spaces requests 0.6 s apart (under the documented anonymous budget of 500 calls per 5 minutes) and retries HTTP 429/5xx. |
| Code | `lineagelens/crawl.py`, run by `scripts/fetch_data.py` (resumable) |
| Terms | Public metadata from the Hugging Face Hub; see the Hub terms of service. Only metadata is stored, no model weights or card text. |

<!-- generated:spec-snapshot -->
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
<!-- /generated:spec-snapshot -->

### 2.2 Fields used

| API field | Stored as | Used for |
|---|---|---|
| `id` (or `modelId`) | `model_id`, key = stripped lower-case id | node identity |
| `tags` entries `base_model:<relation>:<parent>` and `base_model:<parent>` | edges parent → child with a `Relation` | the lineage graph |
| `tags` entries `license:<name>` | `license` (first one, lower-case) | license comparison |
| `author`, `createdAt`, `downloads` (last 30 days), `likes`, `pipeline_tag`, `library_name` | record fields | display, ranking search results |

### 2.3 Assumptions about format and completeness
1. Every row is a JSON object with an `id` string and a `tags` list of strings. Rows that violate this are counted and skipped.
2. A `base_model:` tag has the grammar `base_model:[<relation>:]<parent id>` where `<relation>` is one of finetune, adapter, quantized, merge. Repository ids contain no `:` and no whitespace.
3. Hub ids are case-insensitive. A parent written `Meta-Llama/X` names the listed model `meta-llama/X`.
4. The listing contains every *public* model at crawl time. A parent missing from the listing is private, gated-and-hidden, deleted, renamed or mistyped; it is kept as a placeholder (it has children, but no metadata).
5. A model added while the crawl runs can appear on two pages; the first copy is kept.

### 2.4 Cleaning and transformation rules
Implemented in `lineagelens/ingest.py`; each rule is counted in the snapshot's `meta.json` and shown by `python -m lineagelens quality`.

1. **Case.** Ids are matched by `canonical_key` (strip, lower-case); the listed spelling is displayed.
2. **Duplicates.** A model listed twice keeps its first row.
3. **Self-references.** A tag naming the model itself is dropped.
4. **Several relations for one parent.** One is kept by priority (merge > adapter > quantized > finetune > unspecified); conflicts between two explicit relations are counted.
5. **Legacy aliases.** An unlisted bare id (no `/`) is resolved to `<ns>/<id>` when exactly one namespace in `CANONICAL_NAMESPACES` lists it (for example `gpt2` → `openai-community/gpt2`). Ambiguous matches are counted and not resolved.
6. **Unlisted parents.** Any other unlisted parent becomes a placeholder node, so the child's lineage is kept rather than silently cut.
7. **Isolated models.** Listed models with no parent and no child are counted but not stored.
8. **Licenses.** The first `license:` tag is kept, lower-cased. License families: *permissive* (apache-2.0, mit, bsd-*, cc-by-*, …), *copyleft* (gpl, agpl, lgpl, mpl, cc-by-sa, …), *non-commercial* (any `-nc`), *other* (the Hub's literal `other`/`unknown`), and *vendor* for every other id (llama*, gemma, *openrail*, …). Vendor, non-commercial and copyleft count as *restricted*.

<!-- generated:cleaning -->
| cleaning step | count |
| --- | ---: |
| rows read from the crawl | 3,311,826 |
| rule 2: duplicate rows dropped (model listed twice) | 11 |
| rows without a usable id | 0 |
| rule 3: self-references dropped | 2,189 |
| rule 4: parents declared with two different explicit relations | 684 |
| rule 8: models with several license tags (first kept) | 536 |
| declared parent links | 1,005,728 |
|   matched a listed id exactly | 981,393 |
|   rule 1: matched only case-insensitively | 2,396 |
|   rule 5: legacy bare id resolved to a canonical namespace | 476 |
|   rule 5: legacy bare id matched several namespaces (not resolved) | 0 |
|   rule 6: parent not listed (kept as placeholder) | 21,463 |
| distinct unlisted parent ids | 5,331 |
| rule 7: listed models with no lineage (not stored) | 2,298,113 |
| models in the graph (listed + placeholders) | 1,019,033 |
| edges in the graph | 1,005,255 |
<!-- /generated:cleaning -->

### 2.5 Snapshot format
`data/snapshot/models.csv.gz` (model_id, author, created_at, downloads, likes, pipeline_tag, library, license, listed), `edges.csv.gz` (parent_id, child_id, relation) and `meta.json` (source, crawl times, scope, cleaning report, counts, SHA-256 of both CSVs). Rows are sorted and gzip timestamps fixed, so rebuilding from the same crawl produces byte-identical files.

## 3. DS&A decision

### 3.1 Chosen: an indexed lineage graph with breadth-first search

`LineageGraph` (in `lineagelens/graph.py`) stores two hash maps:

- `children[parent] → {child: Relation}` (a dict per parent), and
- `parents[child] → {parent, …}` (a set per child).

Both directions cost O(degree), which matters because the questions go both ways: descendants and reach go down, ancestry, roots and license checks go up. All traversals are **breadth-first with a visited map**:
- The visited map is what makes reach count *distinct* models and what makes every traversal stop on cyclic metadata.
- Breadth-first order is what makes *k*-hop queries correct. A node is first discovered at its shortest distance, so "within *k* hops" is exactly "shortest distance ≤ *k*".

Whole-graph checks use Tarjan's strongly connected components (iterative, so a 20,000-model chain does not hit Python's recursion limit) and Kahn's topological sort.

### 3.2 Alternative considered: keep the flat table and count lineage as a tree

The data arrives as a flat list of (parent, child, relation) rows, so the straightforward design keeps it that way:

- **Flat table, scanned per hop** (`FlatLineageTable` in `lineagelens/baseline.py`). To find the next generation, scan every row for parents in the current frontier. With a visited set it gives correct answers, but every hop reads the entire table.
- **Tree-style counting** (`tree_style_counts`). This is the "single pass over the topologically sorted graph" that this project's own pre-proposal planned: count(v) = Σ over children c of (1 + count(c)). It is O(V + E) for every model at once.

### 3.3 Why the choice matters

**Correctness: tree-style counting counts paths, not models.** By induction on the topological order, count(v) = Σ_d π(v, d), where π(v, d) is the number of distinct derivation chains from v to d. True reach is the number of d with π(v, d) ≥ 1. So on an acyclic family the tree count is always ≥ the true reach, and equal exactly when no descendant is reachable along two different chains. A single merge inside a family breaks it, and a *chain* of merges (merging merges of merges, which model-merging communities do routinely) multiplies the number of paths at every step. On the real snapshot that drives some counts above 10^29 (section 3.5).

On the 5-model diamond `base → a, base → b, a → m, b → m, m → q`, the true reach of `base` is 4 and the tree count is 6, because m and q are each counted twice. The identity is property-tested on random merge-heavy DAGs (`test_baseline.py::test_tree_count_equals_number_of_paths_not_number_of_models`).

**Correctness on cyclic metadata.** The real snapshot contains cycles: models that declare each other as base models. Members of a cycle, and everything below one, cannot be ordered. The tree-style pass therefore leaves them out and silently treats them as leaves, so every ancestor of such a model is *under*-counted. This failure mode was found by running the falsification suite on the real data, not anticipated in the design (`test_analysis.py::test_tree_count_undercounts_when_a_child_sits_below_a_cycle`, `test_falsification.py::test_tree_count_errors_are_explained_by_merges_and_cycles`). A naive recursive count never terminates on a cycle (`test_mutants.py::test_termination_contract_*`). BFS with a visited set has neither problem.

**Performance: the flat table pays for the whole dataset on every hop.** A descendant query on the graph examines only the edges leaving the models it reaches. On the flat table the same query reads every row once per hop, so a model with 3 descendants costs as much as scanning millions of rows several times. That cost compounds when ranking every model.

**Representation: not an adjacency matrix.** With about a million models in the graph (section 2.1), a V×V matrix would need about 10^12 cells to store roughly one edge per model. Adjacency hash maps store exactly the edges.

### 3.4 Complexity under both approaches

V = models, E = edges, R = models reached by a query, E_R = edges leaving them, h = hops explored, A = ancestors reached, P = Σ_v reach(v) (the number of ancestor–descendant pairs).

| Operation | Chosen: indexed graph + BFS | Alternative: flat table / tree count |
|---|---|---|
| Build | O(V + E) | O(E) (the list itself) |
| Direct children of m | O(out-degree) | O(E) scan |
| `descendants(m, k)` | O(R + E_R), independent of V and E | O(h · E) |
| `ancestors(m)`, `roots_of(m)` | O(A + edges into them) | O(h · E) |
| `lineage_path(a, d)` | O(R + E_R) | O(h · E) |
| `common_ancestors(a, b)` | O(A_a + A_b + their in-edges) | O(h · E) twice |
| Reach of every model with children (leaderboard) | Σ_v O(R_v + E_Rv) = O(P + Σ_v E_Rv) | flat BFS: Σ_v O(h_v · E); tree count: O(V + E) arithmetic steps on numbers that can grow to hundreds of bits, and **wrong** whenever a family contains a merge or reaches a cycle |
| Cycles (Tarjan), topological order (Kahn) | O(V + E) | not available; the tree count cannot order cycle members and drops them silently |
| Search ids by substring | O(V) | O(V) |
| Memory | O(V + E) | O(E) |

The bottleneck for the leaderboard is P, the size of the transitive closure. It stays small because the tree is wide and shallow (section 3.5): most models are one hop from a root. The few very deep merge chains are where P would grow fastest, and they are also exactly where the tree count explodes.

### 3.5 Evidence

<!-- generated:evidence -->
Measured with `scripts/benchmark.py` on Linux-6.18.44-fc-v1422-x86_64-with-glibc2.39 (2 CPUs), Python 3.13.18, single-threaded (results/benchmark.json, results/benchmark_queries.csv).

| query model | distinct reach | hops | graph BFS | flat table | edges examined (graph / flat) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ZYao720/WebArbiter-4B-Qwen3` | 1 | 1 | 1 µs | 79.3 ms | 1 / 2,010,510 |
| `Weni/ZeroShot-3.3.14-Mistral-7b-Multilanguage-3.2.0-merged` | 11 | 1 | 6 µs | 100.8 ms | 11 / 2,010,510 |
| `kromeurus/L3.1-Aglow-Vulca-v0.1-8B` | 451 | 23 | 158 µs | 1.2 s | 760 / 24,126,120 |
| `google/gemma-4-31B` | 3,161 | 5 | 925 µs | 367.9 ms | 3,477 / 6,031,530 |
| `Qwen/Qwen1.5-1.8B` | 30,658 | 3 | 12.2 ms | 200.4 ms | 30,658 / 4,021,020 |

Growing the table with unrelated rows (B2):

| query | table rows | graph BFS | flat table |
| --- | ---: | ---: | ---: |
| `lhpku20010120/Omni-Edu-9B` (reach 10) | 68,134 → 1,005,255 | 4 µs → 5 µs | 41.9 ms → 610.3 ms |
| `kromeurus/L3.1-Aglow-Vulca-v0.1-8B` (reach 451) | 68,134 → 1,005,255 | 121 µs → 141 µs | 229.7 ms → 4.1 s |
| `Qwen/Qwen3-1.7B` (reach 4,865) | 68,134 → 1,005,255 | 1.3 ms → 1.7 ms | 100.1 ms → 1.4 s |

Ranking every model with children (B3): graph 1.4 s for 97,355 BFS runs; tree-style count 3.3 s (fast, but wrong for 4,046 models); flat table 480 models in 60.0 s before its budget ran out (about 3.4 hours for all, by linear extrapolation).
<!-- /generated:evidence -->

Operation counts are also asserted in the test suite, so the complexity budget is tested rather than only stated: graph cost is unchanged when 10,000 unrelated edges are added, and the flat table examines exactly E × (hops + 1) rows (`tests/test_complexity.py`).

## 4. Falsification line

> **If, for any model in the committed snapshot, `LineageGraph.descendants(m, k)` returns a different set of models or different hop distances than an independent breadth-first search over the raw `edges.csv.gz` file, the lineage contract is broken.**

`tests/test_falsification.py` performs this check with an oracle that reads `edges.csv.gz` using only the `csv` module and runs its own BFS:
- for **every** model with children at k = 1;
- for a fixed random sample of 300 models, the 15 largest families and every parent of a merge child in that sample, at k = 2, 3 and unbounded.

It also checks invariants I1–I5 on the loaded snapshot, and that every case where the tree-style alternative under-counts is explained by a cycle below the model. `tests/test_mutants.py` shows the same contract checks reject five plausible broken implementations: depth-limited DFS with a visited set, an off-by-one hop limit, tree-style summing, filtering by relation after traversal, and BFS without a visited set.
