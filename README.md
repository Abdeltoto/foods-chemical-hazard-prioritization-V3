# AI-assisted food chemical hazard prioritization

Code, LLM prompt, corpus manifests and blank validation templates accompanying the manuscript
*An AI-Assisted Framework for Food Chemical Hazard Prioritization: Development and Proof-of-Concept Application to a
Traceable Evidence Corpus* (Rabhi, Atia, Beaudry, Quessy), *Foods* (MDPI), manuscript foods-4763513.

> **Read this first.** The scientific methodology of the manuscript is unchanged in this repository. The extraction
> rules, the LLM prompt (`t4-llm-prompt-1.0`), the thresholds and the prioritization grids are the ones of the original
> release; `scripts/compare_with_baseline.py` checks this automatically (see [Reproducibility](#reproducibility-and-its-limits)).
> The PDF corpus of the study is **not** distributed (copyright). A small open-access **demonstration corpus** lets you
> run the pipeline end to end; its results illustrate the workflow and are **not** the results of the study.

## Objectives

1. Make every extracted evidence record traceable to a document, a page and a verbatim passage.
2. Keep the pipeline auditable: deterministic rules first, an LLM only for running text, every LLM output checked
   against the source text, every judgement of severity and confidence validated by a human.
3. Let a newcomer install the code, assemble a legal corpus, run the pipeline and inspect the records without any
   proprietary data or API key, and tell exactly which part of the study can and cannot be reproduced from public material.

## Workflow

```mermaid
flowchart TD
    subgraph IN[Inputs]
        PDF[PDF corpus<br/>research: private, demo: open access]
        MAN[Corpus manifest<br/>licence, SHA-256, provenance]
    end
    ING[ingest.py<br/>integrity, duplicates, stable ids] --> PDF
    MAN --> ING
    PDF --> T1[T1 / T1b<br/>PDF parsing: blocks, pages, tables]
    DICT[T3 substance dictionary<br/>seed list + Chemi + PubChem] --> T3[T3 substance tagging]
    T1 --> T3
    T1 --> T4A[T4 tables<br/>deterministic rules]
    T3 --> T4B[T4 text<br/>LLM, prompt t4-llm-prompt-1.0]
    T4A --> VAL[validate_records<br/>schema, verbatim passage, page, units]
    T4B --> VAL
    VAL --> MERGE[t4_merge<br/>mock records excluded]
    MERGE --> T5[T5 hazard identification<br/>3 gates]
    T5 --> T6[T6 severity A-G<br/>ANSES rules]
    T6 --> H1{{Human validation<br/>severity, confidence}}
    EXT[External exposure data<br/>FDA TDS, NHANES, Canadian master file] --> T7[T7 exposure A'-G']
    H1 --> T8[T8 priority 7x7 + confidence]
    T7 --> T8
    T8 --> OUT[Priority classes, supplementary tables, figures]
    VAL -. samples .-> H2{{Human precision / recall<br/>validation_templates/}}
```

Stages T1–T4 and the validation/merge steps run on any corpus. T5–T8 need data that cannot be redistributed or
decisions that only experts can take; `run_pipeline.py` reports them as *skipped* with the reason instead of producing
a result.

## Repository structure

| Path | Content |
|---|---|
| `run_pipeline.py` | Unified entry point (`--mode demo \| research`, `--provider mock \| openai \| anthropic`) |
| `ingest.py`, `ingestion/` | Corpus ingestion: local folder, manifest, DOI, URL, checksum inventory of a private corpus |
| `data/` | `demo_manifest.csv` (17 documents, filled), `research_corpus_manifest.csv` (schema; to be completed by the authors), `README.md` |
| `output/v2/code/` | The original pipeline, steps `t1_` to `t10_`, schema, validator, units, matcher. Rule files `*.yaml` |
| `output/v2/schema/` | Evidence record JSON Schema, vocabularies, data dictionary |
| `prompts/` | The exact LLM system prompt, `t4-llm-prompt-1.0.txt`, with a test that it equals the one used by the code |
| `demo/` | Seed-only substance dictionary for the demonstration run and the script that builds it |
| `pipeline_runner/` | Thin wrappers used by `run_pipeline.py` (no scientific logic) |
| `validation_templates/` | Blank human validation workbooks (French originals); English instructions in `docs/VALIDATION_INSTRUCTIONS_EN.md` |
| `tests/` | Test suite on synthetic fixtures (no copyrighted PDF, no API key, no private data) |
| `scripts/` | `build_demo_manifest.py`, `compare_with_baseline.py` |
| `Article1/revision/` | Analyses added during peer review (blinded workbooks, sensitivity analyses) |
| `docs/` | Reproduction guide, ingestion guide, data availability, changelog, improvement plan |

Statistical analyses and figure generation stay where the original project put them (`t8_sensitivity.py`,
`make_figures_v2.py`, `build_table_s*.py`, `Article1/revision/`); they were not moved, to avoid any risk to the workflow.

## Installation

```bash
git clone https://github.com/Abdeltoto/foods-chemical-hazard-prioritization.git
cd foods-chemical-hazard-prioritization
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest tests                                # runs without data, network or API key
```

Python 3.11 to 3.13 (the continuous-integration matrix covers 3.11 and 3.13).

## Quick start: demonstration run

```bash
python run_pipeline.py --mode demo --provider mock
```

This (1) downloads the demonstration documents whose licence allows automatic retrieval into `workspace/demo/corpus/`
(git-ignored), (2) parses them, (3) tags substances with a seed-only dictionary, (4) extracts table records with the
deterministic rules, (5) runs the LLM stage with the **mock** provider, (6) validates and merges. Outputs go to
`workspace/demo/`, with `RUN_PROVENANCE.json` and `RUN_BANNER.txt` stating the evidence class of the run.

* `--provider mock` needs no key. Mock records are synthetic **and are never scientific evidence**; the merge step excludes them.
* `--provider openai` or `anthropic` calls a real model on the demo corpus (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`,
  optional `--model`). The results then describe the demo corpus, not the study.
* Three of the 17 demo documents are listed as official links only (their licence does not allow automatic
  redistribution or the publisher blocks scripted downloads); download them manually if you want them.

Inspect the results: `workspace/demo/data/t4_table_records_validated.csv` (one row per evidence record, with document,
page, source passage and the check that accepted it) and `workspace/demo/data/documents.csv`.

## Evidence classes

| Class | Produced by | How to read it |
|---|---|---|
| `synthetic_mock` | any run with `--provider mock` | A plumbing test. Never evidence. |
| `demonstration_corpus` | `--mode demo` with a real provider; table records of any demo run | Shows the workflow on open-access documents. Not the study results. |
| `research` | `--mode research` on a corpus you supply | Results depend on your corpus and on the human validation steps below. |

## Using your own documents

```bash
python ingest.py --source ./my_documents                 # local PDFs, with SHA-256, integrity check and duplicate detection
python ingest.py --manifest data/demo_manifest.csv       # any manifest with the columns of data/README.md
python ingest.py --doi 10.3390/foods12010001             # metadata from Crossref; the PDF is fetched only if Crossref declares an open licence and a PDF link
python run_pipeline.py --mode research --corpus workspace/custom/corpus --provider mock
```

Details, licence handling and the manifest format: [`docs/INGESTION.md`](docs/INGESTION.md) and [`data/README.md`](data/README.md).

## Reproducing the study

[`docs/REPRODUCING_THE_STUDY.md`](docs/REPRODUCING_THE_STUDY.md) lists, stage by stage, the inputs that are required, who
holds them, and what cannot be reproduced from this repository alone (the private PDF corpus, the Chemi export, the FDA TDS
and NHANES files, the Canadian exposure master file, the experts' decisions).

## Data availability and copyright

* No third-party PDF is committed, whatever its licence. `ingest.py` fetches documents from their publisher at run time.
* Each demo document carries its own verified licence and redistribution permission in `data/demo_manifest.csv`.
  Free access is not treated as permission to redistribute: a document is fetched automatically only when a Creative
  Commons or public-domain licence is documented for it.
* The original research corpus is described only by a checksum inventory (`python ingest.py --inventory DIR`), never
  copied. [`docs/DATA_AVAILABILITY.md`](docs/DATA_AVAILABILITY.md) gives the full statement.

## Human validation

The blank workbooks in `validation_templates/` are those given to the assessors. Instructions are in French inside each
workbook (unchanged) and in English in [`docs/VALIDATION_INSTRUCTIONS_EN.md`](docs/VALIDATION_INSTRUCTIONS_EN.md).
Severity categories (T6) and confidence (T8) become final **only** after a human decision; without it a substance is
reported as non-prioritisable rather than given a default class.

## LLM models and prompt versioning

* Prompt: `prompts/t4-llm-prompt-1.0.txt`, version string `t4-llm-prompt-1.0`, SHA-256
  `fbc721d0e1081c70ac8f50339bb47d0658086f7c690d84a195ca3d658eecc21b`. Changing the prompt requires a new version string
  (the response cache is keyed on it), and the test `tests/test_llm_hallucination_guards.py` fails if the file and the code diverge.
* Model of the study: `gpt-4o-mini-2024-07-18` at temperature 0 (`T4_LLM_MODEL`). Provider and returned model version are written to
  `reports/t4_llm_runs.jsonl` for every run.
* LLM output is never trusted: a record is kept only if its passage is verbatim in the cited block, the chemical appears in the
  passage, the value is present, regulatory-limit wording is not read as an occurrence, and the substance resolves in the dictionary.
  These guards are unit-tested with positive and negative cases.

## Reproducibility and its limits

* **Unchanged science.** `scripts/compare_with_baseline.py` (also run by the test suite) diffs `output/v2/code` against the original
  commit `71e6f1f` — only `paths_v2.py` differs, to allow output redirection with unchanged defaults — and compares T1, T1b, T3 and T4
  outputs of a synthetic document produced by the original and the revised code: identical.
* **LLM non-determinism.** Hosted models are updated and temperature 0 does not guarantee identical answers. The cache records
  provider, model and returned model version; results obtained with another model version may differ.
* **Publisher re-issues.** The same article may be re-rendered by its publisher; a changed checksum is reported as a warning, not an error.
* **External data.** T5–T8 cannot be rerun from this repository: see the reproduction guide.
* **Known limits of the original code** that were left untouched on purpose are listed in `docs/CHANGELOG.md`.

## Licence

Code: [MIT](LICENSE). Validation templates and documentation: [CC BY 4.0](LICENSE-CC-BY-4.0.md). Third-party documents
referenced by the manifests keep their own licences, recorded per document; they are not part of this repository.

## Citation

See [`CITATION.cff`](CITATION.cff). Please cite the article once published. No DOI is assigned yet; it will be minted by Zenodo
when the authors publish the release.
