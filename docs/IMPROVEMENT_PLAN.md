# Implementation plan — reproducibility and FAIR improvements

Branch: `improve/reproducibility-fair`. Baseline commit: `71e6f1f` (main).
Scope: packaging, ingestion, demonstration corpus, tests, documentation and release metadata.
Out of scope: the scientific methodology. No extraction rule, prompt, threshold, grid or scoring
function is modified. Every change below is additive or a strictly behaviour-preserving refactor,
and each one is listed in `docs/CHANGELOG.md` with its justification.

## 1. Audit findings (baseline)

| # | Finding | Evidence | Severity |
|---|---|---|---|
| A1 | Scripts only run with the working directory set to `output/v2/code`: modules import each other by bare name (`from paths_v2 import DATA`) and there is no package or installable entry point. | `output/v2/code/*.py`, `Article1/revision/*.py` insert `output/v2/code` into `sys.path` manually | high |
| A2 | Required inputs live outside the repository and are undocumented as a set: the PDF corpus `revue de litirature 2 classés/`, `trie/data/chemi_effects_24aug.csv`, `trie/data/pubchem_toxicity_summary.csv`, `trie/Analysis_Code/US DATA/` (FDA TDS exports, NHANES 2021–2023 XPT, WWEIA↔TDS crosswalk) and `output/v2/validation/retours/Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx`. | `paths_v2.py`, `evidence_sources.py`, `t3_build_dictionary.py`, `t7_exposure.py`, `t7_master_canada.py`, `tds_cache.py` | high |
| A3 | Both test modules read real pipeline outputs (`table_regions.parquet`, `documents.csv`, `evidence_records.parquet`), so `pytest` fails on a clean clone and cannot run in CI. | `test_t2_validator.py:_region_line`, `test_score_extraction.py:ai` | high |
| A4 | No continuous integration, no lockfile beyond `requirements.txt`, no declared Python version check. | repository root | medium |
| A5 | No document ingestion: there is no supported way to assemble a corpus, record its provenance, detect duplicates before T1, or verify PDF integrity. T1 discovers PDFs by globbing one hard-coded folder. | `t1_preprocess.py:main` | high |
| A6 | No corpus manifest. The 2,458-document research corpus is described only in the manuscript; the repository carries no machine-readable record of which documents were used. | — | high |
| A7 | No demonstration data of any kind, so none of the acceptance criteria below can be met by a new reader. | — | high |
| A8 | Mock and real outputs are only distinguished by a filename suffix and an `extractor` string; nothing in the repository prevents a mock run from being read as evidence by a later step, other than `t4_merge.py`'s filter. | `t4_llm_extract.py`, `t4_merge.py` | medium |
| A9 | Documentation gaps: no workflow diagram, no repository map beyond a three-row table, no statement of reproducibility limits, validation instructions only in French (inside the workbooks), no versioned record of prompt/model identity outside the code. | `README.md`, `validation_templates/*.xlsx` | medium |
| A10 | Release metadata is incomplete: no ORCIDs, no `related_identifiers`, licence boundaries for third-party material stated only in prose, no changelog, `.zenodo.json` declares a single licence while the repository ships two. | `.zenodo.json`, `CITATION.cff` | medium |
| A11 | Scientific-integrity risks worth guarding: `t6_severity.py` evaluates rule conditions with `eval` on strings from `anses_rules.yaml`; `paths_v2.py` creates directories as an import side effect. | `t6_severity.py:apply_tree`, `paths_v2.py:11` | low |

Not a finding: no secrets, keys or private data are committed; `.gitignore` already excludes the
corpus, `*.pdf`, intermediate data and `.env`.

## 2. Work packages

**WP1 — Configurable paths (behaviour-preserving).** `paths_v2.py` reads optional environment
variables (`FCHP_ROOT`, `FCHP_CORPUS`, `FCHP_DATA`, `FCHP_CACHE`, `FCHP_REPORTS`) and falls back to
exactly the current values when they are unset, so an existing checkout behaves identically. This is
the one change inside `output/v2/code/`; it is what allows a demonstration run to write to a separate
directory instead of overwriting research outputs. Directory creation at import was **kept** (decision taken during
implementation): moving it would alter the behaviour of every script that imports `paths_v2`, which the plan forbids.

**WP2 — Ingestion (`ingest.py`).** New, no existing file touched. Imports local PDFs, downloads from
authorised URLs, resolves DOIs through the public Crossref API, computes SHA-256, rejects corrupt
PDFs, assigns stable document ids using T1's existing `doc_id_for` rule, records provenance and
licence, and skips documents already present. Writes a manifest and a corpus folder; never writes
into the repository's tracked tree.

**WP3 — Corpus manifests (`data/`).** Two separate manifests with identical columns:
`research_corpus_manifest.csv` (schema plus the inventory the authors can complete; no fabricated
rows) and `demo_manifest.csv` (the demonstration corpus, filled). Checksums are written by
`ingest.py` at download time, not by hand.

**WP4 — Demonstration corpus.** 10–20 publications and regulatory reports across mycotoxins, heavy
metals, pesticide residues, process contaminants, PFAS, additives and dietary exposure/TRVs, each
licence verified individually from the publisher's own licence statement. Redistribution is
recorded per document; no PDF is committed whatever its licence, so that the repository stays free
of third-party content and the distinction stays visible in the manifest.

**WP5 — Unified entry point (`run_pipeline.py`).** Three modes (`demo`, `research`) × providers
(`mock`, `openai`, `anthropic`), each stage run in order with the correct environment, and an
explicit provenance stamp written next to the outputs. Stages needing external datasets or human
validation are reported as skipped with the reason, rather than silently omitted.

**WP6 — Tests and CI.** Synthetic fixtures (a generated PDF and a small parquet corpus) replacing
the dependency on copyrighted documents; tests for unit parsing and harmonisation, schema
validation, the hallucination guards, the ordinal grids and the ingestion module; positive and
negative cases; GitHub Actions running the suite and a mock demo run without any API key; a
regression test comparing the grid/unit/validator outputs of this branch against values captured
from the baseline commit.

**WP7 — Documentation and release.** Rewritten `README.md` with a Mermaid workflow diagram,
repository map, installation, quick start, full execution, data availability and copyright,
validation protocol, model and prompt versioning, limitations and citation; English translations of
the validation instructions alongside the French originals; `CITATION.cff`/`.zenodo.json` corrected
for multiple licences and prepared for author review; `docs/CHANGELOG.md`; no DOI invented and no
release published.

## 3. Acceptance criteria and how each is checked

1. Clone → `git clone`, no submodules, no LFS.
2. Install → `pip install -r requirements.txt`, Python version asserted by `run_pipeline.py`.
3. Legally reusable corpus → `python ingest.py --demo` downloads only documents whose manifest row
   permits it and prints the official URL for the rest.
4. Demonstration pipeline → `python run_pipeline.py --mode demo --provider mock`.
5. Traceable extraction results → every demo record carries doc id, page, verbatim passage and
   validation status; the run writes a provenance stamp.
6. Tests without proprietary data → `pytest` on a clean clone, enforced by CI.
7. Reproducing the original study → `docs/REPRODUCING_THE_STUDY.md` lists every external input, who
   holds it, and which stages need human validation.
