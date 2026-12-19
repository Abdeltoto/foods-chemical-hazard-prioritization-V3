"""Scores the filled blinded workbooks (see build_blind_workbooks.py) and prints the numbers for the response letter.

  - Table extraction v1.1: precision overall and per mode (table_ruled / table_region), from
    output/v2/validation/Validation_T4_tableaux_v1.1_*.xlsx (sheet A) + the region complement.
  - LLM: precision per reviewer, consensus precision (both VRAI), Cohen's kappa between the two reviewers.
  - Recall: an annotated item is found when a record (valid or rejected) of the same document and page has the
    same numeric value and a substance name that matches; qualitative items match on substance and variable.
    The manual adjudication in out/recall_adjudication.csv overrides this automatic result.
  - LLM gate check: verdicts of the targeted, non-blinded verification.

Missing verdicts are reported, not imputed. Output: Article1/revision/out/blind_scores.json
"""
from __future__ import annotations

import json
import re
import sys
from math import sqrt
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
VAL = HERE / "validation"
V2 = ROOT / "output" / "v2"
QUALITATIVE = {"critical_effect", "target_organ", "carcinogenicity", "genotoxicity", "reproductive_toxicity",
               "developmental_toxicity", "neurotoxicity", "immunotoxicity", "organ_toxicity"}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def verdicts(df: pd.DataFrame) -> pd.Series:
    return df["human_check"].astype(str).str.strip().str.upper().map({"VRAI": True, "TRUE": True, "VALID": True,
                                                                      "FAUX": False, "FALSE": False})


def precision(df: pd.DataFrame) -> dict:
    v = verdicts(df)
    k, n = int(v.sum()), int(v.notna().sum())
    return {"n_judged": n, "n_missing": int(v.isna().sum()), "n_correct": k,
            "precision": round(k / n, 3) if n else None, "wilson95": wilson(k, n)}


def kappa(a: pd.Series, b: pd.Series) -> dict:
    m = a.notna() & b.notna()
    a, b = a[m].astype(bool), b[m].astype(bool)
    n = len(a)
    if n == 0:
        return {"n": 0}
    po = float((a == b).mean())
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return {"n": n, "agreement": round(po, 3), "kappa": round((po - pe) / (1 - pe), 3) if pe < 1 else None,
            "disagreements": int((a != b).sum())}


def tables() -> dict:
    v11 = sorted(VAL.glob("Validation_T4_tableaux_v1.1_*.xlsx"))[-1]
    a = pd.read_excel(v11, "A_aleatoire_50")
    b = pd.read_excel(v11, "B_aliments_LMR_20")
    c = pd.read_excel(VAL / "Validation_aveugle_tableaux_v1.1_complement_regions.xlsx", "Regions_16")
    by_mode = pd.concat([a, c])
    return {"random_50": precision(a), "targeted_limit_food_20": precision(b),
            "table_ruled": precision(by_mode[by_mode.source_type == "table_ruled"]),
            "table_region": precision(by_mode[by_mode.source_type == "table_region"])}


def _llm_sheet(f: Path) -> pd.DataFrame:
    """Reviewer 2 renamed the sheet (LLM_blind_50); take the one sheet whose name starts with LLM_."""
    x = pd.ExcelFile(f)
    return pd.read_excel(x, next(s for s in x.sheet_names if s.startswith("LLM_")))


def llm() -> dict:
    e1 = _llm_sheet(VAL / "Validation_aveugle_LLM_evaluateur1.xlsx")
    e2 = _llm_sheet(VAL / "Validation_aveugle_LLM_evaluateur2.xlsx")
    m = e1[["record_id"]].assign(r1=verdicts(e1)).merge(e2[["record_id"]].assign(r2=verdicts(e2)), on="record_id")
    both = m.dropna(subset=["r1", "r2"])
    cons = (both.r1.astype(bool) & both.r2.astype(bool))
    return {"reviewer_1": precision(e1), "reviewer_2": precision(e2),
            "consensus_both_true": {"n": len(both), "n_correct": int(cons.sum()),
                                    "precision": round(float(cons.mean()), 3) if len(both) else None,
                                    "wilson95": wilson(int(cons.sum()), len(both))},
            "inter_rater": kappa(m.r1, m.r2)}


def _num(x) -> float | None:
    """First number of a cell: '0.629 ± 0.067f' -> 0.629, '< 0.002' -> 0.002, '1,5' -> 1.5."""
    m = re.search(r"-?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?", str(x).replace("\u2212", "-"))
    return float(m.group().replace(",", ".")) if m else None


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def recall(f: Path = VAL / "Validation_rappel_recall.xlsx") -> dict:
    items = pd.read_excel(f, "Elements").dropna(subset=["unit_id"])
    units = pd.concat([pd.read_csv(VAL / "manifests" / "recall_tables.csv"),
                       pd.read_csv(VAL / "manifests" / "recall_passages.csv")])
    filled = pd.concat([pd.read_excel(f, "Tableaux_30"), pd.read_excel(f, "Passages_30")])
    rec = pd.read_parquet(V2 / "data" / "evidence_records.parquet")
    llm_all = pd.read_json(V2 / "data" / "t4_llm_records.jsonl", lines=True)
    llm_t9 = pd.read_json(V2 / "data" / "t4_llm_records_t9.jsonl", lines=True)
    tab_all = pd.read_json(V2 / "data" / "t4_table_records.jsonl", lines=True)
    pool = pd.concat([rec, llm_all, llm_t9, tab_all], ignore_index=True).drop_duplicates("record_id")
    pool["v"] = pool["value_raw"].map(_num)
    pool["s"] = pool["chemical_raw"].map(_norm) + "|" + pool["chemical_canonical"].map(_norm)

    items = items.merge(units[["unit_id", "doc_id", "page"]], on="unit_id", how="left")
    found = []
    for it in items.itertuples():
        cand = pool[(pool.doc_id == it.doc_id) & (pool.page == it.page)]
        sub = _norm(it.substance)
        cand = cand[cand.s.str.contains(sub, regex=False)] if sub else cand.iloc[0:0]
        if str(it.variable) in QUALITATIVE:
            hit = cand[cand.variable == it.variable]
        else:
            v = _num(it.valeur)
            hit = cand[cand.v.sub(v).abs() <= 1e-9 * max(abs(v or 0), 1)] if v is not None else cand.iloc[0:0]
        found.append({"record_ids": "|".join(hit.record_id.head(5)),
                      "valid": bool((hit.get("validation_status", pd.Series(dtype=str)) == "valid").any())})
    items = pd.concat([items.reset_index(drop=True), pd.DataFrame(found, columns=["record_ids", "valid"])], axis=1)
    items["match"] = items.record_ids.astype(bool).map({True: "found_exact", False: "not_found"})
    items["adjudication_note"] = ""

    # Free-text annotations rarely match automatically; out/recall_adjudication.csv holds the item-by-item
    # comparison with the records of the same page and overrides the automatic result.
    adj_f = HERE / "out" / "recall_adjudication.csv"
    if adj_f.exists():
        adj = pd.read_csv(adj_f, encoding="utf-8-sig", keep_default_na=False)
        for a in adj.itertuples():
            m = (items.unit_id == a.unit_id) & (items.substance == a.substance)
            if a.valeur:
                m &= items.valeur.astype(str).str.contains(a.valeur, regex=False)
            m &= items.match == "not_found"
            i = items.index[m][:1]
            items.loc[i, ["match", "record_ids", "adjudication_note"]] = [a.match, a.record_id, a.note]
            items.loc[i, "valid"] = bool((pool.loc[pool.record_id == a.record_id, "validation_status"] == "valid").any())
    items.to_csv(HERE / "out" / "recall_matching.csv", index=False, encoding="utf-8-sig")

    def block(prefix: str) -> dict:
        it = items[items.unit_id.str.startswith(prefix)]
        u = filled[filled.unit_id.str.startswith(prefix)]
        n = len(it)
        k_exact = int((it.match == "found_exact").sum())
        k_any = int((it.match != "not_found").sum())
        k_valid_exact = int(((it.match == "found_exact") & it.valid).sum())
        r = lambda k: round(k / n, 3) if n else None
        return {"units_annotated": int(u.n_elements_total.notna().sum()),
                "units_with_evidence": int((u.n_elements_total.fillna(0) > 0).sum()),
                "items_listed": n, "items_total_estimated": float(u.n_elements_total.fillna(0).sum()),
                "match_counts": it.match.value_counts().to_dict(),
                "recall_exact": r(k_exact), "recall_exact_wilson95": wilson(k_exact, n),
                "recall_any_match": r(k_any), "recall_any_match_wilson95": wilson(k_any, n),
                "recall_exact_valid_record": r(k_valid_exact), "recall_exact_valid_wilson95": wilson(k_valid_exact, n)}
    return {"tables": block("T"), "text_passages": block("P"), "all_units": block(""),
            "note": "Automatic matching overridden by out/recall_adjudication.csv."}


def gate_check() -> dict:
    g = pd.read_excel(VAL / "Verification_portes_LLM.xlsx", "Portes_LLM")
    g["ok"] = verdicts(g)
    return {f"{s} — {p}": {"n": int(len(d)), "correct": int(d.ok.sum()), "missing": int(d.ok.isna().sum())}
            for (s, p), d in g.groupby(["chemical_canonical", "porte"])}


def main() -> None:
    out = {}
    for name, fn in (("tables_v1_1", tables), ("llm_blinded", llm), ("recall", recall), ("llm_gate_check", gate_check)):
        try:
            out[name] = fn()
        except Exception as exc:  # a workbook not yet returned must not block the others
            out[name] = {"error": f"{type(exc).__name__}: {exc}"}
    (HERE / "out" / "blind_scores.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    json.dump(out, sys.stdout, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
