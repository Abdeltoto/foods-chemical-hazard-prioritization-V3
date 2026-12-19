# AI-assisted food chemical hazard prioritization: code, prompts and validation templates

Companion repository for the manuscript *An AI-Assisted Framework for Food Chemical Hazard Prioritization: Development and Proof-of-Concept Application to a Traceable Evidence Corpus* (Rabhi, Atia, Beaudry, Quessy), submitted to *Foods* (MDPI), manuscript foods-4763513.

It contains:

- the analysis pipeline (PDF pre-processing, substance dictionary, table and LLM extraction, validation, hazard identification, severity, exposure, confidence and priority scoring);
- the LLM extraction prompt (`output/v2/code/t4_llm_extract.py`, prompt version `t4-llm-prompt-1.0`);
- the **blank** human validation workbooks used to estimate extraction precision, recall and inter-rater agreement.

It does **not** contain the source PDFs (copyright), the extracted evidence records, or the reviewers' completed workbooks. The supplementary tables published with the article hold the results.

## Validation templates (`validation_templates/`)

The workbooks are given as the assessors received them, with every answer column empty (`human_check`, `champ_errone`, `decision`, `n_elements_total`, `validated_by`, `validated_at`, `commentaire`). Each workbook opens on a `Lisez-moi` sheet with the instructions (in French). Answers are restricted by drop-down lists (`VRAI` / `FAUX`, erroneous field, schema variable).

| Workbook | Purpose | Units |
|---|---|---|
| `Validation_aveugle_LLM_50.xlsx` | Blinded precision of LLM text extraction; filled independently by two assessors for Cohen's kappa | 50 records |
| `Validation_T4_tableaux_v1.1_2026-10-09.xlsx` | Blinded precision of table extraction (rules v1.1): random sample and targeted MRL / food check | 50 + 20 records |
| `Validation_aveugle_tableaux_v1.1_complement_regions.xlsx` | Complement of caption-anchored table records (≥ 30 per extraction mode) | 16 records |
| `Validation_rappel_recall.xlsx` | Recall: the assessor lists every eligible evidence item in 30 tables and 30 text passages without seeing the pipeline output | 60 units |
| `Validation_correspondances_a_confirmer_27.xlsx` | Expert decision on Canadian analyte to dictionary substance correspondences | 27 rows |
| `Verification_portes_LLM.xlsx` | Targeted, non-blinded check of LLM records that alone open an identification gate | 10 records |

Records were sampled with seed `20261211`. The workbooks quote short passages of the source articles, with document name and page, so that each record can be checked against the PDF.

`Article1/revision/build_blind_workbooks.py` and `build_pending_mappings_workbook.py` generate the workbooks; `score_blind_workbooks.py` computes precision, recall and kappa from the completed copies; `export_blank_validation_templates.py` produced the blank copies published here.

## Code

| Folder | Content |
|---|---|
| `output/v2/schema/` | Evidence record schema (JSON Schema), controlled vocabularies and data dictionary |
| `output/v2/code/` | Pipeline steps `t1_` to `t10_`, schema and validator (`schema_def.py`, `validate_records.py`), units, substance matcher, rule files (`*.yaml`), supplementary table builders (`build_table_s*.py`), tests (`test_*.py`) |
| `Article1/revision/` | Analyses added during peer review: blinded workbooks and their scoring, sensitivity analyses, ranking without nutrients, supplementary figures |

The folder layout of the original project is kept so that relative paths resolve: scripts expect the PDF corpus in `revue de litirature 2 classés/` at the repository root and write intermediate files to `output/v2/data/`, `output/v2/cache/` and `output/v2/reports/`.

### Setup

Python 3.12.

```bash
pip install -r requirements.txt
```

LLM extraction reads its provider and key from the environment:

```bash
export T4_LLM_PROVIDER=openai        # openai | anthropic | mock
export T4_LLM_MODEL=gpt-4o-mini-2024-07-18
export OPENAI_API_KEY=...
python output/v2/code/t4_llm_extract.py --estimate --docs 50   # cost estimate, no API call
```

`T4_LLM_PROVIDER=mock` runs the pipeline end to end without an API key; its records are tagged `mock` and are not evidence.

Tests: `pytest output/v2/code`. They need the validator fixtures and the extracted records, which are not distributed, so they only run once the pipeline has been executed on a corpus. The supplementary table builders (`build_table_s*.py`) also read the completed expert workbooks and the Canadian exposure master file, which are not distributed either.

## Licence

Code: [MIT](LICENSE). Validation templates and documentation: [CC BY 4.0](LICENSE-CC-BY-4.0.md).

## Citation

See [`CITATION.cff`](CITATION.cff). Please cite the article once published.
