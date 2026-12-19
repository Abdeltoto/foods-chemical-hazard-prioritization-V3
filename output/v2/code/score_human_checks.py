"""Human review of the AI judgments on the T3 / T4 samples (reports/human_checks_*.csv, read_validation_workbook.py).

The reviewer judged each item against the PDF passage. Values accepted for `human_check`:
  T4 sheets: VRAI/FAUX (the extraction is correct or not, the reviewer's own judgment), or d'accord/pas d'accord with
             the AI judgment;
  T3 sheet:  "Jugement IA confirmé" (the AI judgment holds) / "Correction requise" (the T3 decision must change).
For each sheet: precision by the human, precision by the AI, agreement and Cohen's kappa between the two.

Output: reports/human_checks_scores.json
"""
from __future__ import annotations

import json
import math

import pandas as pd

from paths_v2 import REPORTS

TRUE = {"vrai", "true", "1", "oui", "correct"}
FALSE = {"faux", "false", "0", "non", "wrong"}


def b(v) -> float:
    v = str(v).strip().lower()
    return 1.0 if v in TRUE else 0.0 if v in FALSE else math.nan


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def kappa(a: pd.Series, h: pd.Series) -> float | None:
    po = float((a == h).mean())
    pe = float(a.mean() * h.mean() + (1 - a.mean()) * (1 - h.mean()))
    return None if pe == 1 else round((po - pe) / (1 - pe), 3)


def scores(ai: pd.Series, hu: pd.Series, extra: pd.DataFrame | None = None) -> dict:
    ok = ai.notna() & hu.notna()
    ai, hu = ai[ok], hu[ok]
    n, kh, ka = len(hu), int(hu.sum()), int(ai.sum())
    out = {"n": n, "precision_human": round(kh / n, 3), "precision_human_wilson95": wilson(kh, n),
           "precision_ai": round(ka / n, 3), "agreement": round(float((ai == hu).mean()), 3), "cohen_kappa": kappa(ai, hu),
           "ai_true_human_false": int(((ai == 1) & (hu == 0)).sum()), "ai_false_human_true": int(((ai == 0) & (hu == 1)).sum())}
    if extra is not None:
        dis = extra.loc[ok[ok].index][(ai != hu).values]
        out["disagreements"] = dis.to_dict("records")
    return out


def main() -> None:
    rep = {}
    f = REPORTS / "human_checks_Extraction_tableaux_T4.csv"
    if f.exists():
        t = pd.read_csv(f, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        rep["t4_tables"] = scores(t["jugement_IA"].map(b), t["human_check"].map(b),
                                  t[["record_id", "chemical_raw", "food_raw", "value_raw", "unit_raw", "commentaire"]])
    f = REPORTS / "human_checks_Extraction_texte_LLM_T4.csv"
    if f.exists():
        t = pd.read_csv(f, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        rep["t4_llm"] = {f"round_{r}": scores(g["jugement_IA"].map(b), g["human_check"].map(b),
                                              g[["record_id", "chemical_raw", "value_raw", "commentaire"]])
                         for r, g in t.groupby("review_round")}
        rep["t4_llm"]["note"] = "round 2 = sample drawn after the automatic guards: the measure of the retained pipeline"
    f = REPORTS / "human_checks_Mentions_substances_T3.csv"
    if f.exists():
        t = pd.read_csv(f, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        # jugement_IA = is the pipeline decision (accepted_initial) right; "Correction requise" = the decision must change
        ai = t["jugement_IA"].map(b)
        hu = ai.where(~t["human_check"].str.contains("correction", case=False), 0.0)
        rep["t3_mentions"] = {"all": scores(ai, hu, t[["sample", "surface", "canonical_name", "commentaire"]]),
                              "by_sample": {s: {"n": len(g), "precision_human": round(float(hu[g.index].mean()), 3)}
                                            for s, g in t.groupby("sample")}}
    rep["reviewer"] = "N. Rabhi, 2026-10-08"
    (REPORTS / "human_checks_scores.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: ({kk: vv for kk, vv in v.items() if kk != "disagreements"} if isinstance(v, dict) else v)
                      for k, v in rep.items()}, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
