"""Corpus manifest: column definition, controlled values, reading and writing.

Convention shared with the evidence schema: an unknown value is the string ``NR`` ("not reported"),
never a guess. A manifest never contains a value that was not read from a source or computed.
"""
from __future__ import annotations

import csv
from pathlib import Path

NR = "NR"

# Required by the project brief + fields needed for provenance and for T1 compatibility.
COLUMNS = [
    "doc_key",                  # stable human-readable key (manifest-controlled), also the PDF file stem
    "doc_id",                   # T1 identifier: "D" + sha1(<relative path>)[:10]
    "title",
    "authors",
    "year",
    "doi",
    "official_url",             # landing page / official record of the document
    "pdf_url",                  # direct PDF location, when known
    "document_type",            # journal_article | regulatory_report | guidance | technical_report | ...
    "hazard_category",          # one of HAZARD_CATEGORIES, ';'-separated when several
    "source_org",
    "license",                  # SPDX-style identifier as declared by the rights holder, or NR
    "license_url",
    "license_evidence",         # URL or statement from which the licence was read
    "redistribution_permission",  # one of REDISTRIBUTION
    "redistribution_conditions",
    "download_policy",          # auto | manual
    "sha256",
    "retrieval_date",           # UTC date of the retrieval that produced `sha256`
    "n_pages",
    "status",                   # one of STATUS
    "duplicate_of",
    "source_type",              # url | doi | local | manifest
    "notes",
]

HAZARD_CATEGORIES = [
    "mycotoxin", "metal_element", "pesticide", "process_contaminant", "pfas", "food_additive",
    "dietary_exposure", "toxicological_reference_value", "other", NR,
]
REDISTRIBUTION = {
    "yes": "licence explicitly permits redistribution of the document",
    "yes_with_conditions": "licence permits redistribution under stated conditions (see redistribution_conditions)",
    "no": "licence or terms do not permit redistribution",
    "unverified": "no licence statement could be read for this document: treat as not redistributable",
}
STATUS = ["pending", "downloaded", "imported", "reused", "duplicate", "invalid", "link_only", "failed", "checksum_mismatch"]
DOWNLOAD_POLICY = ["auto", "manual"]


def empty_row() -> dict[str, str]:
    return {c: NR for c in COLUMNS} | {"status": "pending"}


def read_manifest(path: str | Path) -> list[dict[str, str]]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            row = empty_row()
            row.update({k: (v if v not in (None, "") else NR) for k, v in r.items() if k in COLUMNS})
            rows.append(row)
    return rows


def write_manifest(rows: list[dict[str, str]], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, NR) for c in COLUMNS})
    tmp.replace(path)


def validate_row(row: dict[str, str]) -> list[str]:
    """Return a list of problems with a manifest row (empty when consistent)."""
    problems = []
    if row.get("redistribution_permission") not in REDISTRIBUTION:
        problems.append(f"redistribution_permission must be one of {sorted(REDISTRIBUTION)}")
    if row.get("download_policy") not in DOWNLOAD_POLICY:
        problems.append(f"download_policy must be one of {DOWNLOAD_POLICY}")
    for cat in str(row.get("hazard_category", NR)).split(";"):
        if cat.strip() not in HAZARD_CATEGORIES:
            problems.append(f"unknown hazard_category '{cat.strip()}'")
    if row.get("redistribution_permission") in ("yes", "yes_with_conditions") and row.get("license") in (NR, ""):
        problems.append("redistribution permitted but no licence recorded")
    if row.get("redistribution_permission") in ("yes", "yes_with_conditions") and row.get("license_evidence") in (NR, ""):
        problems.append("redistribution permitted but no licence evidence recorded")
    if row.get("download_policy") == "auto" and row.get("redistribution_permission") not in ("yes", "yes_with_conditions"):
        problems.append("download_policy 'auto' requires a verified redistribution permission; use 'manual' (official link only)")
    if row.get("download_policy") == "auto" and row.get("pdf_url") in (NR, "") and row.get("doi") in (NR, ""):
        problems.append("download_policy 'auto' requires a pdf_url or a DOI")
    if row.get("status") not in STATUS:
        problems.append(f"status must be one of {STATUS}")
    return problems
