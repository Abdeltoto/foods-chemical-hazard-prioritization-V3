"""Document ingestion for the food chemical hazard prioritization pipeline.

The package prepares a PDF corpus *before* pipeline step T1: it imports local PDFs, downloads from
authorised public URLs, resolves DOIs through the Crossref API, rejects corrupt or non-PDF payloads,
detects duplicates by SHA-256, assigns T1-compatible document identifiers and records provenance and
licensing in a manifest. It never modifies the scientific pipeline.
"""
from .core import ingest_entries  # noqa: F401
from .registry import COLUMNS, read_manifest, write_manifest  # noqa: F401

__version__ = "1.0.0"
