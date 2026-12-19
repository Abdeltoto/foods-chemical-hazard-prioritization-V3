#!/usr/bin/env python3
"""Corpus ingestion CLI (see ingestion/ and docs/INGESTION.md).

  python ingest.py --source ./my_documents                 # import local PDFs
  python ingest.py --manifest data/demo_manifest.csv        # fetch the documents listed in a manifest
  python ingest.py --demo                                   # fetch the demonstration corpus
  python ingest.py --doi 10.3390/nu13124450                 # resolve a DOI through Crossref
  python ingest.py --url https://example.org/report.pdf     # download an authorised public URL
  python ingest.py --inventory /path/to/research/corpus     # checksum inventory of a private corpus (no copy)

Nothing is written inside the tracked part of the repository: the corpus goes to `--out`
(default `workspace/<mode>/`, git-ignored). The private research corpus is never copied.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))

from ingestion.core import (CORPUS_DIRNAME, REGISTRY_NAME, Options, doc_id_for, finish_rows,  # noqa: E402
                            ingest_entries, row_from_doi, row_from_url, rows_from_local, sha256_hex,
                            update_manifest_file)
from ingestion.pdfcheck import validate_pdf  # noqa: E402
from ingestion.registry import COLUMNS, NR, empty_row, read_manifest, write_manifest  # noqa: E402

DEMO_MANIFEST = REPO / "data" / "demo_manifest.csv"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_argument_group("sources (combine freely)")
    src.add_argument("--source", action="append", default=[], metavar="PATH", help="local PDF file or folder (recursive)")
    src.add_argument("--manifest", action="append", default=[], metavar="CSV", help="curated manifest (see data/README.md)")
    src.add_argument("--demo", action="store_true", help="fetch data/demo_manifest.csv into workspace/demo")
    src.add_argument("--doi", action="append", default=[], metavar="DOI", help="DOI resolved through Crossref (metadata, licence, PDF link)")
    src.add_argument("--url", action="append", default=[], metavar="URL", help="https URL of a PDF you are authorised to download")
    src.add_argument("--inventory", metavar="DIR", help="write a checksum inventory of a private corpus; nothing is copied")
    opt = ap.add_argument_group("options")
    opt.add_argument("--out", metavar="DIR", help="output folder (default: workspace/demo for --demo, else workspace/custom)")
    opt.add_argument("--license", default=NR, help="licence you declare for --source/--url documents (recorded, never interpreted as a permission)")
    opt.add_argument("--hazard-category", default=NR, help="chemical hazard category recorded for --source/--url/--doi documents")
    opt.add_argument("--include-manual", action="store_true", help="also fetch rows marked download_policy=manual (local use only; do not redistribute)")
    opt.add_argument("--force", action="store_true", help="download again even if a valid copy exists")
    opt.add_argument("--dry-run", action="store_true", help="show what would be done; write nothing")
    opt.add_argument("--update-manifest", action="store_true", help="write sha256, page count, T1 doc_id and retrieval date back into each --manifest file (maintainers)")
    opt.add_argument("--mailto", default=os.environ.get("FCHP_MAILTO"), help="contact e-mail sent to Crossref (polite pool); env FCHP_MAILTO")
    opt.add_argument("--max-mb", type=int, default=150, help="size limit per document (default 150)")
    opt.add_argument("--root", metavar="DIR", help="with --inventory: directory that doc ids are relative to (default: parent of the corpus)")
    opt.add_argument("--inventory-out", metavar="CSV", help="with --inventory: output file (default: data/research_corpus_manifest.csv)")
    opt.add_argument("--no-filenames", action="store_true", help="with --inventory: do not record file names")
    return ap


def run_inventory(args) -> int:
    corpus = Path(args.inventory).expanduser().resolve()
    if not corpus.is_dir():
        print(f"error: not a directory: {corpus}", file=sys.stderr)
        return 2
    root = Path(args.root).expanduser().resolve() if args.root else corpus.parent
    out = Path(args.inventory_out) if args.inventory_out else REPO / "data" / "research_corpus_manifest.csv"
    existing = {r["doc_id"]: r for r in read_manifest(out)} if out.exists() else {}
    rows, bad = [], 0
    for p in sorted(corpus.rglob("*.pdf")):
        try:
            rel = str(p.relative_to(root))
        except ValueError:
            print(f"error: {p} is not under --root {root}", file=sys.stderr)
            return 2
        data = p.read_bytes()
        chk = validate_pdf(data)
        did = doc_id_for(rel)
        r = {**empty_row(), **existing.get(did, {})}
        r.update(doc_key=did, doc_id=did, sha256=sha256_hex(data), n_pages=str(chk.n_pages) if chk.ok else NR,
                 source_type="local", download_policy="manual", redistribution_permission=r.get("redistribution_permission", "unverified"),
                 status="pending" if chk.ok else "invalid")
        if not chk.ok:
            bad += 1
            r["notes"] = f"invalid PDF: {chk.reason}"
        elif not args.no_filenames and r["notes"] == NR:
            r["notes"] = f"file: {p.name}"
        rows.append(r)
    write_manifest(rows, out)
    print(f"inventory: {len(rows)} PDFs ({bad} invalid) -> {out}")
    print("Bibliographic metadata, licence and permission columns are left as NR / unverified for the authors to complete.")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.inventory:
        return run_inventory(args)
    manifests = [Path(m) for m in args.manifest] + ([DEMO_MANIFEST] if args.demo else [])
    if not (manifests or args.source or args.doi or args.url):
        build_parser().print_help()
        return 2
    out = Path(args.out) if args.out else REPO / "workspace" / ("demo" if args.demo else "custom")
    opts = Options(out_dir=out.resolve(), mailto=args.mailto, max_mb=args.max_mb, force=args.force,
                   dry_run=args.dry_run, include_manual=args.include_manual)
    print(f"output folder: {opts.out_dir}  (corpus in {CORPUS_DIRNAME}/, registry {REGISTRY_NAME})")
    all_rows, problems = [], []
    for m in manifests:
        if not m.exists():
            print(f"error: manifest not found: {m}", file=sys.stderr)
            return 2
        res = ingest_entries(read_manifest(m), opts)
        all_rows += res.rows
        problems += res.problems
        if args.update_manifest and not args.dry_run:
            update_manifest_file(m, res.rows)
            print(f"manifest updated: {m}")
    new = []
    for s in args.source:
        new += rows_from_local(s, opts, args.license, args.hazard_category)
    new += [row_from_url(u, opts, args.license, args.hazard_category) for u in args.url]
    new += [row_from_doi(d, opts, args.hazard_category) for d in args.doi]
    if new:
        all_rows += finish_rows(new, opts).rows
    counts: dict[str, int] = {}
    for r in all_rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("summary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "nothing to do")
    for p in problems:
        print("manifest problem:", p, file=sys.stderr)
    links = [r for r in all_rows if r["status"] == "link_only"]
    if links:
        print(f"\n{len(links)} document(s) are not fetched automatically (licence or access conditions); official links:")
        for r in links:
            print(f"  {r['doc_key']}: {r['official_url']}  [{r['license']}; {r['redistribution_permission']}]")
    failed = [r for r in all_rows if r["status"] in ("failed", "invalid")]
    return 1 if failed or problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
