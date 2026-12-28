# Comparing several LLMs on the same extraction task

`scripts/benchmark_models.py` runs the T4 text-extraction stage once per model and compares what the
runs produced. Everything except the model is held constant: the same documents, the same passage
selection, the same prompt (`t4-llm-prompt-1.0`), temperature 0, the same deterministic guards and
the same T2 validation. The scientific pipeline is unchanged; the benchmark only orchestrates runs
and compares their output files.

## What it reports

| Group | Columns | How to read it |
| --- | --- | --- |
| Yield | `passages`, `records_kept`, `records_per_passage`, `claims_unique` | How much a model proposes. More is not better. |
| Rejections | `dropped_total`, `dropped_<reason>` | Records the guards refused. `passage_not_verbatim` and `chemical_not_in_passage` count answers whose quoted sentence was not in the passage, i.e. the model did not copy what it was told to copy. |
| Agreement | `benchmark_pairwise.csv`, `benchmark_claims.csv` | Pairwise Jaccard on the set of claims, and how many models found each claim. |
| Reference | `ref_precision`, `ref_recall`, `ref_f1` | Only when `--reference` supplies a validated record set. |
| Cost | `tokens_in`, `tokens_out`, `seconds`, `usd` | Token counts come from the provider's own usage figures. |

A **claim** is one extracted assertion, identified by document, page, canonical substance, food
category, variable, statistic, value and unit. Harmonized values are computed by the pipeline, not
typed by the model, so two models that read the same number make the same claim even if one wrote
`2.5` and the other `2,5`.

**Agreement is not accuracy.** Two models can agree on the same error, and a claim found by one model
alone may be the only correct one. Precision and recall require a reference set that experts have
validated; the blinded protocols in [`validation_templates/`](../validation_templates) remain the
measure of correctness, and the benchmark is a way to decide *where* that human effort goes.

## Running it

```bash
# 1. Cost estimate only. No API call, no key, no charge.
python scripts/benchmark_models.py --estimate --docs 20 \
  --models openai:gpt-4o-mini,anthropic:claude-sonnet-4-0

# 2. The real comparison, same documents for every model.
python scripts/benchmark_models.py --docs 20 \
  --models openai:gpt-4o-mini,anthropic:claude-sonnet-4-0

# 3. Precision and recall against records your reviewers validated.
python scripts/benchmark_models.py --docs 20 --models ... --reference data/validated_records.jsonl

# 4. Compare record files produced elsewhere, without running any model.
python scripts/benchmark_models.py --records "gpt-4o-mini=a.jsonl,claude-sonnet-4-0=b.jsonl"
```

Always run the estimate first: it prints the passage count and the expected spend per model before
anything is charged. Responses are cached under `cache/llm/`, keyed by provider, endpoint, model,
prompt version and passage, so re-running a model that has already answered costs nothing.

Each run writes to `<reports>/benchmark/<timestamp>/`:

| File | Contents |
| --- | --- |
| `benchmark_models.csv` | One row per model |
| `benchmark_pairwise.csv` | Pairwise overlap and Jaccard |
| `benchmark_claims.csv` | Every claim, how many models found it, and which |
| `benchmark_report.md` | The tables above as a readable report |
| `benchmark_runs.json` | What was run: prompt version, model versions, tokens, drops |

## Models beyond OpenAI and Anthropic

The `compatible` provider accepts any OpenAI-compatible chat endpoint, with the same prompt, JSON
mode, temperature, caching and guards:

```bash
export T4_LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai"
export T4_LLM_API_KEY="..."
python scripts/benchmark_models.py --docs 20 --models compatible:gemini-2.5-flash
```

This covers Gemini, Mistral, DeepSeek, Groq and OpenRouter, and self-hosted servers such as vLLM or
Ollama (`T4_LLM_BASE_URL=http://localhost:11434/v1`, `T4_LLM_API_KEY=none`), which keeps the corpus on
your own machine. A model that cannot honour JSON mode will show up as parse failures and no records.

## Prices

Prices move, so the table in `t4_llm_extract.py` is only a starting point. Override it with a file:

```bash
python scripts/benchmark_models.py --prices my_prices.json --models ...   # {"model-name": [usd_in, usd_out]}
```

A model with no known price is reported with an empty `usd` column rather than a guessed figure.

## Reporting a comparison

State the model versions (`model_version`, as returned by the provider), the prompt version, the date
of the run, the corpus and its evidence class, and the number of passages. A model name alone does not
identify what answered: providers update models behind the same name, and the benchmark records the
version string each run reported for that reason. Live LLM calls are not guaranteed to be
bit-for-bit reproducible, which is why the cached responses are what a re-analysis should start from.
