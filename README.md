<p align="center">
  <img src="assets/banner.png" alt="Food Chemical Hazard Prioritization — an AI-assisted research framework. Nassima Rabhi, Abdelbasset Atia, Francis Beaudry and Sylvain Quessy." width="100%">
</p>

# AI-assisted food chemical hazard prioritization

<p align="center">
  <a href="https://www.python.org/downloads/"><img alt="Python 3.12 to 3.13" src="https://img.shields.io/badge/Python-3.12%E2%80%933.13-526875?style=flat-square"></a>
  <a href="LICENSE"><img alt="Code license: Apache 2.0" src="https://img.shields.io/badge/Code-Apache%202.0-788a70?style=flat-square"></a>
  <a href="LICENSE-CC-BY-4.0.md"><img alt="Documentation: CC BY 4.0" src="https://img.shields.io/badge/Documentation-CC%20BY%204.0-788a70?style=flat-square"></a>
  <a href="https://doi.org/10.5281/zenodo.25464349"><img alt="DOI 10.5281/zenodo.25464349" src="https://zenodo.org/badge/DOI/10.5281/zenodo.25464349.svg"></a>
  <a href="CITATION.cff"><img alt="Citation information" src="https://img.shields.io/badge/Citation-CFF-697780?style=flat-square"></a>
</p>

**A traceable, AI-assisted framework for extracting and validating chemical food-safety evidence and supporting hazard prioritization.**

This repository accompanies the manuscript *An AI-Assisted Framework for Food Chemical Hazard Prioritization: Development and Proof-of-Concept Application to a Traceable Evidence Corpus*, submitted to *Foods* (MDPI; manuscript foods-4763513). The software is archived on Zenodo: [doi:10.5281/zenodo.25464349](https://doi.org/10.5281/zenodo.25464349) (all versions; the link resolves to the latest release).

The framework combines large language models (LLMs), deterministic extraction, structured evidence validation and expert supervision. Its purpose is to support transparent and reproducible prioritization of chemical hazards, not to replace expert toxicological judgment or formal risk assessment.

[Overview](#overview) · [Methodology](#methodology) · [Quick start](#quick-start-demonstration-run) · [Getting started](#getting-started) · [Validation](#human-validation) · [Data availability](#data-availability-and-reproducibility) · [Citation](#citation)

## Overview

The research framework addresses three challenges in food chemical hazard assessment:

- **Evidence extraction:** identify relevant information across scientific and regulatory literature, including numerical values, units, food matrices and toxicological endpoints.
- **Traceability and verification:** preserve links to original documents and page-level source passages, while distinguishing extracted information from harmonized data.
- **Prioritization:** integrate hazard identification, severity, dietary exposure and evidence confidence using explicit, inspectable rules.

The public repository provides the analytical code, the versioned extraction prompt, evidence schemas, controlled vocabularies, scoring scripts, blank human-validation workbooks, a corpus-ingestion module, an open-access demonstration manifest and a test suite that runs without proprietary data.

## Methodology

![Conceptual workflow from scientific literature through parallel LLM text and deterministic table extraction, validation and hazard prioritization.](assets/workflow.png)

*Conceptual overview; the complete methodology includes preprocessing, substance normalization, exposure estimation, expert decisions and sensitivity analyses. The matrix icon is illustrative.*

![Animated schematic of the framework: documents are parsed, read in parallel by an LLM (text) and deterministic rules (tables), validated, combined in a 7 by 7 ordinal matrix and supervised by experts.](assets/framework-overview.gif)

*Animated overview of the same workflow. Schematic only: it depicts no data, no measured performance and no study results.*

<details>
<summary>Detailed executable workflow (what <code>run_pipeline.py</code> runs, and what it skips)</summary>

```mermaid
flowchart TD
    PDF[PDF corpus<br/>research: private / demo: open access] --> ING[ingest.py<br/>integrity, duplicates, stable ids]
    MAN[Corpus manifest<br/>licence, SHA-256, provenance] --> ING
    ING --> T1[T1 / T1b PDF parsing]
    T1 --> T3[T3 substance tagging]
    T1 --> T4A[T4 tables, deterministic rules]
    T3 --> T4B[T4 text, LLM prompt t4-llm-prompt-1.0]
    T4A --> VAL[validate_records]
    T4B --> VAL
    VAL --> MERGE[t4_merge, mock records excluded]
    MERGE --> T5[T5 to T8<br/>need external data and expert decisions<br/>reported as skipped when absent]
```

</details>

| Stage | Function |
| --- | --- |
| T1 | PDF preprocessing: document identification, text blocks, tables and page-level provenance |
| T2 | Structured evidence schema, controlled vocabularies and validation rules |
| T3 | Substance dictionary construction, matching and corpus annotation |
| T4 | Parallel LLM text extraction and deterministic table extraction; evidence merging |
| T5 | Hazard identification using defined evidence gates |
| T6 | Severity assessment using explicit rules and human-validated categories |
| T7 | Dietary exposure assessment and ordinal exposure classification |
| T8 | Prioritization using the severity × exposure matrix, confidence assessment and sensitivity analyses |
| T9 | Extraction validation and sampling |
| T10 | Human supervision |

The prioritization matrix is ordinal (7 × 7). A substance is not automatically assigned low priority when required evidence is missing. Evidence confidence qualifies the priority classification and is not a substitute for the classification itself.

## Evidence traceability

![A highlighted passage from a scholarly article linked to a structured evidence record with substance, food matrix, value, unit and source page.](assets/evidence-traceability.png)

Each evidence record is designed to retain its document identifier, page and source passage. Original expressions and units are stored separately from canonical or harmonized representations. Missing information is explicitly represented as `NR` under the evidence schema.

LLM extraction returns raw fields and controlled vocabulary choices; deterministic code and validation rules handle derived representations and record checks. The prompt instructs models to avoid inference and unsupported completion of values.

| Resource | Description |
| --- | --- |
| [Evidence schema](output/v2/schema/evidence_record.schema.json) | Machine-readable record specification |
| [Data dictionary](output/v2/schema/DATA_DICTIONARY.md) | Field definitions and interpretation |
| [Controlled vocabularies](output/v2/schema/vocabularies.json) | Consistent categorical values |
| [Extraction prompt](output/v2/code/t4_llm_extract.py) | System prompt, provider interfaces and extraction logic |
| [Record validator](output/v2/code/validate_records.py) | Deterministic record checks |

The extraction prompt is versioned as `t4-llm-prompt-1.0`; its exact text is in [prompts/t4-llm-prompt-1.0.txt](prompts/t4-llm-prompt-1.0.txt) (SHA-256 `fbc721d0e1081c70ac8f50339bb47d0658086f7c690d84a195ca3d658eecc21b`) and a test fails if it diverges from the code. The code records prompt and model information and caches responses to support auditability. Live LLM calls are not guaranteed to be bit-for-bit reproducible.

## Getting started

**Requirements:** Python 3.12 or 3.13 and the dependencies listed in [requirements.txt](requirements.txt).

```bash
git clone https://github.com/Abdeltoto/foods-chemical-hazard-prioritization-V3.git
cd foods-chemical-hazard-prioritization-V3
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests          # no data, network or API key needed
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

### Quick start: demonstration run

```bash
python run_pipeline.py --mode demo --provider mock
```

This fetches the demonstration documents whose licence allows automatic retrieval into `workspace/demo/corpus/` (git-ignored), then runs preprocessing, substance tagging, deterministic table extraction, the LLM stage with the **mock** provider, validation and merging. Outputs are written to `workspace/demo/` with `RUN_PROVENANCE.json` and `RUN_BANNER.txt` stating the evidence class of the run.

| Evidence class | Produced by | How to read it |
| --- | --- | --- |
| `synthetic_mock` | any run with `--provider mock` | Plumbing test. Never scientific evidence. |
| `demonstration_corpus` | demo mode with a real provider; table records of any demo run | Illustrates the workflow on open-access documents. Not the study results. |
| `research` | `--mode research` on a corpus you supply | Depends on your corpus and on the human validation steps. |

Stages that need data this repository does not distribute (FDA TDS, NHANES, Chemi export, Canadian master file) or expert decisions are reported as **skipped** with the reason; they are never faked.

### Using your own documents

```bash
python ingest.py --source ./my_documents                 # local PDFs: SHA-256, integrity check, duplicate detection
python ingest.py --manifest data/demo_manifest.csv       # documents listed in a manifest
python ingest.py --doi 10.3390/foods12010001             # metadata and licence from Crossref
python run_pipeline.py --mode research --corpus workspace/custom/corpus --provider mock
```

See [docs/INGESTION.md](docs/INGESTION.md) and [data/README.md](data/README.md).

### Configure LLM extraction

The extraction module supports OpenAI, Anthropic, any OpenAI-compatible endpoint and a deterministic mock provider:

```bash
export OPENAI_API_KEY="your-api-key"
python run_pipeline.py --mode demo --provider openai --model gpt-4o-mini-2024-07-18
```

The `compatible` provider sends the same prompt, in JSON mode and at temperature 0, to any OpenAI-compatible endpoint (Gemini, Mistral, DeepSeek, Groq, OpenRouter) or to a self-hosted server such as vLLM or Ollama, which keeps the corpus on your own machine:

```bash
export T4_LLM_BASE_URL="http://localhost:11434/v1" T4_LLM_API_KEY="none"
python run_pipeline.py --mode demo --provider compatible --model qwen3:8b
```

Mock outputs are tagged and excluded from real evidence merging. They must not be interpreted as scientific evidence. The individual scripts remain usable directly, for example `python output/v2/code/t4_llm_extract.py --estimate --docs 50`.

### Comparing several models

`scripts/benchmark_models.py` runs the T4 text extraction once per model on the same passages, with the same prompt and the same guards, then compares yield, rejected records, pairwise agreement, cost and — when a validated reference set is supplied — precision and recall. Start with `--estimate`, which costs nothing:

```bash
python scripts/benchmark_models.py --estimate --docs 20 \
  --models openai:gpt-4o-mini,anthropic:claude-sonnet-4-0,compatible:gemini-2.5-flash
```

Agreement between models is not accuracy: the benchmark shows where human verification is worth most, it does not replace it. See [docs/BENCHMARK.md](docs/BENCHMARK.md).

Do not commit API keys, copyrighted PDFs, private reviewer workbooks or restricted research data.

### Reproducing the original study

The study corpus and several external inputs are not distributed. [docs/REPRODUCING_THE_STUDY.md](docs/REPRODUCING_THE_STUDY.md) lists, stage by stage, what is required, who holds it and what depends on expert judgement.

### Tests

```bash
python -m pytest tests
```

The suite uses generated fixtures only: unit conversion, ordinal grids, LLM hallucination guards (positive and negative cases), ingestion, an end-to-end run on a generated PDF, and an equivalence check between the original release (`7a05b90`) and this revision. The legacy tests in `output/v2/code/` still need corpus-derived data that is not distributed and are not part of this suite.

## Human validation

![Two reviewers independently assess the same evidence and their judgments are compared using the kappa coefficient.](assets/human-validation.png)

*Illustration of the blinded LLM extraction agreement protocol. No measured agreement value is depicted.*

Human validation is integral to the research design. The repository provides blank assessment workbooks to make the validation criteria and experimental design inspectable. The published copies are templates: they contain the instructions (sheet `Lisez-moi`), the column headers and the drop-down lists only. The sampled records are not distributed, because they are extracted study records and quote passages of copyrighted source documents; completed judgments and reviewer information are not distributed either.

| Protocol | Sample size (design) | Purpose |
| --- | ---: | --- |
| [Blinded LLM precision](validation_templates/Validation_aveugle_LLM_50.xlsx) | 50 records | Independent judgments by two assessors; precision and Cohen's κ |
| [Table precision, rules v1.1](validation_templates/Validation_T4_tableaux_v1.1_2026-10-09.xlsx) | 50 + 20 records | Random precision sample and targeted food/MRL check |
| [Complementary table regions](validation_templates/Validation_aveugle_tableaux_v1.1_complement_regions.xlsx) | 16 records | Additional caption-anchored records for per-mode assessment |
| [Recall](validation_templates/Validation_rappel_recall.xlsx) | 30 tables + 30 passages | Independent identification of eligible evidence items before comparison with extracted records |
| [Canadian analyte mapping](validation_templates/Validation_correspondances_a_confirmer_27.xlsx) | 27 rows | Expert review of substance correspondences |
| [LLM-only gate verification](validation_templates/Verification_portes_LLM.xlsx) | 10 records | Targeted, non-blinded verification; separate from random precision estimates |

The blinded sampling procedure uses seed `20261211`. Missing judgments are reported rather than imputed. The workbook instructions are in French (unchanged); an English translation is in [docs/VALIDATION_INSTRUCTIONS_EN.md](docs/VALIDATION_INSTRUCTIONS_EN.md).

See [workbook generation](Article1/revision/build_blind_workbooks.py), [mapping workbook generation](Article1/revision/build_pending_mappings_workbook.py) and [validation scoring](Article1/revision/score_blind_workbooks.py) for the implemented procedures.

## Data availability and reproducibility

![Three distinct sources — original research corpus, open demonstration corpus and user-provided corpus — feeding the same framework and producing traceable evidence.](assets/reproducibility.png)

*Reuse architecture. The demonstration corpus is provided as a manifest of individually licensed documents that `ingest.py` fetches from their publishers; the ingestion workflow is implemented. No third-party PDF is stored in the repository.*

| Resource | Availability |
| --- | --- |
| Source code, extraction prompt and evidence schemas | Included |
| Blank validation workbooks (instructions and headers only) | Included |
| Original source PDFs | Not redistributed owing to third-party copyright restrictions |
| Extracted evidence records, including the records sampled for validation | Not included in this repository |
| Completed reviewer workbooks and expert decisions | Not included |
| Canadian exposure master file and other study-specific inputs | Not included |
| Study results | Manuscript and accompanying supplementary material, subject to publication status |
| Demonstration corpus | Manifest of 17 open-access documents with individually verified licences ([data/demo_manifest.csv](data/demo_manifest.csv)); PDFs are fetched at run time, three are official links only |
| Research-corpus checksum inventory | Included: SHA-1 of each of the 2,601 PDF files (2,458 analysed, 143 duplicates), no file name or content ([data/research_corpus_checksums.csv](data/research_corpus_checksums.csv)) |

Researchers can investigate the implementation and run applicable modules using material they are authorized to process. Access to the same input corpus, extraction responses, external data and expert decisions is necessary to reproduce the original study's numerical results.

An open-access link does not itself establish redistribution permission. Each demonstration document carries its own verified licence and permission in the manifest; `ingest.py` fetches automatically only documents whose licence allows it, and the demonstration corpus is kept separate from the original study corpus. See [docs/DATA_AVAILABILITY.md](docs/DATA_AVAILABILITY.md).

## Repository map

```text
foods-chemical-hazard-prioritization-V3/
├── assets/                     README illustrations
├── Article1/revision/          Revision analyses and validation scripts
├── data/                       Demo and research corpus manifests
├── demo/                       Seed-only substance dictionary for the demo
├── docs/                       Reproduction, ingestion, data availability, model benchmark, changelog, release checklist
├── ingestion/                  Ingestion library
├── output/v2/
│   ├── code/                   Original analysis pipeline (unchanged except paths_v2.py)
│   └── schema/                 Schema, vocabularies and data dictionary
├── pipeline_runner/            Thin wrappers used by run_pipeline.py
├── prompts/                    Exact LLM system prompt, t4-llm-prompt-1.0
├── scripts/                    Demo manifest builder, original-vs-revised comparison, multi-model benchmark
├── tests/                      Test suite on synthetic fixtures
├── validation_templates/       Blank validation workbooks
├── ingest.py                   Corpus ingestion CLI
├── run_pipeline.py             Unified entry point
├── requirements.txt
├── CITATION.cff
├── .zenodo.json
├── LICENSE                     Apache 2.0 (code)
├── LICENSE-CC-BY-4.0.md        CC BY 4.0 (templates and documentation)
├── NOTICE
├── SECURITY.md                 How to report a vulnerability
└── README.md
```

The [revision analyses](Article1/revision/) include sensitivity analyses, ranking without nutrients, supplementary figures and blinded validation scoring. The supplementary-table builders are in [output/v2/code](output/v2/code/).

## Unchanged methodology

The methodology of the manuscript is unchanged in this revision: of the files under `output/v2/code/` and `output/v2/schema/`, only `paths_v2.py` differs from the original release (optional output-redirection variables, identical defaults). `python scripts/compare_with_baseline.py` checks this and compares the preprocessing, tagging and table-extraction outputs of the original and revised code on a synthetic document. See [docs/CHANGELOG.md](docs/CHANGELOG.md).

## Scientific scope and limitations

The framework supports evidence-based chemical hazard prioritization. Its ordinal output should not be interpreted as an absolute estimate of individual health risk or as a regulatory determination. Literature coverage, source quality, extraction performance, external exposure data and expert decisions can affect results.

The README artwork is AI-generated explanatory material. It is schematic, not a presentation of measured performance, molecular identification or scientific results. Consult the methodology and source code for formal definitions and quantitative analyses.

## Citation

**Nassima Rabhi · Abdelbasset Atia · Francis Beaudry · Sylvain Quessy**

If you use the framework, please cite the software using [CITATION.cff](CITATION.cff) and the accompanying manuscript once published:

> An AI-Assisted Framework for Food Chemical Hazard Prioritization: Development and Proof-of-Concept Application to a Traceable Evidence Corpus. *Foods*.

Software archive (Zenodo, all versions): [https://doi.org/10.5281/zenodo.25464349](https://doi.org/10.5281/zenodo.25464349). Cite this DOI rather than a version-specific one, so the reference always resolves to the latest release.

## License

- **Code:** [Apache License 2.0](LICENSE). Redistributions must keep the [NOTICE](NOTICE) file and state which files were modified.
- **Validation templates and documentation:** [CC BY 4.0](LICENSE-CC-BY-4.0.md), subject to any third-party rights in source excerpts.
- **Third-party materials:** remain subject to their respective licenses. The repository's licenses do not grant permission to redistribute copyrighted publications.

---

<p align="center">
  <sub>Designed to support transparent, traceable and reproducible food chemical hazard research.</sub>
</p>
