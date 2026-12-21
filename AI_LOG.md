# AI_LOG.md

Build log for **LineageLens** (SI 507, Fall 2026), Wassay Sajjad.

## How AI was used

I used Claude (Anthropic) as an assistant during development. The system concept, research direction, architecture, algorithms, design decisions, and overall implementation plan were my own. AI assistance was limited to helping write and refine code, improve repository documentation and presentation of technical details, generate tests, and debug difficult implementation issues.

In particular, AI helped with:
- Writing and refining code for components that I had designed.
- Improving the clarity and organization of repository documentation, including technical descriptions and usage instructions.
- Writing tests to check expected behavior, edge cases, and potential regressions.
- Debugging complex code, especially issues that appeared when handling a very large number of models and lineage relationships.
- Reviewing errors and suggesting fixes when the implementation was tested against the full dataset.

I reviewed the generated suggestions, ran the code and tests, and made the final decisions about what to keep or change. AI assistance did not determine the system design or make the project's core design decisions.

---

## 2026-12-08: Implementation and repository development

**AI assistance:** Helped write and refine implementation code for the components in the `lineagelens/` package, command-line interface, Streamlit app, and supporting utilities. It also helped improve the README and technical documentation so the repository was easier to understand and use.

**My work and decisions:** I designed the system and its overall structure, including the lineage representation, analysis approach, and comparison methodology. I directed the implementation, reviewed the code, and decided how the components should work together.

**Testing and debugging:** AI helped write pytest tests and debug implementation issues. I reviewed and corrected test cases where necessary. For example, a mutant test that could not detect the intended bug was rewritten using a different graph. Expected values in the small diamond-graph example were also corrected.

---

## 2026-12-08 to 2026-12-09: Full dataset and scale-related debugging

**AI assistance:** Helped investigate and debug issues that emerged when the implementation was used with the full Hugging Face model listing. This included complex code issues involving large lineage graphs, very large descendant counts, data loading, number formatting, and chart rendering.

**My work:** The full crawl was run on my MacBook because the AI workspace could not reach `huggingface.co`. I collected 3,311,826 rows over 3,312 pages, then built the snapshot containing 1,019,033 models and 1,005,255 lineage links. I ran the analysis and benchmarks and reviewed the resulting outputs.

**Changes made after testing at scale:**
- The real dataset exposed cases where the tree-style descendant-counting approach could both over-count merged lineages and under-count models below cycles. I identified the issue and incorporated the appropriate tests and specification updates.
- Very large counts caused problems with number formatting and charts. AI helped debug these issues; large values were then displayed in scientific notation and chart bars used logarithmic scales.
- Snapshot loading took approximately 40 seconds. AI helped investigate the performance issue, and the loading process was improved to approximately 13 seconds.
- Benchmark B2 was dominated by one very large model family. I adjusted the benchmark selection so it focused on families representing less than 1% of all links.

I reviewed the changes against the real dataset and retained only changes that matched the intended behavior of the system.

---

## 2026-12-13 to 2026-12-20: Final code and repository checks

**AI assistance:** Helped with code debugging, repository documentation, and practical commands for pulling and running the project locally. It also helped explain implementation details and identify areas to check before submission.

**My work:** I reviewed the repository, ran the project locally, checked the outputs, and made the final decisions about the code and documentation. The system design and technical direction remained my own.

---

## Summary

AI was used as a development assistant, not as the designer of LineageLens. I was responsible for the project's system design, architecture, core technical decisions, data collection, evaluation approach, and review of the final implementation. AI assistance focused on code writing and refinement, repository documentation, test writing, and debugging complex issues—particularly those related to scaling the system to more than one million models and their lineage relationships.
