"""Ingestion engine: turn manifest rows or raw sources into a validated, de-duplicated PDF corpus."""
from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .pdfcheck import validate_pdf
from .registry import COLUMNS, NR, empty_row, read_manifest, validate_row, write_manifest
from .sources import (SourceError, crossref_lookup, download, iter_local_pdfs, normalise_doi,
                      permission_from_spdx, read_local, spdx_from_url)

CORPUS_DIRNAME = "corpus"
REGISTRY_NAME = "corpus_manifest.csv"


def doc_id_for(rel_path: str) -> str:
    """Same rule as `doc_id_for` in output/v2/code/t1_preprocess.py (checked by a regression test):
    a document keeps its identifier as long as its path relative to the corpus root is unchanged."""
    return "D" + hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:10]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")[:80]


@dataclass
class Options:
    out_dir: Path
    mailto: str | None = None
    max_mb: int = 150
    force: bool = False              # re-download even when a valid copy exists
    dry_run: bool = False
    include_manual: bool = False     # also fetch rows whose download_policy is 'manual' (local use only)
    log: callable = print
    seen_sha: dict[str, str] = field(default_factory=dict)
    run_sha: dict[str, str] = field(default_factory=dict)    # digests registered during this run only


@dataclass
class Result:
    rows: list[dict[str, str]]
    counts: dict[str, int]
    problems: list[str]


def _now_date() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _finalise(row: dict, data: bytes, opts: Options, source_type: str) -> dict:
    """Validate payload, detect duplicates, write the PDF. Mutates and returns the row."""
    chk = validate_pdf(data)
    if not chk.ok:
        row["status"] = "invalid"
        row["notes"] = _append(row.get("notes"), f"rejected: {chk.reason}")
        return row
    digest = sha256_hex(data)
    expected = row.get("sha256", NR)
    if row.get("doc_key", NR) == NR:
        row["doc_key"] = f"{source_type.upper()}-{digest[:12]}"
        if digest in opts.run_sha:       # identical bytes already imported earlier in this run: keep one copy, log the other
            n = sum(1 for k in opts.run_sha.values() if k.startswith(row["doc_key"])) + 1
            first = opts.run_sha[digest]
            row["doc_key"] = f"{row['doc_key']}-dup{n}"
            row["doc_id"] = doc_id_for(f"{CORPUS_DIRNAME}/{row['doc_key']}.pdf")
            row.update(status="duplicate", duplicate_of=first, sha256=digest, n_pages=str(chk.n_pages))
            opts.run_sha[f"{digest}#{n}"] = row["doc_key"]
            return row
    rel = f"{CORPUS_DIRNAME}/{row['doc_key']}.pdf"
    row["doc_id"] = doc_id_for(rel)
    other = opts.seen_sha.get(digest)
    if other and other != row["doc_key"]:
        row.update(status="duplicate", duplicate_of=other, sha256=digest, n_pages=str(chk.n_pages))
        return row
    if expected not in (NR, "") and expected != digest:
        row["notes"] = _append(row.get("notes"), f"checksum differs from the manifest value ({expected[:12]}...): "
                                                 "the publisher may have re-issued the file; scientific content must be compared before use")
        row["status"] = "checksum_mismatch"
    else:
        row["status"] = "reused" if row.get("_reused") else ("imported" if source_type == "local" else "downloaded")
    row.update(sha256=digest, n_pages=str(chk.n_pages), retrieval_date=row.get("retrieval_date") if row.get("_reused") and row.get("retrieval_date") != NR else _now_date())
    if chk.has_text_layer is False:
        row["notes"] = _append(row.get("notes"), "no text layer on the first pages: optical character recognition may be needed (T1 flags ocr_needed)")
    opts.seen_sha[digest] = row["doc_key"]
    opts.run_sha[digest] = row["doc_key"]
    if not opts.dry_run:
        dest = opts.out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not (dest.exists() and dest.read_bytes() == data):
            tmp = dest.with_suffix(".pdf.part")
            tmp.write_bytes(data)
            tmp.replace(dest)
    return row


def _append(old: str | None, new: str) -> str:
    return new if old in (None, "", NR) else f"{old}; {new}"


def _existing_copy(row: dict, opts: Options) -> bytes | None:
    if opts.force or row.get("doc_key", NR) == NR:
        return None
    p = opts.out_dir / CORPUS_DIRNAME / f"{row['doc_key']}.pdf"
    return p.read_bytes() if p.exists() else None


def process_row(row: dict, opts: Options) -> dict:
    """Obtain one manifest row: reuse, download or mark as link-only."""
    row = {**empty_row(), **row}
    key = row["doc_key"]
    if row["download_policy"] == "manual" and not opts.include_manual:
        row["status"] = "link_only"
        opts.log(f"[link-only ] {key}: download manually from {row['official_url']}")
        return row
    cached = _existing_copy(row, opts)
    if cached is not None:
        row["_reused"] = True
        row = _finalise(row, cached, opts, "manifest")
        row.pop("_reused", None)
        opts.log(f"[{row['status']:<10}] {key}")
        return row
    url = row["pdf_url"]
    if url == NR and row["doi"] != NR:
        try:
            meta = crossref_lookup(row["doi"], opts.mailto)
            url = meta["pdf_url"]
            row["pdf_url"] = url
        except SourceError as exc:
            row["status"], row["notes"] = "failed", _append(row["notes"], str(exc))
            opts.log(f"[failed    ] {key}: {exc}")
            return row
    if url == NR:
        row["status"], row["notes"] = "failed", _append(row["notes"], "no PDF URL known; add pdf_url to the manifest or download manually")
        opts.log(f"[failed    ] {key}: no PDF URL")
        return row
    if opts.dry_run:
        row["status"] = "pending"
        opts.log(f"[dry-run   ] {key}: would download {url}")
        return row
    try:
        data, _info = download(url, max_mb=opts.max_mb)
    except SourceError as exc:
        row["status"], row["notes"] = "failed", _append(row["notes"], str(exc))
        opts.log(f"[failed    ] {key}: {exc}")
        return row
    row = _finalise(row, data, opts, "manifest")
    opts.log(f"[{row['status']:<10}] {key}" + (f": {row['notes']}" if row["status"] in ("invalid", "checksum_mismatch") else ""))
    return row


def rows_from_local(source: str | Path, opts: Options, license_id: str = NR, hazard: str = NR) -> list[dict]:
    rows = []
    for p in iter_local_pdfs(source):
        try:
            data = read_local(p, opts.max_mb)
        except SourceError as exc:
            rows.append({**empty_row(), "status": "failed", "notes": str(exc), "source_type": "local"})
            continue
        chk = validate_pdf(data)
        row = empty_row()
        row.update(source_type="local", license=license_id, hazard_category=hazard, download_policy="auto",
                   title=chk.title or NR, notes=f"imported from local file '{p.name}'" + ("; title read from PDF metadata" if chk.title else ""))
        if license_id != NR:
            # A licence string typed by the user is recorded as declared, but never interpreted as a permission.
            row["redistribution_permission"] = "unverified"
            row["license_evidence"] = "declared by the importing user; not verified"
        else:
            row["redistribution_permission"] = "unverified"
        row = _finalise(row, data, opts, "local")
        opts.log(f"[{row['status']:<10}] {p.name} -> {row.get('doc_key', NR)}" + (f": {row['notes']}" if row["status"] == "invalid" else ""))
        rows.append(row)
    return rows


def row_from_url(url: str, opts: Options, license_id: str = NR, hazard: str = NR) -> dict:
    row = empty_row()
    row.update(source_type="url", pdf_url=url, official_url=url, license=license_id, hazard_category=hazard,
               redistribution_permission="unverified", download_policy="auto")
    try:
        data, info = download(url, max_mb=opts.max_mb)
    except SourceError as exc:
        row.update(status="failed", notes=str(exc))
        opts.log(f"[failed    ] {url}: {exc}")
        return row
    row = _finalise(row, data, opts, "url")
    opts.log(f"[{row['status']:<10}] {url} -> {row.get('doc_key', NR)}")
    return row


def row_from_doi(doi: str, opts: Options, hazard: str = NR) -> dict:
    row = empty_row()
    try:
        meta = crossref_lookup(doi, opts.mailto)
    except SourceError as exc:
        row.update(status="failed", doi=doi, source_type="doi", notes=str(exc))
        opts.log(f"[failed    ] {doi}: {exc}")
        return row
    row.update(meta)
    row.update(source_type="doi", hazard_category=hazard, doc_key="DOI-" + _slug(meta["doi"].replace("/", "_")))
    row["download_policy"] = "auto" if meta["redistribution_permission"].startswith("yes") and meta["pdf_url"] != NR else "manual"
    return process_row(row, opts)


def merge_registry(previous: list[dict], new: list[dict]) -> list[dict]:
    """Registry rows keyed by doc_key; new rows replace older ones, other rows are kept."""
    by_key = {r["doc_key"]: r for r in previous if r.get("doc_key") not in (NR, "")}
    order = list(by_key)
    for r in new:
        k = r.get("doc_key", NR)
        if k == NR:
            continue
        if k not in by_key:
            order.append(k)
        by_key[k] = {c: r.get(c, NR) for c in COLUMNS}
    return [by_key[k] for k in order]


def ingest_entries(rows: list[dict], opts: Options) -> Result:
    """Process manifest-style rows (see registry.COLUMNS) and update `<out_dir>/corpus_manifest.csv`."""
    out = opts.out_dir
    reg_path = out / REGISTRY_NAME
    previous = read_manifest(reg_path) if reg_path.exists() else []
    for r in previous:
        if r["sha256"] != NR and r["status"] not in ("duplicate", "invalid", "failed"):
            opts.seen_sha.setdefault(r["sha256"], r["doc_key"])
    problems: list[str] = []
    done = []
    for r in rows:
        probs = validate_row({**empty_row(), **r}) if r.get("source_type") in (None, "manifest", NR) else []
        problems += [f"{r.get('doc_key', '?')}: {p}" for p in probs]
        if probs:       # an inconsistent row (e.g. auto download without a verified permission) is never fetched
            bad = {**empty_row(), **r}
            bad["status"] = "failed"
            bad["notes"] = _append(bad.get("notes"), "not fetched, manifest row inconsistent: " + "; ".join(probs))
            opts.log(f"[rejected  ] {bad.get('doc_key', '?')}: " + "; ".join(probs))
            done.append(bad)
            continue
        done.append(process_row(r, opts))
    counts: dict[str, int] = {}
    for r in done:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    result = Result(done, counts, problems)
    if not opts.dry_run:
        write_manifest(merge_registry(previous, done), reg_path)
    return result


def finish_rows(new_rows: list[dict], opts: Options) -> Result:
    """Register rows produced by `rows_from_local`, `row_from_url` or `row_from_doi`."""
    reg_path = opts.out_dir / REGISTRY_NAME
    previous = read_manifest(reg_path) if reg_path.exists() else []
    counts: dict[str, int] = {}
    for r in new_rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    if not opts.dry_run:
        write_manifest(merge_registry(previous, new_rows), reg_path)
    return Result(new_rows, counts, [])


def update_manifest_file(manifest_path: Path, rows: list[dict]) -> None:
    """Write checksums, page counts, T1 identifiers and retrieval dates back into a curated manifest.

    Only fields computed by ingestion are touched; curated metadata and licence fields are left as is.
    """
    original = read_manifest(manifest_path)
    by_key = {r["doc_key"]: r for r in rows}
    for r in original:
        got = by_key.get(r["doc_key"])
        if got and got["status"] in ("downloaded", "reused", "imported") and got["sha256"] != NR:
            for f in ("doc_id", "sha256", "n_pages", "retrieval_date"):
                r[f] = got[f]
            r["status"] = "pending"
    write_manifest(original, manifest_path)
