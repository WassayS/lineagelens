"""LineageLens: a lineage graph of open AI models on the Hugging Face Hub.

Modules
-------
model     domain records: ModelRecord, Relation, license families
graph     LineageGraph: the indexed DAG and its traversals (the chosen structure)
baseline  FlatLineageTable and tree-style counting (the alternative it is compared with)
ingest    raw Hub API rows -> cleaned LineageGraph, with a CleaningReport
crawl     resumable downloader for the Hub's public model listing
snapshot  frozen, checksummed CSV snapshots
analysis  leaderboard, license drift, summaries built on the graph
cli       command-line interface (python -m lineagelens)
"""

from .graph import LineageGraph, OpCounter, UnknownModelError
from .model import LicenseFamily, ModelRecord, Relation, canonical_key, license_family

__all__ = [
    "LineageGraph", "OpCounter", "UnknownModelError",
    "LicenseFamily", "ModelRecord", "Relation", "canonical_key", "license_family",
]
__version__ = "1.0.0"
