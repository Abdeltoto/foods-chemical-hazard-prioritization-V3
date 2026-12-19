"""T9 — Score the AI extraction against the manual gold standard (§14).

  python score_extraction.py validation/retours/T9_gold_<...>.xlsx

Gold: sheet Gold_records of the returned template. The substance is resolved with the T3 dictionary and the
harmonized value and unit are computed by the same code as for the AI records (validate_records.fill_derived), so
that both sides are compared on one scale. AI: valid table records (t4_table_records_validated.parquet) and valid
LLM records of the T9 run (t4_llm_records_t9_validated.parquet) for the gold documents.

Matching (multisets, so that a value reported twice must be extracted twice):
  value token     harmonized value rounded to 3 significant digits (≈ ±0.5 %), or the raw wording for non-detects
  strict record   document + page + substance + variable + value + unit + food (population when food is NR)  §14
  fields          identity        document + substance
                  food            document + substance + food category (occurrence and limit records)
                  concentration   strict, concentration and occurrence rate
                  unit            document + page + substance + variable + value + unit
                  effect          document + substance + qualitative variable
                  TRV/POD         strict, ADI … POD
                  limits          strict, MRL and ML (not in the §14 list, reported apart)
                  exposure        strict, EDI, HQ, MOE
                  population      document + substance + population category
                  source/context  document + page + substance + variable
Precision = TP / (TP + FP), Recall = TP / (TP + FN), F1. Accuracy_field: on the gold–AI pairs that agree on
document, page, substance, variable and value, share of the other fields (food, population, statistic, unit) that agree.

Outputs: reports/t9_extraction_scores.json, reports/t9_extraction_matches.csv (every gold and AI record, matched or not)
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

from paths_v2 import DATA, REPORTS
from schema_def import NR, nr_record
from units import squash

TRV = {"ADI", "TDI", "TWI", "PTWI", "PTMI", "ARfD", "RfD", "NOAEL", "LOAEL", "BMD", "BMDL", "POD"}
LIMITS = {"MRL", "ML"}
OCC = {"concentration", "occurrence_rate"}
EXPO = {"EDI", "HQ", "MOE"}
QUAL = {"critical_effect", "target_organ", "carcinogenicity", "genotoxicity", "reproductive_toxicity",
        "developmental_toxicity", "neurotoxicity", "immunotoxicity", "organ_toxicity"}
PAIR_FIELDS = ["food_category", "population_category", "statistic", "unit_harmonized"]


def _s(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)) or str(v).strip() in ("", "nan", "None"):
        return NR
    return str(v).strip()


def value_token(r) -> str:
    try:
        x = float(r["value_harmonized"])
        return f"{x:.3g}" if x else "0"
    except (TypeError, ValueError):
        return squash(_s(r["value_raw"])).lower()


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in ["doc_id", "chemical_canonical", "variable", "food_category", "population_category", "statistic",
              "unit_harmonized", "value_raw", "value_harmonized"]:
        df[c] = df[c].map(_s) if c in df else NR
    df["page"] = pd.to_numeric(df["page"], errors="coerce").astype("Int64").astype(str)
    df["chem"] = df["chemical_canonical"].str.lower()
    df["val"] = df.apply(value_token, axis=1)
    df["food_or_pop"] = df["food_category"].where(df["food_category"] != NR, "pop:" + df["population_category"])
    return df


KEYS = {
    "strict": ["doc_id", "page", "chem", "variable", "val", "unit_harmonized", "food_or_pop"],
    "identity": ["doc_id", "chem"],
    "food": ["doc_id", "chem", "food_category"],
    "unit": ["doc_id", "page", "chem", "variable", "val", "unit_harmonized"],
    "effect": ["doc_id", "chem", "variable"],
    "population": ["doc_id", "chem", "population_category"],
    "source_context": ["doc_id", "page", "chem", "variable"],
}
FIELDS = {  # field -> (key, row filter)
    "identity": ("identity", lambda d: d),
    "food": ("food", lambda d: d[d["variable"].isin(OCC | LIMITS) & (d["food_category"] != NR)]),
    "concentration": ("strict", lambda d: d[d["variable"].isin(OCC)]),
    "unit": ("unit", lambda d: d[d["unit_harmonized"] != NR]),
    "effect": ("effect", lambda d: d[d["variable"].isin(QUAL)]),
    "trv_pod": ("strict", lambda d: d[d["variable"].isin(TRV)]),
    "limits_mrl_ml": ("strict", lambda d: d[d["variable"].isin(LIMITS)]),
    "exposure": ("strict", lambda d: d[d["variable"].isin(EXPO)]),
    "population": ("population", lambda d: d[d["population_category"] != NR]),
    "source_context": ("source_context", lambda d: d),
}


def prf(gold: Counter, ai: Counter) -> dict:
    tp = sum((gold & ai).values())
    p = tp / sum(ai.values()) if ai else None
    r = tp / sum(gold.values()) if gold else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    rd = lambda x: None if x is None else round(x, 3)
    return {"n_gold": sum(gold.values()), "n_ai": sum(ai.values()), "tp": tp, "precision": rd(p), "recall": rd(r), "f1": rd(f1)}


def bag(d: pd.DataFrame, key: str) -> Counter:
    return Counter(map(tuple, d[KEYS[key]].values.tolist()))


def score(gold: pd.DataFrame, ai: pd.DataFrame) -> dict:
    g, a = normalize(gold), normalize(ai)
    out = {"record_strict": prf(bag(g, "strict"), bag(a, "strict")),
           "fields": {f: prf(bag(flt(g), k), bag(flt(a), k)) for f, (k, flt) in FIELDS.items()}}
    loose = ["doc_id", "page", "chem", "variable", "val"]
    gp = g.assign(_n=g.groupby(loose).cumcount())
    ap = a.assign(_n=a.groupby(loose).cumcount())
    pairs = gp.merge(ap, on=loose + ["_n"], suffixes=("_g", "_a"))
    ok = sum(int((pairs[f"{c}_g"] == pairs[f"{c}_a"]).sum()) for c in PAIR_FIELDS)
    n = len(pairs) * len(PAIR_FIELDS)
    out["accuracy_field"] = {"pairs": len(pairs), "fields_evaluated": n, "fields_correct": ok,
                             "accuracy": round(ok / n, 3) if n else None,
                             "by_field": {c: round(float((pairs[f"{c}_g"] == pairs[f"{c}_a"]).mean()), 3) if len(pairs) else None
                                          for c in PAIR_FIELDS}}
    return out


def matches(gold: pd.DataFrame, ai: pd.DataFrame) -> pd.DataFrame:
    g, a = normalize(gold), normalize(ai)
    rows = []
    for side, d, other in (("gold", g, a), ("ai", a, g)):
        left = Counter(map(tuple, other[KEYS["strict"]].values.tolist()))
        for r in d.itertuples(index=False):
            k = tuple(getattr(r, c) for c in KEYS["strict"])
            hit = left[k] > 0
            left[k] -= hit
            rows.append({"side": side, "matched": hit, **{c: getattr(r, c) for c in KEYS["strict"]},
                         "record_id": getattr(r, "record_id", ""), "value_raw": r.value_raw})
    return pd.DataFrame(rows)


def load_gold(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    from substance_matcher import Dictionary, resolve
    from validate_records import fill_derived
    g = pd.read_excel(path, sheet_name="Gold_records", dtype=str, keep_default_na=False)
    docs = pd.read_excel(path, sheet_name="Documents", dtype=str, keep_default_na=False)
    g = g[(g["doc_id"].str.strip() != "") & (g["chemical_raw"].str.strip() != "")]
    d = Dictionary.load(DATA)
    recs = []
    for r in g.to_dict("records"):
        rec = nr_record()
        rec.update({k: (v.strip() or NR) for k, v in r.items() if k in rec})
        rec["page"] = r["page"]
        res = resolve(d, rec["chemical_raw"])
        rec["chemical_canonical"] = res["chemical_canonical"] if res["chemical_canonical"] != NR else rec["chemical_raw"]
        recs.append(fill_derived(rec))
    return pd.DataFrame(recs), docs


def load_ai(doc_ids: set[str]) -> tuple[pd.DataFrame, list[str]]:
    parts, missing = [], []
    for name in ("t4_table_records_validated.parquet", "t4_llm_records_t9_validated.parquet"):
        f = DATA / name
        if not f.exists():
            missing.append(name)
            continue
        x = pd.read_parquet(f)
        parts.append(x[(x["validation_status"] == "valid") & x["doc_id"].isin(doc_ids)])
    return pd.concat(parts, ignore_index=True), missing


def main(path: Path) -> None:
    gold, docs = load_gold(path)
    sample = pd.read_csv(DATA / "validation_sample.csv", encoding="utf-8-sig")
    ids = set(sample.loc[sample["set"] == "T9_gold", "doc_id"])
    done = set(docs.loc[(docs["annotator"].str.strip() != ""), "doc_id"]) & ids
    gold = gold[gold["doc_id"].isin(done)]
    ai, missing = load_ai(done)
    rep = {"gold_file": path.name, "documents_annotated": len(done), "documents_planned": len(ids),
           "ai_sources_missing": missing, **score(gold, ai)}
    by = {}
    for col in ("family_group", "structure"):
        grp = sample.set_index("doc_id")[col]
        by[col] = {k: score(gold[gold["doc_id"].map(grp) == k], ai[ai["doc_id"].map(grp) == k])["record_strict"]
                   for k in sorted(grp[list(done)].unique())} if done else {}
    rep["record_strict_by"] = by
    if missing:
        rep["warning"] = "LLM records of the T9 documents are missing: run t4_llm_extract.py --doc-file data/validation_sample.csv --tag t9, then validate_records.py; recall is underestimated until then."
    matches(gold, ai).to_csv(REPORTS / "t9_extraction_matches.csv", index=False, encoding="utf-8-sig")
    (REPORTS / "t9_extraction_scores.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
