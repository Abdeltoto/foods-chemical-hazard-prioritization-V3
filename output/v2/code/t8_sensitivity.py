"""T8 — Sensitivity of the 7 × 7 priority classes (§10) to the choices of T6–T7. Nothing here changes the main result.

Each scenario changes one input, reclassifies with the same matrix and counts the substances that change class:
  S1 exposure source   US lower bound instead of the Canadian master file, where both exist
  S2 non-detects       US mid and upper bounds (non-detect = LOD/2, LOD) for substances classed with US exposure
  S3 arsenic           total arsenic instead of inorganic arsenic (speciation decision of 9 Oct.)
  S4 human validation  severity proposed by the rules before human validation (T6), instead of the validated one
  S5 former MCDA       six-criterion P_i of the first pipeline (bibliography cues, output/data/mcda_joined_mentions.csv):
                       Spearman rank correlation with the 7 × 7 classes. Different construct, kept only because the
                       sprint asked for it; v2 of the methodology removed numeric scores.
The rank distance between two classes counts steps on TE > E > ME > M > MF > F > TF.

Outputs: data/sensitivity_mcda.csv (one row per classified substance), reports/t8_sensitivity_report.json
"""
from __future__ import annotations

import json

import pandas as pd
from scipy.stats import spearmanr

from ordinal_grid import PRIORITY, exposure_level, priority
from paths_v2 import DATA, OUT, REPORTS

RANK = {p: i for i, p in enumerate(PRIORITY)}


def shift(base: pd.Series, alt: pd.Series) -> dict:
    ok = alt.isin(PRIORITY)
    d = (alt[ok].map(RANK) - base[ok].map(RANK))
    return {"n_compared": int(ok.sum()), "n_changed": int((d != 0).sum()),
            "share_changed": round(float((d != 0).mean()), 3) if ok.any() else None,
            "higher_priority": int((d < 0).sum()), "lower_priority": int((d > 0).sum()),
            "max_steps": int(d.abs().max()) if ok.any() else 0,
            "not_classifiable": int((~ok).sum())}


def main() -> None:
    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    base = p[p["priority_class"] != "non priorisable"].copy()
    us = pd.read_csv(DATA / "exposure_p95.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str).set_index("substance_id")
    rep = {}

    both = (base["p95_canada"] != "") & (base["p95_us_lb"] != "")
    base["s1_us_instead_of_canada"] = [
        priority(s, exposure_level(float(u))) if b else "" for s, u, b in zip(base["severity_category"], base["p95_us_lb"], both)]
    rep["S1_exposure_source_us_lb"] = shift(base.loc[both, "priority_class"], base.loc[both, "s1_us_instead_of_canada"])

    is_us = base["exposure_source"] == "us_nhanes_x_fda_tds_lb"
    for b in ("mb", "ub"):
        lv = base["substance_id"].map(us[f"exposure_level_{b}"]).fillna("")
        base[f"s2_us_{b}"] = [priority(s, e) if u else "" for s, e, u in zip(base["severity_category"], lv, is_us)]
        rep[f"S2_us_{b}"] = shift(base.loc[is_us, "priority_class"], base.loc[is_us, f"s2_us_{b}"])

    exp = pd.read_csv(DATA / "exposure_final.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str).set_index("substance_id")
    ias = base[base["substance_id"] == "GRP:inorganic-arsenic"]
    if len(ias) and "CAS:7440-38-2" in exp.index:
        tot = exp.loc["CAS:7440-38-2"]
        lvl = exposure_level(float(tot["edi_p95_ug_kg_bw_d"])) if tot["edi_p95_ug_kg_bw_d"] else "NR"
        rep["S3_total_arsenic"] = {
            "inorganic": f"{ias.iloc[0]['severity_category']} × {ias.iloc[0]['exposure_level']} → {ias.iloc[0]['priority_class']}",
            "total": f"{ias.iloc[0]['severity_category']} × {lvl} (P95 {tot['edi_p95_ug_kg_bw_d']}, {tot['exposure_source']}) → "
                     f"{priority(ias.iloc[0]['severity_category'], lvl)}"}

    base["s4_severity_before_validation"] = [priority(s, e) for s, e in zip(base["proposed_category"], base["exposure_level"])]
    rep["S4_severity_before_human_validation"] = shift(base["priority_class"], base["s4_severity_before_validation"])
    rep["S4_severity_before_human_validation"]["class_changed_or_not_classifiable"] = base.loc[
        base["s4_severity_before_validation"] != base["priority_class"], ["canonical_name", "proposed_category", "severity_category"]
    ].apply(lambda r: f"{r.canonical_name} ({r.proposed_category or 'NR'} → {r.severity_category})", axis=1).tolist()

    m = pd.read_csv(OUT / "data" / "mcda_joined_mentions.csv", encoding="utf-8-sig", low_memory=False)
    m["key"] = m["chemical"].str.lower().str.strip()
    m = m.dropna(subset=["P_i"]).drop_duplicates("key")
    pi = dict(zip(m["key"], m["P_i"]))
    cas = dict(zip(m["cas_from_chemi"].dropna().astype(str).str.strip(), m["P_i"]))
    base["mcda_p_i"] = [pi.get(n.lower(), cas.get(s.removeprefix("CAS:"))) for n, s in zip(base["canonical_name"], base["substance_id"])]
    j = base.dropna(subset=["mcda_p_i"])
    rho, pval = spearmanr(j["priority_class"].map(RANK), -j["mcda_p_i"].astype(float)) if len(j) > 2 else (float("nan"),) * 2
    rep["S5_former_mcda_p_i"] = {"n_matched": len(j), "spearman_rho": round(float(rho), 3), "p_value": float(f"{pval:.3g}"),
                                 "note": "rho > 0 means the two orders agree (P_i taken in decreasing order)"}

    cols = ["substance_id", "canonical_name", "severity_category", "proposed_category", "exposure_level", "exposure_source",
            "priority_class", "s1_us_instead_of_canada", "s2_us_mb", "s2_us_ub", "s4_severity_before_validation", "mcda_p_i"]
    base[cols].to_csv(DATA / "sensitivity_mcda.csv", index=False, encoding="utf-8-sig")
    (REPORTS / "t8_sensitivity_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
