#!/usr/bin/env python3
"""Compare several LLMs on the T4 text-extraction stage of the framework.

The same passages, the same prompt (`t4-llm-prompt-1.0`), the same temperature (0) and the same
post-LLM guards are used for every model, so that what differs between two runs is the model alone.
Nothing here changes the scientific pipeline: the benchmark calls `t4_llm_extract.py` once per model
with its own output tag, then compares the evidence records the runs produced.

What is measured, per model
  yield        passages sent, records kept, records per passage
  rejections   records the deterministic guards dropped, by reason (see `to_records`); a high
               `passage_not_verbatim` or `chemical_not_in_passage` rate means the model paraphrased
               or invented the sentence it was told to copy
  agreement    pairwise Jaccard index on the set of extracted claims, and the number of models that
               extracted each claim (a claim found by one model only is not evidence of error, but it
               is where human verification is worth most)
  reference    optional: precision, recall and F1 against a validated record set you supply
  cost         tokens in/out from the provider's own usage counters, seconds, and USD when a price
               is known for the model

What is NOT measured: accuracy. Agreement between models is not correctness, and this benchmark does
not replace the human validation protocols in `validation_templates/`. Only a reference set that
experts have validated gives precision and recall.

Usage
  # cost estimate only, no API call, no key needed
  python scripts/benchmark_models.py --estimate --models openai:gpt-4o-mini,anthropic:claude-sonnet-4-0

  # run the models on the same 20 documents, then compare
  python scripts/benchmark_models.py --models openai:gpt-4o-mini,anthropic:claude-sonnet-4-0 --docs 20

  # an OpenAI-compatible endpoint (Gemini, Mistral, DeepSeek, Groq, OpenRouter, vLLM, Ollama)
  T4_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai \
  T4_LLM_API_KEY=... python scripts/benchmark_models.py --models compatible:gemini-2.5-flash --docs 20

  # compare record files produced elsewhere, without running anything
  python scripts/benchmark_models.py --records "gpt-4o-mini=a.jsonl,claude-sonnet-4-0=b.jsonl"

  # precision and recall against a validated reference set
  python scripts/benchmark_models.py --records ... --reference data/validated_records.jsonl

Outputs, under <reports>/benchmark/<run>/ : benchmark_models.csv (one row per model),
benchmark_pairwise.csv, benchmark_claims.csv (every claim and which models found it),
benchmark_report.md and benchmark_runs.json (what was run, with prompt version and model versions).

Prices are USD per million tokens and change often: the built-in table is the one in
`t4_llm_extract.py`, and `--prices prices.json` ({"model": [in, out]}) overrides it. A model with no
price is reported with an empty cost, never with a guessed one.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CODE = REPO / "output" / "v2" / "code"

NR = "NR"
# Fields that identify one extracted claim. Harmonized value and unit are produced by the pipeline's
# own code, not by the model, so two models that read the same number agree here even when they wrote
# it differently ("2.5" vs "2,5").
CLAIM_FIELDS = ("doc_id", "page", "chemical_canonical", "food_category", "variable", "statistic",
                "value_key", "unit_key")


# ---------------------------------------------------------------- record sets

def _norm(value: object) -> str:
    s = "" if value is None else str(value).strip()
    return re.sub(r"\s+", " ", s).casefold() or NR.casefold()


def claim_key(rec: dict) -> tuple[str, ...]:
    """The identity of a claim: document, page, substance, matrix, variable, statistic, value, unit."""
    value = rec.get("value_harmonized")
    if value in (None, "", NR):
        value = rec.get("value_numeric")
    if value in (None, "", NR):
        value = rec.get("value_raw")
    unit = rec.get("unit_harmonized")
    if unit in (None, "", NR):
        unit = rec.get("unit_raw")
    if isinstance(value, float) and value == int(value):
        value = int(value)
    parts = {**{f: _norm(rec.get(f)) for f in CLAIM_FIELDS if f not in ("value_key", "unit_key")},
             "value_key": _norm(value), "unit_key": _norm(unit)}
    return tuple(parts[f] for f in CLAIM_FIELDS)


def load_records(path: Path) -> list[dict]:
    """Read a JSONL evidence-record file. A malformed line stops the comparison rather than skewing it."""
    records = []
    with Path(path).open(encoding="utf-8") as handle:
        for n, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError as exc:
                raise SystemExit(f"{path}:{n}: not valid JSON ({exc})")
    return records


def claim_sets(record_files: dict[str, Path]) -> dict[str, set[tuple[str, ...]]]:
    return {name: {claim_key(r) for r in load_records(path)} for name, path in record_files.items()}


# ---------------------------------------------------------------- metrics

def jaccard(a: set, b: set) -> float:
    union = len(a | b)
    return round(len(a & b) / union, 4) if union else 0.0


def pairwise_table(claims: dict[str, set]) -> list[dict]:
    names = list(claims)
    rows = []
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            shared = claims[left] & claims[right]
            rows.append({
                "model_a": left, "model_b": right,
                "claims_a": len(claims[left]), "claims_b": len(claims[right]),
                "shared": len(shared), "only_a": len(claims[left] - claims[right]),
                "only_b": len(claims[right] - claims[left]), "jaccard": jaccard(claims[left], claims[right]),
            })
    return rows


def consensus_table(claims: dict[str, set]) -> list[dict]:
    """Every claim, how many models extracted it, and which ones."""
    names = list(claims)
    everything = sorted(set().union(*claims.values())) if claims else []
    rows = []
    for key in everything:
        found = [n for n in names if key in claims[n]]
        rows.append({**dict(zip(CLAIM_FIELDS, key)), "n_models": len(found), "models": "|".join(found)})
    return rows


def reference_scores(found: set, reference: set) -> dict:
    """Precision, recall and F1 of one model against a validated reference set of claims."""
    true_positive = len(found & reference)
    precision = true_positive / len(found) if found else 0.0
    recall = true_positive / len(reference) if reference else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"ref_true_positive": true_positive, "ref_false_positive": len(found - reference),
            "ref_false_negative": len(reference - found), "ref_precision": round(precision, 4),
            "ref_recall": round(recall, 4), "ref_f1": round(f1, 4)}


def usd(tokens_in: int, tokens_out: int, price: tuple[float, float] | None) -> float | str:
    if not price:
        return ""
    return round(tokens_in / 1e6 * price[0] + tokens_out / 1e6 * price[1], 4)


def model_rows(claims: dict[str, set], runs: dict[str, dict], prices: dict[str, list],
               reference: set | None) -> list[dict]:
    rows = []
    for name, found in claims.items():
        run = runs.get(name, {})
        dropped = run.get("dropped") or {}
        records = run.get("records")
        row = {
            "model": name,
            "provider": run.get("provider", ""),
            "model_version": "|".join(run.get("model_versions") or []),
            "documents": run.get("documents", ""),
            "passages": run.get("passages", ""),
            "records_kept": records if records is not None else "",
            "claims_unique": len(found),
            "records_per_passage": (round(records / run["passages"], 3)
                                    if records is not None and run.get("passages") else ""),
            "dropped_total": sum(dropped.values()),
            **{f"dropped_{reason}": count for reason, count in sorted(dropped.items())},
            "tokens_in": run.get("tokens_in", ""),
            "tokens_out": run.get("tokens_out", ""),
            "seconds": run.get("seconds", ""),
            "usd": usd(run.get("tokens_in", 0), run.get("tokens_out", 0),
                       prices.get(run.get("model", name)) or prices.get(name)),
        }
        if reference is not None:
            row.update(reference_scores(found, reference))
        rows.append(row)
    return rows


# ---------------------------------------------------------------- running the models

def parse_models(spec: str) -> list[tuple[str, str]]:
    out = []
    for item in [s.strip() for s in spec.split(",") if s.strip()]:
        if ":" not in item:
            raise SystemExit(f"--models wants provider:model, got {item!r}")
        provider, model = item.split(":", 1)
        if provider not in ("openai", "anthropic", "compatible", "mock"):
            raise SystemExit(f"unknown provider {provider!r} in {item!r}")
        out.append((provider, model.strip()))
    return out


def slug(provider: str, model: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", f"{provider}_{model}").strip("_").lower()


def run_model(provider: str, model: str, args: argparse.Namespace, reports: Path) -> dict:
    """One `t4_llm_extract.py` run. Returns its run log, or its estimate when --estimate is set."""
    tag = f"bench_{slug(provider, model)}"
    env = {**os.environ, "T4_LLM_PROVIDER": provider, "T4_LLM_MODEL": model,
           "PYTHONWARNINGS": "ignore", "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "t4_llm_extract.py", "--tag", tag]
    if args.doc_file:
        command += ["--doc-file", str(Path(args.doc_file).resolve())]
    else:
        command += ["--docs", str(args.docs)]
    if args.estimate:
        command.append("--estimate")
    print(f"--> {provider}:{model}", flush=True)
    done = subprocess.run(command, cwd=CODE, env=env, text=True, capture_output=True)
    if done.returncode != 0:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-5:]
        raise SystemExit(f"{provider}:{model} failed ({done.returncode}):\n" + "\n".join(tail))
    try:
        payload = json.loads(done.stdout[done.stdout.find("{"): done.stdout.rfind("}") + 1])
    except ValueError:
        raise SystemExit(f"{provider}:{model}: could not read the run log from the extractor output")
    payload["tag"] = tag
    return payload


# ---------------------------------------------------------------- report

def markdown_report(rows: list[dict], pairs: list[dict], claims: dict[str, set], meta: dict) -> str:
    def table(data: list[dict], columns: list[str]) -> str:
        head = "| " + " | ".join(columns) + " |\n|" + "|".join([" --- "] * len(columns)) + "|\n"
        body = "".join("| " + " | ".join(str(r.get(c, "")) for c in columns) + " |\n" for r in data)
        return head + body

    main_columns = [c for c in ("model", "model_version", "documents", "passages", "records_kept",
                                "claims_unique", "records_per_passage", "dropped_total", "tokens_in",
                                "tokens_out", "seconds", "usd", "ref_precision", "ref_recall", "ref_f1")
                    if any(str(r.get(c, "")) != "" for r in rows)]
    drop_columns = ["model"] + sorted({c for r in rows for c in r if c.startswith("dropped_")
                                      and c != "dropped_total"})
    shared_by_all = set.intersection(*claims.values()) if claims else set()
    singletons = {name: len(found - set().union(*(s for n, s in claims.items() if n != name)))
                  for name, found in claims.items()} if len(claims) > 1 else {}

    text = [f"# Multi-model benchmark of the T4 text extraction\n",
            f"- Run: `{meta['run']}` ({meta['at']})",
            f"- Prompt: `{meta['prompt_version']}`, temperature 0, identical passages and guards for every model",
            f"- Corpus: {meta['corpus']}",
            f"- Evidence class: {meta['evidence_class']}",
            "",
            "Agreement between models is not accuracy. Precision and recall appear only when a validated",
            "reference set is supplied with `--reference`; the human protocols in `validation_templates/`",
            "remain the measure of correctness.", "",
            "## Per model\n", table(rows, main_columns)]
    if len(drop_columns) > 1:
        text += ["## Records dropped by the deterministic guards\n",
                 "`passage_not_verbatim` and `chemical_not_in_passage` count answers whose quoted sentence",
                 "was not in the passage: the model did not copy what it was asked to copy.\n",
                 table(rows, drop_columns)]
    if pairs:
        text += ["## Pairwise agreement on extracted claims\n", table(pairs, list(pairs[0]))]
    if claims:
        text += ["## Consensus\n",
                 f"- Claims extracted by every model: **{len(shared_by_all)}**",
                 f"- Claims extracted by at least one model: **{len(set().union(*claims.values()))}**"]
        for name, count in singletons.items():
            text += [f"- Found by `{name}` alone: {count}"]
        text += ["", "Claims found by a single model are listed in `benchmark_claims.csv` and are where",
                 "human verification is worth most.", ""]
    return "\n".join(text) + "\n"


def write_csv(path: Path, rows: list[dict]) -> None:
    import csv
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


# ---------------------------------------------------------------- entry point

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", help="comma-separated provider:model, e.g. openai:gpt-4o-mini,anthropic:claude-sonnet-4-0")
    parser.add_argument("--records", help="compare existing files instead of running: name=path,name=path")
    parser.add_argument("--reference", help="JSONL of validated records: adds precision, recall and F1")
    parser.add_argument("--docs", type=int, default=20, help="first N canonical documents (0 = all)")
    parser.add_argument("--doc-file", help="CSV with a doc_id column; replaces --docs")
    parser.add_argument("--estimate", action="store_true", help="passages, tokens and cost only; no API call")
    parser.add_argument("--prices", help='JSON file {"model": [usd_in, usd_out]} per million tokens')
    parser.add_argument("--out", help="output folder (default: <reports>/benchmark/<timestamp>)")
    args = parser.parse_args(argv)
    if not args.models and not args.records:
        parser.error("give --models (run them) or --records (compare files already produced)")

    sys.path.insert(0, str(CODE))
    from paths_v2 import REPORTS  # noqa: E402  (reads FCHP_REPORTS, like the rest of the pipeline)
    from t4_llm_extract import PRICES, PROMPT_VERSION  # noqa: E402

    prices = {k: list(v) for k, v in PRICES.items()}
    if args.prices:
        prices.update(json.loads(Path(args.prices).read_text(encoding="utf-8")))

    run_name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out).resolve() if args.out else REPORTS / "benchmark" / run_name
    out.mkdir(parents=True, exist_ok=True)

    runs: dict[str, dict] = {}
    record_files: dict[str, Path] = {}
    if args.models:
        from paths_v2 import DATA  # noqa: E402
        for provider, model in parse_models(args.models):
            name = f"{provider}:{model}"
            payload = run_model(provider, model, args, out)
            runs[name] = payload
            if not args.estimate:
                record_files[name] = DATA / payload["output"]
    if args.records:
        for item in [s for s in args.records.split(",") if s.strip()]:
            if "=" not in item:
                parser.error(f"--records wants name=path, got {item!r}")
            name, path = item.split("=", 1)
            record_files[name.strip()] = Path(path.strip()).resolve()

    (out / "benchmark_runs.json").write_text(
        json.dumps({"run": run_name, "prompt_version": PROMPT_VERSION, "estimate_only": args.estimate,
                    "runs": runs}, indent=2), encoding="utf-8")

    if args.estimate:
        rows = [{"model": name, **{k: v for k, v in payload.items() if k not in ("note", "model")}}
                for name, payload in runs.items()]
        write_csv(out / "benchmark_estimate.csv", rows)
        print(json.dumps(rows, indent=2))
        print(f"\nEstimate written to {out}")
        return 0

    claims = claim_sets(record_files)
    reference = {claim_key(r) for r in load_records(Path(args.reference))} if args.reference else None
    rows = model_rows(claims, runs, prices, reference)
    pairs = pairwise_table(claims)
    meta = {"run": run_name, "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "prompt_version": PROMPT_VERSION,
            "corpus": args.doc_file or (f"first {args.docs} documents" if args.models else "records supplied"),
            "evidence_class": ("synthetic_mock" if any(n.startswith("mock:") for n in claims)
                               else "depends on the corpus; see RUN_PROVENANCE.json of each run")}
    write_csv(out / "benchmark_models.csv", rows)
    write_csv(out / "benchmark_pairwise.csv", pairs)
    write_csv(out / "benchmark_claims.csv", consensus_table(claims))
    (out / "benchmark_report.md").write_text(markdown_report(rows, pairs, claims, meta), encoding="utf-8")
    print(json.dumps(rows, indent=2))
    print(f"\nBenchmark written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
