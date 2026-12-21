# Corpus manifests

| File | Content |
|---|---|
| `demo_manifest.csv` | The 17-document open-access demonstration corpus (filled). Built by `scripts/build_demo_manifest.py`, checksums written by `python ingest.py --manifest data/demo_manifest.csv --update-manifest`. |
| `research_corpus_checksums.csv` | Checksum inventory of the study corpus, exported from T1 (`documents.csv`): `doc_id`, `sha1` of the PDF bytes, `n_pages`, `is_duplicate`, `duplicate_of`, one row per file (2,601 files; 2,458 analysed, 143 duplicates). No file name, title or content. To check that a PDF is the one used: `sha1sum file.pdf` (Linux), `shasum file.pdf` (macOS) or `Get-FileHash -Algorithm SHA1 file.pdf` (PowerShell), then look the value up in the `sha1` column. |
| `research_corpus_manifest.csv` | Header only. The authors complete it with `python ingest.py --inventory <corpus dir> --root <project root>` (identifier and checksum of each private PDF; nothing is copied). Left empty in the public repository: the published inventory is `research_corpus_checksums.csv` (no file names). |

The two manifests have the same columns and are kept **separate** so that the demonstration corpus can never be
mistaken for the corpus of the study. The demonstration corpus is independent of the study results: it was assembled from open-access
publications and official reports chosen to span the hazard categories, not from the study's evidence tables.

## Columns

| Column | Meaning |
|---|---|
| `doc_key` | Stable key of the document in the manifest; also the PDF file name stem |
| `doc_id` | Identifier used by T1: `"D" + sha1(path relative to the corpus root)[:10]`. Filled by `ingest.py` |
| `title`, `authors`, `year`, `doi` | Bibliographic data. For DOI documents they are read from Crossref, never typed |
| `official_url`, `pdf_url` | Official landing page; direct PDF link when one is known |
| `document_type` | `journal_article`, `regulatory_report`, `guidance`, `technical_report`, … |
| `hazard_category` | One or more (`;`-separated) of `mycotoxin`, `metal_element`, `pesticide`, `process_contaminant`, `pfas`, `food_additive`, `dietary_exposure`, `toxicological_reference_value`, `other` |
| `source_org` | Publisher or issuing body |
| `license`, `license_url`, `license_evidence` | Licence as declared by the rights holder (SPDX-style identifier) and where it was read |
| `redistribution_permission` | `yes`, `yes_with_conditions`, `no`, `unverified` |
| `redistribution_conditions` | Attribution, non-commercial, share-alike, no-derivatives… |
| `download_policy` | `auto` (the tool may fetch it) or `manual` (official link only) |
| `sha256`, `retrieval_date`, `n_pages` | Written at retrieval time |
| `status` | `pending`, `downloaded`, `imported`, `reused`, `duplicate`, `invalid`, `link_only`, `failed`, `checksum_mismatch` |
| `duplicate_of`, `source_type`, `notes` | Provenance |

**Missing metadata is `NR`**, never a guess. A row with `download_policy=auto` must have a verified permission
(`yes` or `yes_with_conditions`); `ingest.py` refuses to fetch any row that breaks this rule.
