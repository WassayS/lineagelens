# Voiceover script for the walkthrough video (4:09)

This script is timed to the edited video `LineageLens_walkthrough.mp4`. Each block shows the time range and what is on screen. Read at a relaxed pace of about 150 words a minute; every block fits its slot with a little room to spare.

It follows the course's required order: (1) the system running, (2) the DS&A decision, (3) the falsification line, (4) one limitation. Rephrase anything in your own words. The video is where you show you understand the project, so make sure you can explain every sentence without reading it.

Every number below comes from `results/summary.json` and `results/benchmark.json`.

---

## Opening

**0:00 – 0:06 · Title card**
> I'm Wassay Sajjad, and this is LineageLens: a family tree of open AI models.

## Part 1 · The system running

**0:06 – 0:10 · Section card**
> First, the system running. Everything you'll see uses real data.

**0:10 – 0:16 · Terminal: `streamlit run app/streamlit_app.py`**
> I start the Streamlit app on a snapshot I crawled from the Hugging Face API.

**0:16 – 0:32 · Overview tab (metrics, then charts, then the longest chain)**
> The crawl covered 3.3 million models, and about a million of them declare a parent. That's a million lineage links, 43 thousand roots and 17 thousand merges. Most models are one hop from a root, but the longest chain runs 151 hops.

**0:32 – 0:46 · Model explorer: Llama-3.1-8B**
> Mode one is the model explorer. Llama 3.1 8B has 22,132 distinct descendants. On the right is its lineage, with each edge colored by how the child was made: fine-tune, adapter, quantization or merge.

**0:46 – 1:06 · Descendants (BFS): k = 2, then quantization edges only**
> Mode two answers the question "what was derived from this model within k hops?" It is a breadth-first search over the graph. Within two hops there are 13,526 models. If I follow only quantization edges, there are 611. Each model appears once, at its shortest distance, however many paths lead to it.

**1:06 – 1:21 · Reach leaderboard**
> Mode three ranks base models by distinct descendants, next to a tree-style count. For Llama 3.1 the true number is 22,132, but the tree-style count is about six times ten to the twenty-seventh.

**1:21 – 1:28 · License drift**
> Among derivatives of restricted-license models that declare a license, about a third declare a permissive one.

**1:28 – 1:36 · Relate two models**
> This tab finds a nearest common ancestor: Hermes 3 and Dolphin 3 both come from Llama 3.1 8B.

## Part 2 · The DS&A decision

**1:36 – 1:40 · Section card**
> Second, my data-structure decision.

**1:40 – 1:55 · Chosen vs alternative**
> I store lineage as an indexed graph: two hash maps, searched breadth-first with a visited set. The alternative scans the API's flat table on every hop and counts descendants as if lineage were a tree, which was my original plan.

**1:55 – 2:06 · The diamond**
> The smallest case where they differ is one merge. Breadth-first search finds four models; the tree count says six, because it counts paths, so m and q count twice.

**2:06 – 2:17 · One real input: Meta-Llama-3-8B**
> On real data, Meta Llama 3 8B has 10,229 descendants, but the tree count says 5.5 times ten to the twenty-ninth. It's wrong for 17 of the 20 largest families.

**2:17 – 2:26 · Terminal: the CLI leaderboard**
> The command line shows the same thing. The tree count can also under-count: it drops models that sit below a cycle in the metadata.

**2:26 – 2:42 · One data size: ranking every model, then the scaling chart**
> Speed is the other difference. Ranking all 97,355 models with descendants takes 1.4 seconds on the graph, against about 3.4 hours on the flat table, which rescans a million rows every hop. Cost follows the answer, not the data.

## Part 3 · The falsification line

**2:42 – 2:46 · Section card**
> Third, the falsification line.

**2:46 – 2:58 · SPEC.md, section 4**
> If, for any model in the snapshot, descendants of m within k hops differs from an independent breadth-first search over the raw edges file, the lineage contract is broken.

**2:58 – 3:15 · The test code**
> The test builds its oracle straight from the CSV file, so it shares no code with my graph. It checks every model with children at one hop, and a fixed sample plus the largest families at two, three and unlimited hops.

**3:15 – 3:29 · Terminal: `pytest tests/test_falsification.py -v`**
> Here it is running on the real snapshot. Loading a million models takes a few seconds, which I've shortened in the video. All four checks pass.

**3:29 – 3:39 · Terminal: the mutant tests, then the full suite**
> To show the tests really discriminate: five plausible broken implementations, like a depth-limited DFS, are all caught. The full suite is 170 tests, all passing.

## Part 4 · One limitation

**3:39 – 3:42 · Section card**
> Finally, one limitation.

**3:42 – 3:55 · Lineage is self-declared**
> Lineage is self-declared. An undeclared base model is a missing edge, so every count is a lower bound. Twenty-one thousand links point at models that are gone, and there are eleven cycles.

**3:55 – 4:03 · Data quality tab**
> So the system guarantees correct answers about the declared metadata, not about how the models were actually trained.

## Closing

**4:03 – 4:09 · End card**
> The code, the spec and the tests are on GitHub. Thanks for watching.

---

## Recording tips
- In any editor (iMovie, CapCut, Descript), drop `LineageLens_walkthrough.mp4` on the timeline and record the voiceover track on top. Or read along while the video plays fullscreen and capture both with QuickTime.
- `LineageLens_voiceover.srt` has the same lines with timestamps. Load it as subtitles if you want captions, or use it as a teleprompter.
- If a sentence runs long, trim words rather than speeding up. The video can also be trimmed or held longer at any section card.
