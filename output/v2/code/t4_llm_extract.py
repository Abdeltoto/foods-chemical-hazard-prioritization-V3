"""T4 (part 2) — Extraction of evidence records from running text with an LLM.

Passages: body blocks of the main zone (not references / back matter) that contain at least one
accepted T3 substance mention AND either a number followed by a unit or a toxicology keyword.
Tables are handled by the deterministic extractor (t4_tables.py) and are not sent to the LLM.

The LLM returns only what it reads (raw fields + vocabulary choices) and must copy, verbatim, the
sentence that contains each value. The code then fills identifiers, document/page/section,
canonical substance (T3 `resolve`), data_type and harmonized values (`fill_derived`), so that no
harmonized value is ever typed by the model. Every record is then checked by the T2 validator.

Reproducibility: temperature 0, prompt version + SHA-256 and model name logged per run, and every
response cached under cache/llm/<sha256>.json (key = provider, model, prompt version, passage).

Providers (env T4_LLM_PROVIDER): openai | anthropic | compatible | mock. Model: env T4_LLM_MODEL.
`compatible` is any OpenAI-compatible endpoint (T4_LLM_BASE_URL + T4_LLM_API_KEY): Gemini, Mistral,
DeepSeek, Groq, OpenRouter, vLLM or a local Ollama server, with the same prompt and guards.
`mock` is a deterministic regex stand-in used only to test the pipeline end to end; its records are
tagged extractor "mock" and must never be used as evidence.

Usage:
  python t4_llm_extract.py --estimate --docs 50            # passages, tokens and cost, no API call
  python t4_llm_extract.py --docs 50                        # run on the first 50 documents
  T4_LLM_PROVIDER=mock python t4_llm_extract.py --docs 5    # pipeline test without API key
  python t4_llm_extract.py --doc-file data/validation_sample.csv --tag t9   # T9/T10 documents, separate output

Each run also writes reports/timing_llm<_tag>.csv: seconds per document (API calls and cache hits counted apart), §15.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from paths_v2 import DATA, REPORTS
from schema_def import NR, VOCAB, nr_record
from substance_matcher import Dictionary, resolve
from units import squash
from validate_records import fill_derived

PROMPT_VERSION = "t4-llm-prompt-1.0"
CACHE = DATA.parent / "cache" / "llm"
OUT_FILE = DATA / "t4_llm_records.jsonl"
RUN_LOG = REPORTS / "t4_llm_runs.jsonl"

# USD per million tokens (input, output); override with T4_PRICE_IN / T4_PRICE_OUT.
PRICES = {
    "gpt-4o-mini": (0.15, 0.60), "gpt-4o": (2.50, 10.0), "gpt-4.1-mini": (0.40, 1.60), "gpt-4.1": (2.0, 8.0),
    "claude-3-5-haiku-latest": (0.80, 4.0), "claude-sonnet-4-0": (3.0, 15.0),
}
OUTPUT_RATIO = 0.35  # expected output tokens / input tokens, for the estimate only

NUM_UNIT_RE = re.compile(
    r"\d(?:[\d.,]*)\s*(?:±\s*[\d.,]+\s*)?(?:[µμu]g|mg|ng|pg|g)\s*(?:/|per\s)\s*(?:kg|g|l|L|ml|mL|day|d|person)|"
    r"\d\s*(?:ppm|ppb|ppt)\b|\d\s*%\s*(?:of\s+(?:the\s+)?samples|positive|contaminated|detected)", re.I)
TOX_RE = re.compile(
    r"\b(?:ADI|TDI|TWI|PTWI|PTMI|ARfD|RfD|NOAEL|LOAEL|BMDL?\d*|MRL|maximum (?:residue )?levels?|"
    r"carcinogen\w*|genotox\w*|mutagen\w*|neurotox\w*|nephrotox\w*|hepatotox\w*|immunotox\w*|"
    r"reproductive tox\w*|developmental tox\w*|endocrine disrupt\w*|IARC|Group [12][AB]?|critical effect|target organ)\b",
    re.I)

LLM_FIELDS = {
    "chemical_raw": "substance name exactly as written in the passage",
    "food_raw": "food matrix exactly as written, or NR",
    "food_category": "one of the food_category vocabulary values",
    "country": "country/region as written, or NR",
    "processing_stage": "one of the processing_stage vocabulary values",
    "population_raw": "population exactly as written, or NR",
    "population_category": "one of the population_category vocabulary values",
    "variable": "one of the variable vocabulary values",
    "statistic": "one of the statistic vocabulary values",
    "value_raw": "value exactly as written (numbers, '<LOD', 'Group 2B'), or NR for qualitative effects",
    "unit_raw": "unit exactly as written, or NR",
    "n_samples": "integer or NR",
    "n_positive": "integer or NR",
    "lod_raw": "LOD with unit as written, or NR",
    "loq_raw": "LOQ with unit as written, or NR",
    "nd_treatment": "one of the nd_treatment vocabulary values",
    "model": "deterministic | probabilistic | NR (EDI only)",
    "effect_raw": "health effect / target organ / classification as written (qualitative variables), or NR",
    "source_passage": "the complete sentence containing the value, copied character for character",
    "ambiguity_note": "why the record is uncertain, or NR",
}

SYSTEM_PROMPT = f"""You extract chemical food-safety evidence from scientific text.
Return JSON: {{"records": [ ... ]}}. One record per value. Each record has exactly these keys:
{json.dumps(LLM_FIELDS, indent=1)}

Vocabularies (use exactly these strings; NR when not stated):
food_category: {VOCAB['food_category']}
processing_stage: {VOCAB['processing_stage']}
population_category: {VOCAB['population_category']}
variable: {VOCAB['variable']}
statistic: {VOCAB['statistic']}
nd_treatment: {VOCAB['nd_treatment']}

Rules:
1. Extract only what the passage states. Never infer, compute, convert or complete a value.
2. source_passage is copied verbatim from the passage and contains chemical_raw and value_raw.
3. A value is attached to the food, population and substance the sentence attaches it to. If the sentence
   does not say which food a concentration belongs to, do not extract it.
4. Values cited from another study ("according to EFSA...", "X et al. reported") are extracted only for
   TRV/POD/MRL/ML variables (ADI, TDI, NOAEL, ...); otherwise skip them.
5. Qualitative effects (critical_effect, target_organ, carcinogenicity, genotoxicity, ...) use value_raw = NR
   and the effect wording in effect_raw.
6. Absent information is the string "NR". If nothing is extractable, return {{"records": []}}."""

KEEP_KEYS = list(LLM_FIELDS)

# Post-LLM guards, from the error classes of the first review sample (reports/t4_llm_review_sample_judged.csv).
LIMIT_RE = re.compile(r"\b(?:maximum (?:permissible |permitted |allowable |recommended )?(?:levels?|limits?)|MPLs?|MRLs?|"
                      r"legal limits?|is permitted|are permitted|should be ≤|limit for)\b", re.I)
NON_FOOD_RE = re.compile(r"\b(?:urin\w*|plasma|serum|blood|groundwater|surface water|wastewater|soils?|sediments?|"
                         r"culture medium|in vitro|exposing|exposed to|incubat\w*|inoculat\w*|spiked|applied to|"
                         r"sprayed|fortified|reduced to|decreased|kGy|cured meat model)\b", re.I)
OCCURRENCE_VARS = ("concentration", "occurrence_rate")


# ------------------------------------------------------------------ passages

def select_passages(doc_ids: list[str]) -> pd.DataFrame:
    m = pq.read_table(DATA / "substance_mentions.parquet",
                      columns=["doc_id", "page", "block_no", "zone", "block_kind", "accepted"],
                      filters=[("doc_id", "in", doc_ids), ("accepted", "=", True), ("zone", "=", "main"),
                               ("block_kind", "=", "body")]).to_pandas()
    keys = set(zip(m["doc_id"], m["page"], m["block_no"]))
    b = pq.read_table(DATA / "blocks.parquet", columns=["doc_id", "page", "block_no", "text_raw", "section", "kind"],
                      filters=[("doc_id", "in", doc_ids), ("kind", "=", "body")]).to_pandas()
    b = b[[k in keys for k in zip(b["doc_id"], b["page"], b["block_no"])]]
    b = b[b["text_raw"].str.len() >= 40]
    hit = b["text_raw"].map(lambda t: bool(NUM_UNIT_RE.search(t) or TOX_RE.search(t)))
    return b[hit].sort_values(["doc_id", "page", "block_no"]).reset_index(drop=True)


def first_docs(n: int) -> list[str]:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    docs = docs[~docs["is_duplicate"].astype(bool)].sort_values("doc_id")
    return docs["doc_id"].head(n).tolist() if n else docs["doc_id"].tolist()


def user_prompt(row) -> str:
    return f"Section: {row.section or 'NR'}\nPassage:\n{row.text_raw}"


# ------------------------------------------------------------------ providers

def _key(provider: str, model: str, user: str) -> str:
    return hashlib.sha256(json.dumps([provider, model, PROMPT_VERSION, SYSTEM_PROMPT, user]).encode()).hexdigest()


def call_openai(model: str, user: str, base_url: str | None = None, api_key: str | None = None) -> tuple[str, dict]:
    from openai import OpenAI
    client = OpenAI(**{k: v for k, v in (("base_url", base_url), ("api_key", api_key)) if v})
    r = client.chat.completions.create(
        model=model, temperature=0, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}])
    return r.choices[0].message.content, {"in": r.usage.prompt_tokens, "out": r.usage.completion_tokens,
                                          "model_version": r.model}


def call_compatible(model: str, user: str) -> tuple[str, dict]:
    """Any OpenAI-compatible chat endpoint (Gemini, Mistral, DeepSeek, Groq, OpenRouter, vLLM, Ollama).

    T4_LLM_BASE_URL is the endpoint, T4_LLM_API_KEY the key ("none" for a local server without one).
    The prompt, temperature, JSON mode, caching and the post-LLM guards are identical to `openai`.
    """
    base_url = os.environ.get("T4_LLM_BASE_URL")
    if not base_url:
        raise SystemExit("provider 'compatible' needs T4_LLM_BASE_URL (e.g. https://host/v1)")
    return call_openai(model, user, base_url=base_url, api_key=os.environ.get("T4_LLM_API_KEY") or "none")


def call_anthropic(model: str, user: str) -> tuple[str, dict]:
    import anthropic
    r = anthropic.Anthropic().messages.create(
        model=model, temperature=0, max_tokens=4096, system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user}])
    text = "".join(b.text for b in r.content if b.type == "text")
    return text, {"in": r.usage.input_tokens, "out": r.usage.output_tokens, "model_version": r.model}


MOCK_RE = re.compile(r"([^.;]*?\b(\d+(?:\.\d+)?)\s*((?:[µμu]g|mg|ng)\s*/\s*kg)\b[^.;]*)")


def call_mock(_model: str, user: str, mentions: list[str]) -> tuple[str, dict]:
    """Regex stand-in: first 'number unit/kg' sentence containing a known mention -> concentration, food NR."""
    text = user.split("Passage:\n", 1)[1]
    recs = []
    for sent, val, unit in MOCK_RE.findall(text):
        chem = next((s for s in mentions if s in sent), None)
        if chem:
            r = {k: NR for k in KEEP_KEYS}
            r.update(chemical_raw=chem, variable="concentration", statistic="NR", value_raw=val, unit_raw=unit,
                     source_passage=sent.strip(), ambiguity_note="mock provider")
            recs.append(r)
            break
    return json.dumps({"records": recs}), {"in": len(SYSTEM_PROMPT + user) // 4, "out": 50, "model_version": "mock"}


def ask(provider: str, model: str, user: str, mentions: list[str]) -> tuple[dict, dict, bool]:
    CACHE.mkdir(parents=True, exist_ok=True)
    # The endpoint is part of the cache key: two endpoints can serve the same model name.
    cache_provider = (f"compatible@{os.environ.get('T4_LLM_BASE_URL', '')}" if provider == "compatible" else provider)
    k = _key(cache_provider, model, user)
    f = CACHE / f"{k}.json"
    if f.exists():
        c = json.loads(f.read_text(encoding="utf-8"))
        return c["response"], c["usage"], True
    if provider == "openai":
        text, usage = call_openai(model, user)
    elif provider == "compatible":
        text, usage = call_compatible(model, user)
    elif provider == "anthropic":
        text, usage = call_anthropic(model, user)
    elif provider == "mock":
        text, usage = call_mock(model, user, mentions)
    else:
        raise SystemExit(f"unknown provider {provider}")
    try:
        resp = json.loads(text[text.find("{"): text.rfind("}") + 1])
    except ValueError:
        resp = {"records": [], "parse_error": text[:500]}
    f.write_text(json.dumps({"key": k, "provider": provider, "model": model, "prompt_version": PROMPT_VERSION,
                             "user": user, "response": resp, "usage": usage}, ensure_ascii=False), encoding="utf-8")
    return resp, usage, False


# ------------------------------------------------------------------ records

def to_records(resp: dict, row, d: Dictionary, year: str, extractor: str, now: str) -> tuple[list[dict], list[str]]:
    out, dropped = [], []
    block_sq = squash(row.text_raw)
    for i, r in enumerate(resp.get("records", []) or []):
        if not isinstance(r, dict):
            dropped.append("not_an_object")
            continue
        r = {k: (NR if r.get(k) in (None, "", "null") else r.get(k)) for k in KEEP_KEYS}
        if squash(str(r["source_passage"])) not in block_sq or len(squash(str(r["source_passage"]))) < 10:
            dropped.append("passage_not_verbatim")
            continue
        if squash(str(r["chemical_raw"])) not in squash(str(r["source_passage"])):
            dropped.append("chemical_not_in_passage")
            continue
        passage = str(r["source_passage"])
        if r["variable"] in OCCURRENCE_VARS + ("TDI", "ADI", "EDI") and LIMIT_RE.search(passage):
            dropped.append("limit_wording_not_ML")
            continue
        if r["variable"] in OCCURRENCE_VARS and r["food_raw"] == NR:
            dropped.append("occurrence_without_food")
            continue
        if r["variable"] in OCCURRENCE_VARS and NON_FOOD_RE.search(passage):
            dropped.append("non_food_matrix_or_experiment")
            continue
        rec = nr_record()
        for k in KEEP_KEYS:
            if k != "ambiguity_note":
                rec[k] = r[k] if not isinstance(r[k], (int, float)) or k in ("n_samples", "n_positive") else str(r[k])
        res = resolve(d, rec["chemical_raw"])
        if res["chemical_canonical"] == NR:
            dropped.append("substance_not_resolved")
            continue
        rec.update(chemical_canonical=res["chemical_canonical"], cas=res["cas"], family=res["family"] or NR)
        notes = [n for n in (r["ambiguity_note"], res["ambiguity_note"]) if n not in (NR, None)]
        var = rec["variable"]
        rec["data_type"] = ("regulatory" if var in ("ADI", "TDI", "TWI", "PTWI", "PTMI", "ARfD", "RfD", "MRL", "ML")
                            else "modelled" if var in ("EDI", "HQ", "MOE") else "measured")
        rec.update({
            "record_id": f"T4L-{row.doc_id}-p{int(row.page)}b{int(row.block_no)}-{i}", "doc_id": row.doc_id,
            "year": year, "page": int(row.page), "source_type": "text", "table_id": NR,
            "section": row.section if isinstance(row.section, str) and row.section else NR,
            "extraction_method": "llm", "extractor": extractor, "extracted_at": now,
            "ambiguity_flag": bool(notes), "ambiguity_note": "; ".join(notes) if notes else NR,
        })
        out.append(fill_derived(rec))
    return out, dropped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=50, help="first N canonical documents (0 = all)")
    ap.add_argument("--estimate", action="store_true", help="count passages/tokens and cost, no API call")
    ap.add_argument("--doc-file", help="CSV with a doc_id column (e.g. data/validation_sample.csv); replaces --docs")
    ap.add_argument("--tag", default="", help="suffix of the output files, e.g. t9: data/t4_llm_records_t9.jsonl")
    args = ap.parse_args()
    provider = os.environ.get("T4_LLM_PROVIDER", "openai")
    model = os.environ.get("T4_LLM_MODEL", "mock" if provider == "mock" else "gpt-4o-mini")
    doc_ids = pd.read_csv(args.doc_file, encoding="utf-8-sig")["doc_id"].tolist() if args.doc_file else first_docs(args.docs)
    suffix = f"_{args.tag}" if args.tag else ""
    passages = select_passages(doc_ids)
    n_in = sum(len(SYSTEM_PROMPT) + len(user_prompt(r)) for r in passages.itertuples()) / 4
    if args.estimate:
        p_in, p_out = PRICES.get(model, (float(os.environ.get("T4_PRICE_IN", 0)), float(os.environ.get("T4_PRICE_OUT", 0))))
        est = {"documents": len(doc_ids), "documents_with_passages": int(passages["doc_id"].nunique()),
               "passages": len(passages), "input_tokens": round(n_in), "output_tokens_assumed": round(n_in * OUTPUT_RATIO),
               "model": model, "usd_per_mtok_in_out": [p_in, p_out],
               "estimated_usd": round(n_in / 1e6 * p_in + n_in * OUTPUT_RATIO / 1e6 * p_out, 2),
               "note": "tokens = characters/4; output assumed 35% of input"}
        name = args.tag or f"{args.docs}docs"
        (REPORTS / f"t4_llm_estimate_{name}.json").write_text(json.dumps(est, indent=2), encoding="utf-8")
        print(json.dumps(est, indent=2))
        return
    key_env = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "compatible": "T4_LLM_API_KEY"}
    if provider != "mock" and not os.environ.get(key_env[provider]):
        raise SystemExit(f"no API key for {provider}; set {key_env[provider]} or use T4_LLM_PROVIDER=mock")
    d = Dictionary.load(DATA)
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig", dtype={"year": str})
    years = dict(zip(docs["doc_id"], docs["year"].fillna(NR)))
    ments = pq.read_table(DATA / "substance_mentions.parquet", columns=["doc_id", "page", "block_no", "surface", "accepted"],
                          filters=[("doc_id", "in", doc_ids), ("accepted", "=", True)]).to_pandas()
    by_block = ments.groupby(["doc_id", "page", "block_no"])["surface"].apply(lambda s: sorted(set(s), key=len, reverse=True)).to_dict()
    extractor = f"{provider}:{model} {PROMPT_VERSION}"
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    t0, n_rec, hits, tok_in, tok_out, versions = time.time(), 0, 0, 0, 0, set()
    dropped: dict[str, int] = {}
    timing: dict[str, dict] = {}
    out_file = OUT_FILE.with_name(f"t4_llm_records{suffix}.jsonl" if provider != "mock" else f"t4_llm_records_mock{suffix}.jsonl")
    with out_file.open("w", encoding="utf-8") as f:
        for row in passages.itertuples():
            t_call = time.time()
            resp, usage, cached = ask(provider, model, user_prompt(row), by_block.get((row.doc_id, row.page, row.block_no), []))
            tm = timing.setdefault(row.doc_id, {"passages": 0, "api_calls": 0, "cache_hits": 0, "seconds": 0.0})
            tm["passages"] += 1
            tm["cache_hits" if cached else "api_calls"] += 1
            tm["seconds"] += time.time() - t_call
            hits += cached
            tok_in, tok_out = tok_in + usage.get("in", 0), tok_out + usage.get("out", 0)
            versions.add(usage.get("model_version", model))
            recs, drop = to_records(resp, row, d, str(years.get(row.doc_id, NR)), extractor, now)
            for x in drop:
                dropped[x] = dropped.get(x, 0) + 1
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n_rec += len(recs)
    run = {"at": now, "provider": provider, "model": model, "model_versions": sorted(versions),
           "prompt_version": PROMPT_VERSION, "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
           "temperature": 0, "documents": len(doc_ids), "passages": len(passages), "cache_hits": hits,
           "tokens_in": tok_in, "tokens_out": tok_out, "records": n_rec, "dropped": dropped,
           "output": out_file.name, "seconds": round(time.time() - t0)}
    with RUN_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(run) + "\n")
    pd.DataFrame([{"doc_id": k, **v, "seconds": round(v["seconds"], 2), "provider": provider, "model": model, "at": now}
                  for k, v in timing.items()]).to_csv(REPORTS / f"timing_llm{suffix}.csv", index=False, encoding="utf-8-sig")
    print(json.dumps(run, indent=2))


if __name__ == "__main__":
    main()
