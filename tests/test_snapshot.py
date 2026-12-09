"""Snapshot files: round trip, determinism, and refusal to load corrupted data."""

import gzip
import json

import pytest

from lineagelens.snapshot import SnapshotError, load_meta, load_snapshot, write_snapshot


def test_round_trip_preserves_graph(fixture_graph, tmp_path):
    write_snapshot(fixture_graph, tmp_path, {"description": "fixture"})
    loaded, meta = load_snapshot(tmp_path)
    assert meta["counts"] == {"models": len(fixture_graph), "edges": fixture_graph.num_edges}
    assert sorted(loaded.edges()) == sorted(fixture_graph.edges())
    for rec in fixture_graph.records():
        assert loaded.record(rec.model_id) == rec
    assert loaded.check_invariants() == []


def test_writes_are_byte_identical(fixture_graph, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_snapshot(fixture_graph, a, {"description": "x"})
    write_snapshot(fixture_graph, b, {"description": "x"})
    for name in ("models.csv.gz", "edges.csv.gz", "meta.json"):
        assert (a / name).read_bytes() == (b / name).read_bytes()


def test_checksum_mismatch_is_rejected(fixture_graph, tmp_path):
    write_snapshot(fixture_graph, tmp_path, {})
    data = gzip.decompress((tmp_path / "edges.csv.gz").read_bytes()).decode().splitlines()
    (tmp_path / "edges.csv.gz").write_bytes(gzip.compress(("\n".join(data[:-1]) + "\n").encode()))
    with pytest.raises(SnapshotError, match="checksum"):
        load_snapshot(tmp_path)


def test_count_mismatch_is_rejected_even_without_checksums(fixture_graph, tmp_path):
    write_snapshot(fixture_graph, tmp_path, {})
    meta = json.loads((tmp_path / "meta.json").read_text())
    meta["counts"]["edges"] += 1
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    with pytest.raises(SnapshotError, match="do not match"):
        load_snapshot(tmp_path, verify=False)


def test_wrong_columns_rejected(fixture_graph, tmp_path):
    write_snapshot(fixture_graph, tmp_path, {})
    (tmp_path / "edges.csv.gz").write_bytes(gzip.compress(b"parent,child\na,b\n"))
    with pytest.raises(SnapshotError, match="expected columns"):
        load_snapshot(tmp_path, verify=False)


def test_missing_snapshot_explains_how_to_get_one(tmp_path):
    with pytest.raises(SnapshotError, match="fetch_data.py"):
        load_meta(tmp_path / "nowhere")
