"""LineageLens Streamlit app.

Run from the repository root:
    streamlit run app/streamlit_app.py

Seven views, all backed by lineagelens.LineageGraph (BFS with a visited set):
overview, model explorer, descendants within k hops, reach leaderboard,
license drift, relate two models, data quality.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lineagelens import analysis  # noqa: E402
from lineagelens.baseline import tree_style_counts  # noqa: E402
from lineagelens.graph import LineageGraph  # noqa: E402
from lineagelens.model import Relation  # noqa: E402
from lineagelens.snapshot import SnapshotError, default_snapshot_dir, load_snapshot  # noqa: E402

st.set_page_config(page_title="LineageLens", page_icon=":deciduous_tree:", layout="wide")

# Validated categorical palette (fixed order, color follows the entity): see scripts/figstyle.py.
BLUE, ORANGE, AQUA, YELLOW, GRAY = "#257de0", "#f47230", "#00b894", "#f2a600", "#a0a0a0"
RELATION_COLORS = {"finetune": BLUE, "quantized": ORANGE, "adapter": AQUA, "merge": YELLOW, "unspecified": GRAY}


# ------------------------------------------------------------------ loading
@st.cache_resource(show_spinner="Loading the lineage snapshot...")
def load(path: str) -> tuple[LineageGraph, dict]:
    return load_snapshot(path)


@st.cache_resource(show_spinner="Computing distinct reach for every model with children (one BFS each)...")
def reach_tables(path: str) -> tuple[dict[str, int], dict[str, int]]:
    graph, _ = load(path)
    return graph.reach_all(), tree_style_counts(graph)


@st.cache_resource(show_spinner="Comparing licenses across families...")
def drift_table(path: str) -> list[analysis.LicenseDriftRow]:
    graph, _ = load(path)
    return analysis.license_drift(graph)


@st.cache_resource(show_spinner="Summarizing the graph...")
def summary(path: str) -> analysis.GraphSummary:
    graph, _ = load(path)
    return analysis.summarize(graph)


@st.cache_resource(show_spinner="Checking cycles and invariants...")
def quality(path: str) -> tuple[list[list[str]], list[tuple[str, int]], list[str]]:
    graph, _ = load(path)
    return graph.cycles(), analysis.top_placeholders(graph, 25), graph.check_invariants()


@st.cache_data(max_entries=512, show_spinner=False)
def search(path: str, query: str) -> list[str]:
    graph, _ = load(path)
    return graph.search(query, limit=50)


@st.cache_resource(show_spinner=False)
def comparison(path: str) -> tuple[str, analysis.InflationSummary]:
    graph, _ = load(path)
    reach, tree = reach_tables(path)
    # Start the pickers on a well-known base model when the snapshot has it.
    if "meta-llama/llama-3.1-8b" in graph:
        default = graph.record("meta-llama/Llama-3.1-8B").model_id
    else:
        top = analysis.leaderboard(graph, top=1, reach=reach, tree=tree)
        default = top[0].model_id if top else ""
    return default, analysis.inflation_summary(reach, tree)


snapshot_path = str(default_snapshot_dir())
try:
    graph, meta = load(snapshot_path)
except SnapshotError as err:
    st.error(f"Could not load a snapshot: {err}")
    st.stop()

reach, tree = reach_tables(snapshot_path)


def name(key: str) -> str:
    rec = graph.record(key)
    return rec.model_id if rec.listed else f"{rec.model_id} (unlisted)"


def hf_link(key: str) -> str:
    rec = graph.record(key)
    return f"https://huggingface.co/{rec.model_id}" if rec.listed else ""


def model_picker(label: str, key: str, default: str) -> str | None:
    """Search box + selectbox; returns a canonical key or None."""
    if f"{key}_q" not in st.session_state:
        st.session_state[f"{key}_q"] = default
    query = st.text_input(f"{label}: search by id", key=f"{key}_q")
    if not query.strip():
        st.caption("Type part of a model id, e.g. `llama`, `qwen` or `gguf`.")
        return None
    hits = search(snapshot_path, query)
    if not hits:
        st.info("No model id contains that text.")
        return None
    return st.selectbox(label, hits, format_func=name, key=f"{key}_sel")


def lineage_dot(nodes: list[str], focus: str | None = None) -> str:
    """DOT source for the sub-graph induced by ``nodes``, edges colored by relation."""
    lines = ['digraph G {', 'rankdir=LR; bgcolor="transparent";',
             'node [shape=box, style="rounded,filled", fillcolor="#F4F4F6", fontname="Helvetica", fontsize=10];',
             'edge [fontname="Helvetica", fontsize=8];']
    for k in nodes:
        label = graph.display_id(k).replace('"', "'")
        extra = ', fillcolor="#FFE08A"' if k == focus else ""
        if not graph.record(k).listed:
            extra += ', style="rounded,dashed"'
        lines.append(f'"{k}" [label="{label}"{extra}];')
    for p, c, rel in graph.induced_edges(nodes):
        lines.append(f'"{p}" -> "{c}" [color="{RELATION_COLORS[rel.value]}", label="{rel.value}"];')
    lines.append("}")
    return "\n".join(lines)


default_id, infl = comparison(snapshot_path)

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("LineageLens")
    st.caption("Who was derived from whom among open AI models on the Hugging Face Hub.")
    src = meta.get("source", {})
    st.markdown(f"**Snapshot**  \n{meta.get('description', '')}")
    if src:
        crawl_date = (src.get("crawl_finished") or src.get("crawl_started") or "?")[:10]
        st.markdown(f"Crawled {crawl_date} from the Hugging Face Hub API")
    st.markdown(f"**Scope:** {meta.get('scope', 'n/a')}")
    st.metric("Models in graph", f"{len(graph):,}")
    st.metric("Lineage edges", f"{graph.num_edges:,}")
    st.caption("Lineage comes from each model card's self-declared `base_model` field. "
               "License comparisons describe metadata, not legal status.")

tabs = st.tabs(["Overview", "Model explorer", "Descendants (BFS)", "Reach leaderboard",
                "License drift", "Relate two models", "Data quality"])

# ----------------------------------------------------------------- overview
with tabs[0]:
    s = summary(snapshot_path)
    st.header("The open-model family tree at a glance")
    cols = st.columns(5)
    cols[0].metric("Listed models", f"{s.listed_models:,}")
    cols[1].metric("Root models", f"{s.listed_roots:,}")
    cols[2].metric("Merges (2+ parents)", f"{s.merge_children:,}")
    cols[3].metric("Unlisted parent ids", f"{s.placeholders:,}")
    cols[4].metric("Cycles in metadata", f"{s.cycles:,}")
    left, right = st.columns(2)
    with left:
        st.subheader("How models were derived (edges)")
        df = pd.DataFrame({"relation": list(s.relations), "edges": list(s.relations.values())})
        st.altair_chart(alt.Chart(df).mark_bar().encode(
            x=alt.X("edges:Q", title="edges"), y=alt.Y("relation:N", sort="-x", title=None),
            color=alt.Color("relation:N", scale=alt.Scale(domain=list(RELATION_COLORS),
                                                          range=list(RELATION_COLORS.values())), legend=None),
            tooltip=["relation", alt.Tooltip("edges:Q", format=",")]), width="stretch")
    with right:
        st.subheader("Generations (hops from a root)")
        hist = s.generation_histogram
        labels = [str(g) for g in hist if g < 10] + ["10+"]
        values = [v for g, v in hist.items() if g < 10] + [sum(v for g, v in hist.items() if g >= 10)]
        gdf = pd.DataFrame({"generation": labels, "models": values})
        st.altair_chart(alt.Chart(gdf).mark_bar(color=BLUE).encode(
            x=alt.X("generation:O", sort=None),
            y=alt.Y("models:Q", title="models (log scale)", scale=alt.Scale(type="log", domainMin=1)),
            y2=alt.datum(1),
            tooltip=["generation", alt.Tooltip("models:Q", format=",")]), width="stretch")
        st.caption(f"Deepest generation: {max(hist)}. Each model is placed at its shortest distance from a root.")
    st.subheader(f"Longest derivation chain: {max(len(s.longest_chain) - 1, 0)} hops")
    st.write(" → ".join(f"`{name(k)}`" for k in s.longest_chain))

# ------------------------------------------------------------ model explorer
with tabs[1]:
    st.header("Model explorer")
    key = model_picker("Model", "explore", default_id)
    if key:
        rec = graph.record(key)
        c1, c2 = st.columns([2, 3])
        with c1:
            if rec.listed:
                st.markdown(f"### [{rec.model_id}]({hf_link(key)})")
                st.table(pd.DataFrame({"value": [rec.author, rec.created_at, f"{rec.downloads:,}", f"{rec.likes:,}",
                                                 rec.pipeline_tag, rec.library,
                                                 f"{rec.license} ({rec.license_family.value})"]},
                                      index=["author", "created", "downloads (30 days)", "likes", "task",
                                             "library", "license"]).astype(str))
            else:
                st.warning(f"`{rec.model_id}` is referenced as a parent but is not in the Hub listing "
                           "(deleted, private, renamed or mistyped).")
            kids = graph.children_of(key)
            st.metric("Distinct descendants", f"{reach.get(key, 0):,}")
            by_rel = Counter(r.value for r in kids.values())
            st.markdown("**Direct children by relation:** " + (", ".join(
                f"{rel} {count:,}" for rel, count in by_rel.most_common()) or "none"))
            parents = sorted(graph.parents_of(key))
            st.markdown("**Parents:** " + (", ".join(f"`{name(p)}` ({graph.relation(p, key).value})"
                                                     for p in parents) or "none (this is a root)"))
            findings = analysis.license_findings_for(graph, key) if rec.listed else []
            if findings:
                st.markdown("**Declared license vs each root**")
                st.dataframe(pd.DataFrame(findings, columns=["root", "root license", "finding"]),
                             hide_index=True, width="stretch")
        with c2:
            ancestors = list(graph.ancestors(key))
            children = sorted(graph.children_of(key), key=lambda k: -graph.record(k).downloads)[:12]
            st.markdown(f"**Lineage:** {f'all {len(ancestors)} ancestors' if ancestors else 'a root model'} "
                        f"and its {len(children)} most-downloaded children")
            st.graphviz_chart(lineage_dot([key] + ancestors + children, focus=key))
            for r in sorted(graph.roots_of(key) - {key}):
                path = graph.lineage_path(r, key) or []
                st.caption(f"{len(path) - 1} hops from root: " + " → ".join(name(k) for k in path))

# --------------------------------------------------------------- descendants
with tabs[2]:
    st.header("Descendants within k hops")
    st.caption("Breadth-first search with a visited set: each model appears once, at its shortest "
               "derivation distance, however many paths lead to it.")
    key = model_picker("Base model", "desc", default_id)
    if key:
        c1, c2 = st.columns(2)
        all_hops = c1.checkbox("Any depth", value=False)
        hops = None if all_hops else c1.slider("Maximum hops (k)", 1, 10, 2)
        rels = c2.multiselect("Follow only these relations", [r.value for r in Relation],
                              default=[r.value for r in Relation])
        found = graph.descendants(key, max_hops=hops, relations=[Relation(r) for r in rels])
        st.metric(f"Distinct models {'at any depth' if hops is None else f'within {hops} hops'}", f"{len(found):,}")
        if found:
            per_hop = Counter(found.values())
            hdf = pd.DataFrame({"hops": [str(h) for h in sorted(per_hop)], "models": [per_hop[h] for h in sorted(per_hop)]})
            st.altair_chart(alt.Chart(hdf).mark_bar(color=BLUE).encode(
                x=alt.X("hops:O", sort=None), y="models:Q", tooltip=["hops", alt.Tooltip("models:Q", format=",")]),
                width="stretch")
            ranked = sorted(found, key=lambda k: (found[k], -graph.record(k).downloads, k))
            table = pd.DataFrame([{
                "hops": found[k], "model": name(k),
                "kind": (graph.node_kind(k).value if graph.node_kind(k) else ""),
                "downloads": graph.record(k).downloads, "license": graph.record(k).license or "",
            } for k in ranked[:500]])
            st.dataframe(table, hide_index=True, width="stretch")
            if len(found) > 500:
                st.caption(f"Showing the first 500 of {len(found):,} (by hops, then downloads).")
            near = [k for k in ranked if found[k] <= 2][:40]
            if st.checkbox("Draw the nearest 40 descendants", value=len(found) <= 40):
                st.graphviz_chart(lineage_dot([key] + near, focus=key))

# --------------------------------------------------------------- leaderboard
with tabs[3]:
    st.header("Which base models reach the most models?")
    st.markdown(
        "**Distinct reach** counts each derived model once (BFS with a visited set). "
        "**Tree count** is what a one-pass sum over children reports, the method planned in the "
        "pre-proposal. It counts *derivation paths*, so a model reached through a merge is counted once "
        "per path (a positive error), and models below a cycle in the metadata are silently dropped "
        "(a negative error).")
    c1, c2 = st.columns(2)
    top_n = c1.slider("How many models", 5, 50, 15)
    roots_only = c2.checkbox("Only root models (no declared parent)", value=False)
    rows = analysis.leaderboard(graph, top=top_n, roots_only=roots_only, reach=reach, tree=tree)
    ldf = pd.DataFrame([{"model": r.model_id, "distinct reach": float(r.distinct_reach),
                         "tree count": float(r.tree_count) if r.tree_count is not None else None,
                         "tree count error": analysis.format_count(r.count_error),
                         "direct children": r.direct_children, "license": r.license or ""} for r in rows])
    long = ldf.melt(id_vars=["model"], value_vars=["distinct reach", "tree count"], var_name="method", value_name="models")
    st.altair_chart(alt.Chart(long.dropna()).mark_bar().encode(
        y=alt.Y("model:N", sort=list(ldf["model"]), title=None, axis=alt.Axis(labelLimit=320)),
        x=alt.X("models:Q", title="models (log scale)", scale=alt.Scale(type="log", domainMin=100)),
        x2=alt.datum(100),
        yOffset="method:N", color=alt.Color("method:N", scale=alt.Scale(domain=["distinct reach", "tree count"], range=[BLUE, ORANGE])),
        tooltip=["model", "method", alt.Tooltip("models:Q", format=".3~s")]).properties(height=28 * len(ldf) + 40),
        width="stretch")
    table = ldf.copy()
    table["distinct reach"] = [f"{int(v):,}" for v in table["distinct reach"]]
    table["tree count"] = [analysis.format_count(r.tree_count) for r in rows]
    st.dataframe(table, hide_index=True, width="stretch")
    st.info(f"Across all {infl.compared:,} models with children that can be ordered, the tree-style count is "
            f"wrong for {infl.wrong:,} ({100 * infl.share_wrong:.1f}%): it over-counts {infl.overcounted:,} "
            f"(merges counted once per path) and under-counts {infl.undercounted:,} (models below a cycle "
            f"in the metadata are silently dropped).")

# ------------------------------------------------------------- license drift
with tabs[4]:
    st.header("Do derivatives keep their base model's license?")
    st.markdown(
        "For each root model, every listed descendant's declared license is compared with the root's. "
        "*Permissive from restricted* means the root has a vendor, non-commercial or copyleft license "
        "and the descendant declares a permissive one (e.g. Apache-2.0 or MIT). "
        "This flags metadata worth reviewing; it is not a legal determination.")
    drift = drift_table(snapshot_path)
    restricted = [r for r in drift if r.root_family.is_restricted and r.declared > 0]
    top_n = st.slider("Largest restricted-license families", 5, 40, 15, key="drift_n")
    ddf = pd.DataFrame([{"root": graph.display_id(r.root), "root license": r.root_license,
                         "descendants": r.descendants, "same license": r.same_license,
                         "permissive from restricted": r.permissive_from_restricted,
                         "other differs": r.other_different, "no license": r.no_license,
                         "permissive share of declared": round(100 * r.permissive_share_of_declared, 1)}
                        for r in restricted[:top_n]])
    if ddf.empty:
        st.info("No root with a restricted license has descendants that declare a license.")
    else:
        stack = ddf.melt(id_vars=["root"], value_vars=["same license", "permissive from restricted",
                                                       "other differs", "no license"],
                         var_name="finding", value_name="models")
        st.altair_chart(alt.Chart(stack).mark_bar().encode(
            y=alt.Y("root:N", sort=list(ddf["root"]), title=None),
            x=alt.X("models:Q", stack="normalize", title="share of listed descendants"),
            color=alt.Color("finding:N", scale=alt.Scale(
                domain=["same license", "permissive from restricted", "other differs", "no license"],
                range=[BLUE, ORANGE, AQUA, GRAY])),
            tooltip=["root", "finding", alt.Tooltip("models:Q", format=",")]).properties(height=26 * len(ddf) + 40),
            width="stretch")
        st.dataframe(ddf, hide_index=True, width="stretch")

# ------------------------------------------------------------------- relate
with tabs[5]:
    st.header("How are two models related?")
    c1, c2 = st.columns(2)
    with c1:
        a = model_picker("Model A", "rel_a", default_id)
    with c2:
        b = model_picker("Model B", "rel_b", "")
    if a and b:
        common = graph.common_ancestors(a, b)
        if not common:
            st.warning("These two models share no declared lineage.")
        for ca in common:
            st.markdown(f"**Nearest common ancestor:** `{name(ca.key)}` "
                        f"({ca.hops_from_a} hops to A, {ca.hops_from_b} hops to B)")
            pa, pb = graph.lineage_path(ca.key, a) or [], graph.lineage_path(ca.key, b) or []
            st.write("A: " + " → ".join(name(k) for k in pa))
            st.write("B: " + " → ".join(name(k) for k in pb))
            st.graphviz_chart(lineage_dot(list(dict.fromkeys(pa + pb))))

# ------------------------------------------------------------- data quality
with tabs[6]:
    st.header("Data quality")
    report = meta.get("cleaning_report", {})
    if report:
        st.subheader("Cleaning decisions (see SPEC.md, data contract)")
        st.dataframe(pd.DataFrame(list(report.items()), columns=["rule", "count"]), hide_index=True)
    cycles, placeholders, problems = quality(snapshot_path)
    st.subheader(f"Cycles in declared lineage: {len(cycles)}")
    for comp in cycles[:25]:
        st.write(" ⇄ ".join(f"`{name(k)}`" for k in comp))
    st.subheader("Most-referenced unlisted parent ids")
    st.dataframe(pd.DataFrame(placeholders, columns=["unlisted id", "children declaring it"]),
                 hide_index=True)
    if problems:
        st.error(f"{len(problems)} graph invariant violations")
    else:
        st.success("Graph invariants I1–I5 hold on this snapshot.")
