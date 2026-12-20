# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.x (`main`) | Yes |
| Earlier commits | No |

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Report it privately through GitHub: **Security → Report a vulnerability**
(<https://github.com/Abdeltoto/foods-chemical-hazard-prioritization-V3/security/advisories/new>).
Include the affected file or command, the steps to reproduce and the impact you observed.

We aim to acknowledge a report within 7 days and to agree on a fix and disclosure date with the reporter.
Fixes are released as a new version and recorded in `docs/CHANGELOG.md`.

## Scope

In scope:

- code in this repository: `run_pipeline.py`, `ingest.py`, `ingestion/`, `pipeline_runner/`, `output/v2/code/`, `Article1/revision/`, `scripts/`;
- the handling of LLM API keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`), which are read from the environment and must never be logged or written to outputs;
- document ingestion: downloads from manifest URLs and DOIs, PDF integrity checks and the licence-aware download policy;
- rule files loaded by the pipeline (`output/v2/code/*.yaml`), including the severity rules evaluated by `t6_severity.py`;
- the pinned dependencies in `requirements.txt`.

Out of scope:

- vulnerabilities in third-party services (OpenAI, Anthropic, Crossref, publishers) or in the PDFs they serve;
- running the pipeline on rule files or corpora from untrusted sources: rule files are code-equivalent configuration and must come from this repository or a trusted fork;
- the scientific content of the outputs. Questions about methodology, extraction errors or prioritization results are not security issues; please open a regular issue.

## Handling secrets and data

- Keep API keys in environment variables or a local `.env` file; `.env` is git-ignored.
- Do not commit PDFs, completed reviewer workbooks or restricted research data; `.gitignore` excludes the corpus, `*.pdf` and intermediate outputs.
- Outputs of `--provider mock` are synthetic and are never scientific evidence.
