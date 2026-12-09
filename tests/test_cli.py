"""Every CLI command runs against a snapshot and prints what its contract promises."""

import pytest

from lineagelens.cli import format_table, main
from lineagelens.snapshot import write_snapshot


@pytest.fixture
def snap(fixture_graph, tmp_path):
    write_snapshot(fixture_graph, tmp_path, {
        "description": "fixture snapshot", "scope": "test rows",
        "cleaning_report": {"dangling_edges": 2},
    })
    return str(tmp_path)


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_stats(snap, capsys):
    code, out, _ = run(capsys, "--snapshot", snap, "stats")
    assert code == 0 and "fixture snapshot" in out and "lineage edges" in out
    assert "Longest derivation chain (4 hops)" in out


def test_info_shows_parents_roots_and_license_finding(snap, capsys):
    code, out, _ = run(capsys, "--snapshot", snap, "info", "SOMEONE/llama-chat-ft")
    assert code == 0
    assert "meta-llama/Llama-3.1-8B-Instruct  [finetune]" in out
    assert "permissive_from_restricted" in out
    assert "Distinct descendants (all hops): 2" in out


def test_info_unlisted_placeholder(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "info", "deleted-org/gone-model")
    assert "unlisted" in out


def test_descendants_with_hops_and_relation(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "descendants", "meta-llama/Llama-3.1-8B", "--hops", "1")
    assert out.startswith("3 distinct models derive from meta-llama/Llama-3.1-8B within 1 hops")
    _, out, _ = run(capsys, "--snapshot", snap, "descendants", "meta-llama/Llama-3.1-8B-Instruct",
                    "--relation", "quantized")
    assert out.startswith("1 distinct models")


def test_leaderboard_shows_overcount(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "leaderboard", "--top", "2")
    line = next(ln for ln in out.splitlines() if ln.startswith("1 "))
    assert "meta-llama/Llama-3.1-8B " in line and " 8 " in line and "10" in line and "+2" in line


def test_relate_and_unrelated(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "relate", "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF", "x/case-ft")
    assert "meta-llama/Llama-3.1-8B-Instruct  (1 hops to A, 1 hops to B)" in out
    _, out, _ = run(capsys, "--snapshot", snap, "relate", "z/gpt2-ft", "x/case-ft")
    assert "share no declared lineage" in out


def test_licenses_and_quality(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "licenses")
    assert "meta-llama/Llama-3.1-8B" in out and "28.6%" in out
    _, out, _ = run(capsys, "--snapshot", snap, "quality")
    assert "cyc/a <-> cyc/b" in out and "Deleted-Org/gone-model" in out and "all hold" in out


def test_search(snap, capsys):
    _, out, _ = run(capsys, "--snapshot", snap, "search", "gguf")
    assert "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF" in out


def test_unknown_model_suggests_matches(snap, capsys):
    with pytest.raises(SystemExit) as err:
        main(["--snapshot", snap, "info", "meta-llama/llama-chat-ft"])
    assert "did you mean" in str(err.value) and "someone/llama-chat-ft" in str(err.value)


def test_missing_snapshot_and_bad_hops_exit_2(tmp_path, snap, capsys):
    code, _, err = run(capsys, "--snapshot", str(tmp_path / "none"), "stats")
    assert code == 2 and "fetch_data.py" in err
    code, _, err = run(capsys, "--snapshot", snap, "descendants", "cyc/a", "--hops", "-1")
    assert code == 2


def test_format_table_alignment():
    text = format_table(["name", "n"], [("a", 5), ("bbb", 120)])
    assert text.splitlines() == ["name    n", "----  ---", "a       5", "bbb   120"]
