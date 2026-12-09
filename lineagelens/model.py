"""Domain objects for LineageLens: relation types, license families and model records.

A *model record* describes one Hugging Face model repository as it appeared in a
snapshot. Records are immutable; the lineage graph (``lineagelens.graph``) owns
the relationships between them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

_WHITESPACE = re.compile(r"\s")


def has_whitespace(text: str) -> bool:
    """True if ``text`` contains any whitespace character (ids never do)."""
    return _WHITESPACE.search(text) is not None


class Relation(str, Enum):
    """How a child model was derived from one of its declared base models.

    The values mirror the Hub's ``base_model:<relation>:<id>`` tags. A plain
    ``base_model:<id>`` tag with no relation becomes ``UNSPECIFIED``.
    """

    FINETUNE = "finetune"
    ADAPTER = "adapter"
    QUANTIZED = "quantized"
    MERGE = "merge"
    UNSPECIFIED = "unspecified"

    @classmethod
    def parse(cls, text: str | None) -> "Relation":
        """Return the relation named by ``text``; unknown or empty text is UNSPECIFIED."""
        if not text:
            return cls.UNSPECIFIED
        try:
            return cls(text.strip().lower())
        except ValueError:
            return cls.UNSPECIFIED


#: When one child declares the same parent with several explicit relations, the
#: snapshot keeps exactly one. Lower rank wins; ties cannot occur because the
#: ranks are distinct. The order is a documented convention, not a claim about
#: which relation is "true" (see SPEC.md, data contract).
RELATION_PRIORITY: dict[Relation, int] = {
    Relation.MERGE: 0,
    Relation.ADAPTER: 1,
    Relation.QUANTIZED: 2,
    Relation.FINETUNE: 3,
    Relation.UNSPECIFIED: 4,
}


class LicenseFamily(str, Enum):
    """Coarse grouping of the Hub's ``license:<name>`` tags.

    The grouping exists to ask one question: does a derivative declare a more
    permissive license than the base model it descends from? It is a metadata
    comparison, not a legal judgment.
    """

    PERMISSIVE = "permissive"          # e.g. apache-2.0, mit, bsd-3-clause
    COPYLEFT = "copyleft"              # e.g. gpl-3.0, cc-by-sa-4.0
    NONCOMMERCIAL = "noncommercial"    # e.g. cc-by-nc-4.0
    VENDOR = "vendor"                  # custom model licenses with use policies: llama3.1, gemma, openrail
    OTHER = "other"                    # the Hub's literal "other" / "unknown" values
    NONE = "none"                      # no license tag at all

    @property
    def is_restricted(self) -> bool:
        """True for families that attach conditions a permissive license would drop."""
        return self in (LicenseFamily.VENDOR, LicenseFamily.NONCOMMERCIAL, LicenseFamily.COPYLEFT)


_PERMISSIVE = {
    "apache-2.0", "mit", "bsd", "bsd-2-clause", "bsd-3-clause", "bsd-3-clause-clear",
    "isc", "unlicense", "cc0-1.0", "cc-by-2.0", "cc-by-2.5", "cc-by-3.0", "cc-by-4.0",
    "artistic-2.0", "zlib", "wtfpl", "postgresql", "ecl-2.0", "afl-3.0", "bsl-1.0",
    "ncsa", "pddl", "odc-by", "cdla-permissive-1.0", "cdla-permissive-2.0", "mit-0",
}
_OTHER = {"other", "unknown"}


def license_family(license_name: str | None) -> LicenseFamily:
    """Map a Hub license identifier to a ``LicenseFamily``.

    Rules, applied in order to the lower-cased identifier:
      1. missing or empty -> NONE
      2. "other" / "unknown" -> OTHER
      3. contains "-nc" (cc-by-nc-*, cc-by-nc-sa-*, ...) -> NONCOMMERCIAL
      4. in the permissive list -> PERMISSIVE
      5. gpl / agpl / lgpl / mpl / epl / eupl / osl / cc-by-sa / gfdl -> COPYLEFT
      6. anything else (llama*, gemma, *openrail*, deepfloyd-if-license, ...) -> VENDOR
    """
    if not license_name or not license_name.strip():
        return LicenseFamily.NONE
    name = license_name.strip().lower()
    if name in _OTHER:
        return LicenseFamily.OTHER
    if "-nc" in name:
        return LicenseFamily.NONCOMMERCIAL
    if name in _PERMISSIVE:
        return LicenseFamily.PERMISSIVE
    if name.startswith(("gpl", "agpl", "lgpl", "mpl", "epl", "eupl", "osl", "cc-by-sa", "gfdl")):
        return LicenseFamily.COPYLEFT
    return LicenseFamily.VENDOR


def canonical_key(model_id: str) -> str:
    """Return the lookup key for a model id.

    Hub repository ids are matched case-insensitively (``Meta-Llama/X`` and
    ``meta-llama/x`` name the same repository), so every id is keyed by its
    stripped, lower-cased form. The original spelling is kept on the record.

    >>> canonical_key("  Meta-Llama/Llama-3.1-8B ")
    'meta-llama/llama-3.1-8b'
    """
    key = model_id.strip().lower()
    if not key:
        raise ValueError("model id must be a non-empty string")
    return key


@dataclass(frozen=True)
class ModelRecord:
    """One model repository in a snapshot.

    Invariants (enforced in ``__post_init__``):
      * ``model_id`` is non-empty and contains no whitespace.
      * ``key == canonical_key(model_id)``.
      * ``downloads >= 0`` and ``likes >= 0``.
      * ``license`` is ``None`` or a non-empty lower-case string.
      * ``listed`` is False only for *placeholder* records: ids that some model
        declared as a parent but that the snapshot's listing did not contain
        (deleted, private, renamed or mistyped). Placeholders carry no metadata.
    """

    model_id: str
    author: str | None = None
    created_at: str | None = None
    downloads: int = 0
    likes: int = 0
    pipeline_tag: str | None = None
    library: str | None = None
    license: str | None = None
    listed: bool = True

    def __post_init__(self) -> None:
        if not self.model_id or has_whitespace(self.model_id):
            raise ValueError(f"invalid model id: {self.model_id!r}")
        if self.downloads < 0 or self.likes < 0:
            raise ValueError("downloads and likes must be non-negative")
        if self.license is not None and (not self.license or self.license != self.license.lower()):
            raise ValueError(f"license must be None or lower-case: {self.license!r}")
        if not self.listed and any(
            v for v in (self.author, self.created_at, self.pipeline_tag, self.library, self.license)
        ):
            raise ValueError("placeholder records must not carry metadata")

    @property
    def key(self) -> str:
        """Case-insensitive lookup key (see ``canonical_key``)."""
        return canonical_key(self.model_id)

    @property
    def owner(self) -> str:
        """The namespace before the slash, or the whole id for legacy un-namespaced ids."""
        return self.model_id.split("/", 1)[0]

    @property
    def license_family(self) -> LicenseFamily:
        """The coarse license family of this record's declared license."""
        return license_family(self.license)

    @classmethod
    def placeholder(cls, model_id: str) -> "ModelRecord":
        """A record for a parent id that is referenced but not listed in the snapshot."""
        return cls(model_id=model_id.strip(), listed=False)
