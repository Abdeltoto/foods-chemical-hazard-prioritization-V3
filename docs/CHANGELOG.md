# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/). Versions follow the release plan in
`docs/RELEASE_CHECKLIST.md`. The original release is commit `7a05b90` (manuscript foods-4763513).

## [Unreleased]

### Added
- `scripts/benchmark_models.py`: runs the T4 text extraction once per model on the same passages, prompt, temperature and
  guards, then compares yield, records rejected by each guard, pairwise agreement on extracted claims, token use, time and
  cost, plus precision and recall when a validated reference set is given (`--reference`). `--estimate` prices a comparison
  without any API call. Documented in `docs/BENCHMARK.md`; covered by `tests/test_benchmark_models.py`, which includes an
  end-to-end run of two mock models on a generated PDF.
- T4 provider `compatible`: any OpenAI-compatible endpoint (`T4_LLM_BASE_URL`, `T4_LLM_API_KEY`), including self-hosted
  servers, with the same prompt, JSON mode, temperature 0, response cache and post-LLM guards as the `openai` provider. The
  endpoint is part of the cache key, so two endpoints serving the same model name do not share cached responses. No change
  to the prompt, the guards, the schema or any scoring rule.
- `data/research_corpus_checksums.csv`: SHA-1 checksum, T1 identifier and page count of each of the 2,601 PDF files of the study
  corpus (2,458 analysed, 143 duplicates), exported from T1's `documents.csv`. No file name, title or content.
  `tests/test_corpus_checksums.py` checks its structure and that it holds no file name.
- Zenodo concept DOI `10.5281/zenodo.25464349` (all versions) in the README (badge and citation section) and in `CITATION.cff`
  (`doi`, `identifiers`); `tests/test_release_metadata.py` accepts this DOI only.

### Changed
- `scripts/compare_with_baseline.py`: the source check now also compares, statement by statement, the parts of
  `t4_llm_extract.py` that decide what is sent to a model and what is kept from its answer (`PROMPT_VERSION`,
  `LLM_FIELDS`, `SYSTEM_PROMPT`, `KEEP_KEYS`, `OCCURRENCE_VARS`, the four guard regular expressions,
  `select_passages`, `user_prompt` and `to_records`). Adding a provider therefore no longer fails the check, while any
  change to the prompt, the passage selector or the guards does — including one that leaves the T1-T4 outputs identical.

### Removed
- `docs/FINAL_REPORT.md` and `docs/IMPROVEMENT_PLAN.md`: internal working notes of the reproducibility revision. Their
  content is covered by this changelog, `docs/REPRODUCING_THE_STUDY.md`, `docs/DATA_AVAILABILITY.md` and the README.

## [1.0.1] — 2026-12-20

Replaces 1.0.0. No change to the code, prompt, rules or methodology.

### Removed
- `validation_templates/*.xlsx`: every data row (233 sampled records). The copies published in 1.0.0 still contained the
  extracted records drawn for validation, with source passages quoted from copyrighted documents (`source_passage`,
  `context_passage`, `texte`, `caption`), and the Canadian exposure values of the 27 mappings. They now hold the
  instructions, column headers and drop-down lists only. `Article1/revision/export_blank_validation_templates.py`
  produces them this way, and `tests/test_validation_templates.py` fails if a data row comes back.
- History rewritten so that no commit contains the sampled records; the original release commit is now
  `7a05b90`, and references to the baseline commit were updated accordingly.

### Fixed
- Windows: `pipeline_runner/shims/t3_tag_corpus_no_v1.py` now calls `t3.main()` under `if __name__ == "__main__":`.
  Without it, the worker processes started by `t3_tag_corpus.py` re-imported the shim and the stage failed with
  `BrokenProcessPool`, so `run_pipeline.py` and the synthetic and baseline tests failed on Windows.
- Windows: `.gitattributes` keeps LF line endings in the checkout. With `core.autocrlf=true`, the prompt file was checked out
  with CRLF and its SHA-256 no longer matched the published value.
- Repository URL in `README.md` and `CITATION.cff` points to `foods-chemical-hazard-prioritization-V3`.

### Security
- `SECURITY.md`: supported versions, private reporting through GitHub, scope (API keys, ingestion, rule files, dependencies).
- `.github/dependabot.yml`: security-only updates for the pinned `requirements.txt`, grouped monthly updates for GitHub Actions.
- CI job `dependency-audit` runs `pip-audit` on `requirements.txt`.
- CI restricts the `GITHUB_TOKEN` to `contents: read` (CodeQL `actions/missing-workflow-permissions`).
- `pytest` 8.3.4 → 9.0.3 (PYSEC-2026-1845). Test-only dependency; no effect on the pipeline or its results.

### Changed
- CI runs the test suite on `windows-latest` in addition to `ubuntu-latest`.
- CI runs on pushes to `main` and on pull requests, instead of twice for every pull-request commit.
- Code licence changed from MIT to Apache-2.0, with a `NOTICE` file naming the authors; `CITATION.cff`, `.zenodo.json` and the
  README updated. Templates and documentation remain CC BY 4.0.

## [1.0.0] — 2026-12-20, withdrawn

Published on GitHub and Zenodo, then withdrawn: its validation workbooks still contained the sampled records (see 1.0.1).

### Scientific integrity statement
No extraction rule, LLM prompt, threshold, ordinal grid, unit conversion, severity rule or scoring function was changed.
Of the files under `output/v2/code/` and `output/v2/schema/`, exactly one differs from the original release: `paths_v2.py`
(see "Changed"). `scripts/compare_with_baseline.py` verifies this and compares the T1, T1b, T3 and T4 outputs of the original and
revised code on the same synthetic document (identical; report in `docs/baseline_comparison.json`).

### Added
- `run_pipeline.py`: unified entry point, modes `demo` and `research`, providers `mock`, `openai`, `anthropic`; evidence-class
  labelling (`synthetic_mock`, `demonstration_corpus`, `research`), `RUN_PROVENANCE.json`, `RUN_BANNER.txt`, explicit *skipped* stages with reasons.
- `ingest.py` and `ingestion/`: local, manifest, DOI, URL and inventory ingestion; SHA-256; PDF integrity (header, end marker, opens,
  not encrypted, bot-challenge page detection); duplicate detection; T1-compatible stable document ids; licence-aware download policy.
- `data/demo_manifest.csv` (17 open-access documents with individually verified licences, no PDF committed) and
  `data/research_corpus_manifest.csv` (header only), `data/README.md`.
- `demo/`: seed-only substance dictionary and its builder (wraps the unchanged `t3_build_dictionary.py`).
- `prompts/t4-llm-prompt-1.0.txt`: the exact system prompt, tested against the code.
- `pipeline_runner/`: `shims/t3_tag_corpus_no_v1.py` and `compat.py` (see "Workarounds").
- `tests/` (61 tests): units and value parsing (positive, negative, missing, wrong units), ordinal grids and priority matrix, LLM hallucination
  guards, ingestion, end-to-end run on a generated PDF, `run_pipeline.py`, original-vs-revised equivalence.
- `.github/workflows/ci.yml`: tests on Python 3.12 and 3.13 without API keys; demo manifest dry run.
- `docs/`: `REPRODUCING_THE_STUDY.md`, `INGESTION.md`, `DATA_AVAILABILITY.md`, `VALIDATION_INSTRUCTIONS_EN.md`, `RELEASE_CHECKLIST.md`.
- README rewritten (objectives, Mermaid workflow, structure, installation, quick start, data availability, validation, prompt versioning, limits).

### Changed
- `output/v2/code/paths_v2.py`: optional environment overrides `FCHP_ROOT`, `FCHP_CORPUS`, `FCHP_DATA`, `FCHP_CACHE`, `FCHP_REPORTS`.
  Defaults are the original values, so an existing checkout behaves identically. Directory creation at import is kept (as in the original) to remain behaviour-preserving.
- `.gitignore`: `workspace/`.
- `CITATION.cff`, `.zenodo.json`: abstract, preferred citation (status *submitted*, no DOI), version, licence boundaries. No DOI invented.

### Workarounds (outside the original scripts)
- `t3_tag_corpus.py` ends with an optional "v1 vs v2" report that reads `output/data/chemical_mentions.csv`, a file of an earlier study version that is not
  distributed; on a clean clone it crashes after writing every file the later stages use. The shim skips only that report and runs the original script otherwise.
- When no caption-only table exists, T1b writes parquet files without columns and `t4_tables.py` / `validate_records.py` fail on a missing column.
  `pipeline_runner/compat.py` rewrites those two files as empty files with the usual schema (no cell or region added or removed).
- `validate_records.py` fails on a record file with zero records (the mock provider writes none); `run_pipeline.py` skips that call and says so.

### Known limitations of the original code, left untouched on purpose
- `t6_severity.py` evaluates rule conditions from `anses_rules.yaml` with `eval`; the file is trusted, versioned input. Do not load rule files from untrusted sources.
- `units.py` reads an ADI/TDI-type value in `mg/kg` (without `bw`) as per kg body weight; the harmonisation note says so on the record.
- `test_t2_validator.py` and `test_score_extraction.py` (in `output/v2/code/`) need pipeline outputs and expert workbooks that are not distributed; they are
  not part of `pytest` on a clean clone (`pytest.ini` points to `tests/`).
- `t3_build_dictionary.py`, `t5`, `t6`, `t7`, `t8` need external inputs listed in `docs/REPRODUCING_THE_STUDY.md`.
- Document identifiers depend on the path relative to the project root, so moving a corpus changes identifiers unless the same relative paths are kept.

### Fixed in new code during development
- A truncated PDF download was accepted because MuPDF repairs it; it is now rejected.
- Byte-identical local files were not flagged as duplicates; they are now registered once, with `duplicate_of`.
- A manifest row inconsistent with the licence rules (auto download without verified permission) was reported but still fetched; it is now refused.
