# Reproducing the study

This page says, stage by stage, what the study needed, what this repository provides and what only the authors
(or a third party) can supply. Nothing here is a claim that the published numbers can be regenerated from the
repository alone: they cannot, and the reasons are listed.

## Summary

| Stage | Script(s) | Needs | In the repository? | Reproducible by a third party? |
|---|---|---|---|---|
| Corpus | — | The 2,458-document PDF corpus | **No** (copyright). Checksums of every file: `data/research_corpus_checksums.csv` | Only with the authors' corpus, or with an equivalent one assembled from the literature search described in the manuscript |
| T1, T1b | `t1_preprocess.py`, `t1b_caption_tables.py` | PDFs | Code yes | Yes, on any PDFs |
| T3 dictionary | `t3_build_dictionary.py` | Chemi export `trie/data/chemi_effects_24aug.csv`, PubChem summary `trie/data/pubchem_toxicity_summary.csv` | Seed list in code; exports **no** | Partly: the seed-only dictionary (`demo/dictionary/`) is shipped for demonstration |
| T3 tagging | `t3_tag_corpus.py` | T1 outputs + dictionary | Code yes | Yes. Its optional "v1 vs v2" comparison needs `output/data/chemical_mentions.csv` of an earlier study version; `pipeline_runner/shims/t3_tag_corpus_no_v1.py` skips only that report |
| T4 tables | `t4_tables.py` | T1/T1b outputs | Code yes | Yes |
| T4 text (LLM) | `t4_llm_extract.py` | An API key; a model | Code and prompt yes | Yes, with model-version caveats (below) |
| Validation, merge | `validate_records.py`, `t4_merge.py` | Records | Code yes | Yes |
| T5 hazard identification, T6 severity | `t5_hazard_identification.py`, `t6_severity.py`, `anses_rules.yaml` | Merged records + Chemi export | Code and rules yes; Chemi **no** | Needs the Chemi export |
| T6 human validation | `build_validation_workbook.py`, `read_validation_workbook.py` | Experts | Blank templates yes | Needs experts. Without a human-validated category a substance is **not prioritised** (rule D3) |
| T7 exposure (US) | `tds_cache.py`, `t7_exposure.py` | FDA Total Diet Study 2018–2022 exports, NHANES/WWEIA 2021–2023 (`DR1IFF_L.xpt`, `BMX_L.xpt`), WWEIA→TDS crosswalk v01 under `trie/Analysis_Code/US DATA/` | **No** (public sources, not redistributed here) | Yes, from FDA and CDC, with the crosswalk |
| T7 exposure (Canada) | `t7_master_canada.py` | Master exposure workbook `output/v2/validation/retours/Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx` | **No** | Only with the authors' workbook |
| T8 priority and confidence | `t8_priority.py`, `t8_confidence.py` | T6 validated, T7, experts' confidence | Code yes | Needs the above |
| Precision, recall, agreement | `score_*.py`, `Article1/revision/` | Completed workbooks | Blank templates only | Needs reviewers |
| Tables S2–S7, figures | `build_table_s*.py`, `make_figures_v2.py` | All of the above | Code yes | Needs all of the above |

## What you can run today

```bash
python run_pipeline.py --mode demo --provider mock     # T1–T4, validation, merge on the demo corpus
python -m pytest tests                                 # unit and end-to-end tests on synthetic fixtures
python scripts/compare_with_baseline.py                # original vs revised outputs, same synthetic input
```

## Running the pipeline on the research corpus (authors)

1. Put the PDFs in `<project root>/revue de litirature 2 classés/` and the other inputs where the table above says.
   Document identifiers are `"D" + sha1(path relative to the project root)[:10]`; keep the same relative paths to keep the identifiers.
2. `python ingest.py --inventory "<project root>/revue de litirature 2 classés" --root <project root>` writes
   `data/research_corpus_manifest.csv` (checksums and identifiers, no PDF copied). File names are recorded unless `--no-filenames` is given.
3. `export OPENAI_API_KEY=...` and run
   `python run_pipeline.py --mode research --corpus "<project root>/revue de litirature 2 classés" --root <project root> --provider openai --model gpt-4o-mini-2024-07-18`.
   Stages whose inputs are absent are reported as skipped, with the reason.
4. Human steps (T6 severity, T8 confidence, precision and recall samples) are done in the workbooks and read back with
   `output/v2/code/read_validation_workbook.py`.

`--mode research` writes to `workspace/research/` by default, never into `output/v2/data`, so that a new run cannot overwrite
the outputs of a previous one. To write the original locations, set `--workdir` to `output/v2` (the scripts' own defaults).

## Known sources of divergence from the published numbers

* **LLM versions.** A hosted model snapshot can be retired and temperature 0 is not bit-for-bit deterministic. Provider,
  requested model, returned model version, prompt version and prompt SHA-256 are logged for every run; compare these first.
* **Publisher re-issues.** PDFs of the same article can differ between downloads (new rendering, page headers). The ingestion
  module warns when a checksum differs from the manifest.
* **Dictionary sources.** The Chemi export and PubChem responses evolve; the seed-only demo dictionary is smaller than the one of the study.
* **Python and library versions.** `requirements.txt` pins the versions used; PyMuPDF changes can alter block and table detection.
* **Human decisions.** Severity categories and confidence levels depend on expert judgement and are not reproducible by code.
