"""Read and write frozen lineage snapshots.

A snapshot is a directory with three files:

* ``models.csv.gz`` - one row per node: model_id, author, created_at, downloads,
  likes, pipeline_tag, library, license, listed (1/0)
* ``edges.csv.gz``  - one row per edge: parent_id, child_id, relation
* ``meta.json``     - provenance (source, crawl time, scope), the cleaning report,
  and a SHA-256 checksum of each CSV file

Files are written with sorted rows and a fixed gzip timestamp, so the same graph
always produces byte-identical files. ``load_snapshot`` verifies the checksums,
so a truncated or hand-edited snapshot is rejected instead of silently analysed.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

from .graph import LineageGraph
from .model import ModelRecord, Relation

MODEL_COLUMNS = ["model_id", "author", "created_at", "downloads", "likes",
                 "pipeline_tag", "library", "license", "listed"]
EDGE_COLUMNS = ["parent_id", "child_id", "relation"]
FORMAT_VERSION = 1


class SnapshotError(Exception):
    """The snapshot directory is missing, incomplete, or fails its checksum."""


def default_snapshot_dir() -> Path:
    """``$LINEAGELENS_SNAPSHOT`` if set, else ``data/snapshot`` at the repository root."""
    env = os.environ.get("LINEAGELENS_SNAPSHOT")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "data" / "snapshot"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_csv_gz(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz:
        gz.write(buf.getvalue().encode("utf-8"))


def write_snapshot(graph: LineageGraph, out_dir: str | Path, meta: dict[str, Any]) -> Path:
    """Write ``graph`` to ``out_dir`` and return the directory path."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    model_rows = sorted(
        [r.model_id, r.author or "", r.created_at or "", r.downloads, r.likes,
         r.pipeline_tag or "", r.library or "", r.license or "", int(r.listed)]
        for r in graph.records()
    )
    edge_rows = sorted(
        [graph.display_id(p), graph.display_id(c), rel.value] for p, c, rel in graph.edges()
    )
    _write_csv_gz(out / "models.csv.gz", MODEL_COLUMNS, model_rows)
    _write_csv_gz(out / "edges.csv.gz", EDGE_COLUMNS, edge_rows)
    full_meta = dict(meta)
    full_meta["format_version"] = FORMAT_VERSION
    full_meta["counts"] = {"models": len(graph), "edges": graph.num_edges}
    full_meta["sha256"] = {
        "models.csv.gz": _sha256(out / "models.csv.gz"),
        "edges.csv.gz": _sha256(out / "edges.csv.gz"),
    }
    with open(out / "meta.json", "w", encoding="utf-8") as fh:
        json.dump(full_meta, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return out


def _read_csv_gz(path: Path, expected: list[str]):
    """Yield data rows as lists, after checking the header is exactly ``expected``."""
    with io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header != expected:
            raise SnapshotError(f"{path.name}: expected columns {expected}, found {header}")
        yield from reader


def load_meta(snapshot_dir: str | Path | None = None) -> dict[str, Any]:
    directory = Path(snapshot_dir) if snapshot_dir is not None else default_snapshot_dir()
    meta_path = directory / "meta.json"
    if not meta_path.exists():
        raise SnapshotError(
            f"no snapshot at {directory} (meta.json missing). "
            "Run `python scripts/fetch_data.py` and `python scripts/build_snapshot.py`, "
            "or check out the committed data/snapshot directory."
        )
    with open(meta_path, encoding="utf-8") as fh:
        return json.load(fh)


def load_snapshot(snapshot_dir: str | Path | None = None, verify: bool = True) -> tuple[LineageGraph, dict[str, Any]]:
    """Load a snapshot directory into a ``LineageGraph``; returns (graph, meta).

    Raises ``SnapshotError`` if files are missing, columns differ from the
    format, checksums do not match, or the edge/model counts disagree with
    ``meta.json``.
    """
    directory = Path(snapshot_dir) if snapshot_dir is not None else default_snapshot_dir()
    meta = load_meta(directory)
    for name in ("models.csv.gz", "edges.csv.gz"):
        path = directory / name
        if not path.exists():
            raise SnapshotError(f"{name} missing from {directory}")
        if verify:
            expected = meta.get("sha256", {}).get(name)
            if expected and _sha256(path) != expected:
                raise SnapshotError(f"{name}: checksum does not match meta.json")

    graph = LineageGraph()
    for model_id, author, created, downloads, likes, pipeline, library, lic, listed in _read_csv_gz(
            directory / "models.csv.gz", MODEL_COLUMNS):
        if listed == "1":
            record = ModelRecord(
                model_id=model_id, author=author or None, created_at=created or None,
                downloads=int(downloads or 0), likes=int(likes or 0), pipeline_tag=pipeline or None,
                library=library or None, license=lic or None,
            )
        else:
            record = ModelRecord.placeholder(model_id)
        graph.add_model(record)
    relations = {r.value: r for r in Relation}
    for parent_id, child_id, relation in _read_csv_gz(directory / "edges.csv.gz", EDGE_COLUMNS):
        if relation not in relations:
            raise SnapshotError(f"edges.csv.gz: unknown relation {relation!r}")
        graph.add_edge(parent_id, child_id, relations[relation])

    counts = meta.get("counts", {})
    if counts and (counts.get("models") != len(graph) or counts.get("edges") != graph.num_edges):
        raise SnapshotError(
            f"snapshot counts {len(graph)} models / {graph.num_edges} edges "
            f"do not match meta.json {counts}"
        )
    return graph, meta
