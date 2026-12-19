# Ingestion module

```bash
python ingest.py --source ./my_documents                  # local PDFs (recursive)
python ingest.py --manifest data/demo_manifest.csv        # documents listed in a manifest
python ingest.py --demo                                   # the demonstration corpus (= --manifest data/demo_manifest.csv, out workspace/demo)
python ingest.py --doi 10.3390/foods12010001              # metadata and licence from Crossref
python ingest.py --url https://example.org/report.pdf --license CC-BY-4.0   # a public https URL you may download
python ingest.py --inventory /path/to/private/corpus --root /path/to/project   # checksum inventory, no copy
```

Common options: `--out DIR`, `--dry-run`, `--force`, `--include-manual`, `--max-mb`, `--mailto you@example.org`
(contact address sent to Crossref), `--update-manifest` (maintainers: write checksums back into a manifest).

## What it does

1. **Obtain** each document: copy a local file, download from an https URL on a public host (size cap, redirect
   check, no private address), or resolve a DOI through Crossref. A document already present and valid is reused.
2. **Validate the PDF**: `%PDF-` header, end-of-file marker (a truncated download is rejected even though PDF readers can
   repair it), opens with PyMuPDF, at least one page, not password-protected. A web page returned in place of a
   PDF (consent, login or bot-challenge page) is detected and reported; the file is then to be downloaded manually.
3. **Identify**: SHA-256 of the bytes; stable `doc_id` computed with T1's rule from the path of the file inside the corpus folder.
4. **Detect duplicates** by checksum, within the run and against the existing registry; a duplicate is registered with `duplicate_of` and not copied again.
5. **Record provenance and licence** in `<out>/corpus_manifest.csv` (columns in `data/README.md`). A licence typed by the user
   with `--license` is recorded as declared, never promoted to a redistribution permission.
6. Compare with a manifest checksum when there is one: a mismatch is a warning (`checksum_mismatch`), because publishers re-render files.

The corpus is stored as `<out>/corpus/<doc_key>.pdf`, which is exactly what `run_pipeline.py` and T1 read.

## What it never does

* It never writes inside the tracked part of the repository (default output `workspace/`, git-ignored).
* It never commits or copies the private research corpus. `--inventory` stores identifiers and checksums only.
* It does not bypass bot challenges, paywalls or login pages. Documents that need them are `link_only`: open the official URL yourself and use `--source`.
* It does not interpret a licence it cannot read: an unknown licence is `unverified` and handled as not redistributable.
