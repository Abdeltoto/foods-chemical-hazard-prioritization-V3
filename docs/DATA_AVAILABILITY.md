# Data availability and copyright

## What is in the repository

* Code (Apache-2.0), the LLM prompt, rule files, schemas, blank validation templates (instructions, column headers and drop-down lists, no data row) and documentation (CC BY 4.0).
* `data/demo_manifest.csv`: bibliographic and licence metadata of 17 open-access documents. **No PDF.**
* `data/research_corpus_checksums.csv`: SHA-1 checksum, T1 identifier and page count of each PDF of the study corpus
  (2,601 files; 2,458 analysed, 143 duplicates). No file name, title or content: it only lets a reader check that a PDF
  they obtained themselves is one of the documents used.
* `data/research_corpus_manifest.csv`: header only. It is filled by the authors with `ingest.py --inventory`
  (identifier, checksum, file name optional, page count); it never contains document content.

## What is not in the repository, and why

| Item | Reason | How to obtain it |
|---|---|---|
| Source PDFs of the research corpus | Publisher copyright | Reassemble from the literature search of the manuscript; the checksum inventory lets you verify identity |
| Extracted evidence records, intermediate data | Derived from copyrighted text (verbatim passages) | Regenerate from your own copy of the corpus |
| Records sampled for validation, completed validation workbooks | Extracted study records that quote source passages; reviewer data | On reasonable request to the authors |
| Chemi export, PubChem summary | Third-party data not licensed for redistribution here | From the original providers |
| FDA TDS, NHANES/WWEIA, crosswalk, Canadian master workbook | Public (US) or expert-produced (Canada), large; not redistributed here | See `docs/REPRODUCING_THE_STUDY.md` |

The supplementary tables published with the article contain the study's results.

## Demonstration corpus: licence handling

* Each document was checked individually. The evidence read (publisher licence statement, Europe PMC/Crossref
  record, or the licence printed in the PDF) is stored in the `license_evidence` column.
* Redistribution permission is one of `yes`, `yes_with_conditions`, `no`, `unverified`. **Free access is not permission.**
* `download_policy=auto` is allowed only for `yes` / `yes_with_conditions`; the tool refuses a manifest row that violates this.
* Even then, **no PDF is committed**: `ingest.py` downloads each file from its publisher at run time. The repository therefore
  carries no third-party content, and CC BY-ND, CC BY-NC-SA and Government of Canada terms never have to be reconciled with the repository's own licences.
* Share-alike, non-commercial and no-derivatives conditions apply to the copies you download. Check `redistribution_conditions` before you redistribute them.

| Licence in the demo set | Documents | Handling |
|---|---|---|
| CC BY 4.0 | 11 | fetched automatically |
| CC BY-NC-SA 3.0 IGO (WHO) | 2 | fetched automatically; non-commercial and share-alike apply to your copy |
| US Government public domain (FDA) | 1 | fetched automatically; per FDA website policy unless a document says otherwise |
| CC BY-ND 4.0 (EFSA) | 2 | official link only: the publisher presents a bot challenge, and a no-derivatives licence restricts adaptation |
| Government of Canada terms (CFIA) | 1 | official link only; non-commercial reproduction with conditions |

No Health Canada document with a verifiable open licence and a stable PDF was found, so none is included.
