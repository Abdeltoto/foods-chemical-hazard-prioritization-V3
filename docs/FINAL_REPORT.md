# Final report — reproducibility and FAIR improvements

Branch `improve/reproducibility-fair` (on top of `7a05b90`; merged into `main`; released as 1.0.0, replaced by 1.0.1, see `docs/CHANGELOG.md`).

## 1. Result against the acceptance criteria

| Criterion | Status | Evidence |
|---|---|---|
| Clone and install | Done | Fresh clone + new virtual environment + `pip install -r requirements.txt` worked |
| Legal demo corpus | Done | `python ingest.py --demo`: 14 of 17 documents fetched automatically; 3 given as official links only (2 EFSA CC BY-ND with bot challenge, 1 CFIA under Government of Canada terms) |
| Demo pipeline | Done | `python run_pipeline.py --mode demo --provider mock` from a clean clone: 9 stages ok, 7 skipped with reasons, 0 failed, about 75 s |
| Traceable results | Done | 248 table records on the demo corpus, all valid; each has document id, page, verbatim passage, units; `RUN_PROVENANCE.json` states the evidence class |
| Tests without proprietary data | Done | 65 tests, no PDF, key or network needed for the tests; same result in a fresh clone; CI workflow added (not yet run on GitHub) |
| Understand how to reproduce the study | Done | `docs/REPRODUCING_THE_STUDY.md` (inputs, holders, human steps, sources of divergence) |

## 2. Differences from the original repository

* Modified existing files: `output/v2/code/paths_v2.py` (environment overrides, same defaults), `.gitignore`, `README.md`, `CITATION.cff`, `.zenodo.json`. Everything else is new.
* Original vs revised: source diff of `output/v2/code` and `output/v2/schema` is `paths_v2.py` only; T1, T1b, T3 and T4 outputs on the same synthetic PDF are identical (`docs/baseline_comparison.json`).
* The scientific methodology, the prompt (SHA-256 `fbc721d0…eecc21b`), rules, thresholds and grids are untouched.

## 3. Remaining limitations

1. **The study cannot be reproduced from the repository alone**: the 2,458-document corpus, the Chemi/PubChem exports, FDA TDS/NHANES files, the Canadian master workbook and all expert decisions are external. T5–T8 were therefore not run on the demo corpus; they are reported as skipped.
2. **The demo run does not use a real LLM.** The mock provider produced no records. `--provider openai|anthropic` on the demo corpus is implemented but was **not executed** (no API key in the working environment), so the real-provider path is untested here beyond the key check and the guards' unit tests.
3. **Continuous integration.** The workflow runs tests on Python 3.12 and 3.13 and a manifest dry run. Python 3.11 is not supported: `requirements.txt` (unchanged from the original release) pins `numpy==2.5.0`, which requires Python 3.12 or later.
4. **Demo-corpus coverage.** No Health Canada document with a verifiable open licence and a stable PDF was found (a CFIA report is listed as link-only). Of the 14 downloaded documents, table records came from 6 documents and 22 substances in the run; the seed-only dictionary is smaller than the study's.
5. **Licences**: checked from publisher statements, Europe PMC/Crossref records and the licence printed in the PDFs; for the two EFSA documents the licence rests on the Europe PMC record because the publisher page refuses scripted access. No legal review was done.
6. **Release metadata**: ORCID iDs could not be verified from public sources and are absent; Atia has no affiliation in the record; `date-released` is the original value. See `docs/RELEASE_CHECKLIST.md`. No DOI exists or was invented.
7. **Workarounds for original-code edge cases** (outside the scripts, documented in `docs/CHANGELOG.md`): missing v1 comparison file in T3, empty T1b outputs, `validate_records.py` on zero records. The original scripts still fail on these inputs if run directly.
8. **English instructions** are a translation in `docs/VALIDATION_INSTRUCTIONS_EN.md`; the French sheets inside the workbooks were not changed. The translation has not been reviewed by a second person.
9. Defects found in my own new code and fixed: truncated-PDF acceptance, undetected identical copies, inconsistent manifest rows being fetched.

## 4. Decisions that need the authors

Author affiliations and ORCIDs, release date, whether to publish the research-corpus checksum inventory, whether templates should be a separate Zenodo record (single licence field), and the merge/tag/publish steps.
