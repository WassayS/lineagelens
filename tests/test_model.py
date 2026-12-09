"""Domain records: ids, relations, license families and record invariants."""

import pytest

from lineagelens.model import (
    LicenseFamily, ModelRecord, Relation, canonical_key, license_family,
)


def test_canonical_key_is_case_and_space_insensitive():
    assert canonical_key("  Meta-Llama/Llama-3.1-8B ") == "meta-llama/llama-3.1-8b"


@pytest.mark.parametrize("bad", ["", "   "])
def test_canonical_key_rejects_empty(bad):
    with pytest.raises(ValueError):
        canonical_key(bad)


@pytest.mark.parametrize("text,expected", [
    ("finetune", Relation.FINETUNE), ("QUANTIZED", Relation.QUANTIZED), (" merge ", Relation.MERGE),
    ("adapter", Relation.ADAPTER), ("", Relation.UNSPECIFIED), (None, Relation.UNSPECIFIED),
    ("distilled", Relation.UNSPECIFIED),
])
def test_relation_parse(text, expected):
    assert Relation.parse(text) is expected


@pytest.mark.parametrize("lic,family", [
    (None, LicenseFamily.NONE), ("", LicenseFamily.NONE),
    ("apache-2.0", LicenseFamily.PERMISSIVE), ("MIT", LicenseFamily.PERMISSIVE),
    ("cc-by-4.0", LicenseFamily.PERMISSIVE),
    ("cc-by-nc-4.0", LicenseFamily.NONCOMMERCIAL), ("cc-by-nc-sa-4.0", LicenseFamily.NONCOMMERCIAL),
    ("gpl-3.0", LicenseFamily.COPYLEFT), ("cc-by-sa-4.0", LicenseFamily.COPYLEFT),
    ("llama3.1", LicenseFamily.VENDOR), ("gemma", LicenseFamily.VENDOR),
    ("creativeml-openrail-m", LicenseFamily.VENDOR),
    ("other", LicenseFamily.OTHER), ("unknown", LicenseFamily.OTHER),
])
def test_license_family(lic, family):
    assert license_family(lic) is family


def test_restricted_families():
    assert {f for f in LicenseFamily if f.is_restricted} == {
        LicenseFamily.VENDOR, LicenseFamily.NONCOMMERCIAL, LicenseFamily.COPYLEFT}


def test_record_key_owner_and_family():
    rec = ModelRecord("Meta-Llama/Llama-3.1-8B", license="llama3.1")
    assert rec.key == "meta-llama/llama-3.1-8b"
    assert rec.owner == "Meta-Llama"
    assert rec.license_family is LicenseFamily.VENDOR
    assert ModelRecord("gpt2").owner == "gpt2"


@pytest.mark.parametrize("kwargs", [
    {"model_id": ""}, {"model_id": "has space/x"}, {"model_id": "a/b", "downloads": -1},
    {"model_id": "a/b", "likes": -5}, {"model_id": "a/b", "license": "MIT"}, {"model_id": "a/b", "license": ""},
])
def test_record_invariants_reject_bad_values(kwargs):
    with pytest.raises(ValueError):
        ModelRecord(**kwargs)


def test_placeholder_carries_no_metadata():
    ph = ModelRecord.placeholder(" Deleted/Gone ")
    assert ph.model_id == "Deleted/Gone" and not ph.listed and ph.license is None
    with pytest.raises(ValueError):
        ModelRecord("a/b", listed=False, license="mit")
