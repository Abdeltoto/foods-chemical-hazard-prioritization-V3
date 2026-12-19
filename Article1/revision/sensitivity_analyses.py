"""Sensitivity analyses requested by the reviewers of Foods-4763513 (round 1).

Inputs are the deposited supplementary tables (S4, S6, S7) and the pipeline hazard-identification file,
so every number can be traced to the submitted material. Outputs go to Article1/revision/out/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "output" / "v2" / "code"))
from ordinal_grid import EXPOSURE, MATRIX, PRIORITY_ABBR, SEVERITY, SEXTILES, exposure_level, sextiles  # noqa: E402

SUPP = ROOT / "Article1" / "_txt" / "supp"
OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

CLASSES = ["TE", "E", "ME", "M", "MF", "F", "TF"]
TOP3 = {"TE", "E", "ME"}
ESSENTIAL_ANALYTES = {"Magnésium", "Zinc", "Fer", "Manganèse", "Cuivre", "Sélénium", "Molybdène", "Chrome",
                      "Calcium", "Potassium", "Sodium", "Phosphore", "Iode", "Cobalt"}
ESSENTIAL_SUBSTANCES = {"Magnesium", "Zinc", "Iron", "Manganese", "Copper", "Selenium", "Molybdenum", "Chromium",
                        "Calcium", "Potassium", "Sodium", "Phosphorus", "Iodine", "Cobalt"}


def cls(sev: str, exp: str) -> str:
    if sev not in SEVERITY or exp not in EXPOSURE:
        return "NR"
    return MATRIX[SEVERITY.index(sev)][EXPOSURE.index(exp)]


def load():
    s4 = pd.read_excel(SUPP / "Table_S4_canadian_chronic_dietary_exposure.xlsx", "S4_all_analytes")
    s6 = pd.read_excel(SUPP / "Table_S6_canada_exposure_dictionary_matching.xlsx", "S6_all_analytes")
    s7 = pd.read_excel(SUPP / "Table_S7_chemical_hazard_prioritization.xlsx", "S7_all_retained")
    hz = pd.read_csv(ROOT / "output" / "v2" / "data" / "hazard_identification.csv")
    return s4, s6, s7, hz


def reclassify(s7: pd.DataFrame, th: dict, p95_col: str = "p95_edi_ug_kg_bw_day") -> pd.Series:
    exp = s7[p95_col].apply(lambda v: exposure_level(v, th) if pd.notna(v) else "NR")
    return pd.Series([cls(s, e) for s, e in zip(s7.anses_severity_category, exp)], index=s7.index)


SCENARIOS: dict[str, pd.Series] = {}


def compare(base: pd.Series, alt: pd.Series, names: pd.Series, label: str | None = None) -> dict:
    if label:
        SCENARIOS[label] = alt
    m = base.isin(CLASSES)
    b, a = base[m], alt[m]
    steps = [abs(CLASSES.index(x) - CLASSES.index(y)) if (x in CLASSES and y in CLASSES) else None
             for x, y in zip(b, a)]
    changed = [n for n, x, y in zip(names[m], b, a) if x != y]
    top_in = sorted(set(names[m][a.isin(TOP3)]) - set(names[m][b.isin(TOP3)]))
    top_out = sorted(set(names[m][b.isin(TOP3)]) - set(names[m][a.isin(TOP3)]))
    return {
        "n_compared": int(m.sum()),
        "n_changed": len(changed),
        "share_changed": round(len(changed) / max(int(m.sum()), 1), 3),
        "max_steps": max([s for s in steps if s is not None], default=0),
        "n_not_classifiable": int((~a.isin(CLASSES)).sum()),
        "very_high_or_high": sorted(names[m][a.isin({"TE", "E"})]),
        "entered_top3": top_in,
        "left_top3": top_out,
        "class_counts": {c: int((a == c).sum()) for c in CLASSES},
    }


def main() -> None:
    s4, s6, s7, hz = load()
    names = s7.substance_canonical_name
    base = s7.priority_class_abbreviation.fillna("NR")
    res: dict = {}

    # 0. Reproduce the published thresholds and classes
    th0 = sextiles(s4.chronic_edi_p95)
    res["R0_reproduction"] = {"thresholds": {k: float(f"{v:.4g}") for k, v in th0.items()},
                             "classes_reproduced": int((reclassify(s7, th0) == base).sum()), "n": len(s7)}

    # 1. Essential nutrients: excluded from thresholds and from the ranking (R1-C6)
    s4_nn = s4[~s4.standardized_analyte_name.isin(ESSENTIAL_ANALYTES)]
    th_nn = sextiles(s4_nn.chronic_edi_p95)
    s7_nn = s7[~names.isin(ESSENTIAL_SUBSTANCES)]
    res["R1_nutrients_excluded"] = {
        "analytes_removed": sorted(set(s4.standardized_analyte_name) & ESSENTIAL_ANALYTES),
        "substances_removed_from_ranking": sorted(set(names) & ESSENTIAL_SUBSTANCES),
        "thresholds": {k: float(f"{v:.4g}") for k, v in th_nn.items()},
        **compare(base[s7_nn.index], reclassify(s7_nn, th_nn), s7_nn.substance_canonical_name, "nutrients_excluded"),
    }

    # 2. Thresholds shifted by one sextile, up or down (R1-C5, R2)
    exp_idx = s7.exposure_level_aprime_to_gprime.map({e: i for i, e in enumerate(EXPOSURE)})
    for label, d in (("R2a_exposure_one_level_lower", +1), ("R2b_exposure_one_level_higher", -1)):
        def shift(i):
            if pd.isna(i) or i == 6:  # G′ (zero P95) is not a sextile and stays G′
                return "NR" if pd.isna(i) else "G′"
            return EXPOSURE[int(min(max(i + d, 0), 5))]
        alt = pd.Series([cls(s, shift(i)) for s, i in zip(s7.anses_severity_category, exp_idx)], index=s7.index)
        res[label] = compare(base, alt, names, label[4:])

    # 3. Alternative binnings (R2): thresholds from the retained substances only; log-scale equal-width bins
    th_ret = sextiles(s7.p95_edi_ug_kg_bw_day)
    res["R3a_sextiles_from_retained_only"] = {"thresholds": {k: float(f"{v:.4g}") for k, v in th_ret.items()},
                                              **compare(base, reclassify(s7, th_ret), names, "sextiles_retained_only")}
    pos = np.log10(s4.chronic_edi_p95[s4.chronic_edi_p95 > 0])
    edges = np.linspace(pos.min(), pos.max(), 7)[1:-1]
    th_log = dict(zip(SEXTILES, 10 ** edges))
    res["R3b_log_equal_width_bins"] = {"thresholds": {k: float(f"{v:.4g}") for k, v in th_log.items()},
                                       **compare(base, reclassify(s7, th_log), names, "log_equal_width_bins")}

    # 4. Influential analytes removed: the 10 highest P95 values of the master file (R1-C5)
    top10 = s4.nlargest(10, "chronic_edi_p95")
    th_t10 = sextiles(s4.drop(top10.index).chronic_edi_p95)
    res["R4_top10_p95_removed"] = {"analytes_removed": top10.standardized_analyte_name.tolist(),
                                   "thresholds": {k: float(f"{v:.4g}") for k, v in th_t10.items()},
                                   **compare(base, reclassify(s7, th_t10), names, "top10_p95_removed")}

    # 5. Matrix weighting (R2): severity weighted twice as much as exposure, then rebanded into 7 classes
    def weighted(sev, exp, ws=2, we=1):
        if sev not in SEVERITY or exp not in EXPOSURE:
            return "NR"
        score = ws * SEVERITY.index(sev) + we * EXPOSURE.index(exp)
        return CLASSES[min(int(round(score * 6 / (6 * ws + 6 * we))), 6)]
    for label, (ws, we) in (("R5a_severity_double_weight", (2, 1)), ("R5b_exposure_double_weight", (1, 2))):
        alt = pd.Series([weighted(s, e, ws, we) for s, e in zip(s7.anses_severity_category,
                                                                s7.exposure_level_aprime_to_gprime)], index=s7.index)
        res[label] = compare(base, alt, names, label[4:])

    # 6. Inorganic arsenic speciation (R1-C7)
    def as_class(analyte):
        p = float(s4.loc[s4.standardized_analyte_name == analyte, "chronic_edi_p95"].iloc[0])
        e = exposure_level(p, th0)
        return {"p95": round(p, 4), "exposure": e, "class": cls("A", e)}
    res["R6_arsenic"] = {a: as_class(a) for a in ("Inorganic Arsenic (III)", "Inorganic Arsenic (V)", "Total Arsenic")}
    res["R6_arsenic"]["note"] = ("Exposure is additive within each Monte Carlo iteration, so the P95 of "
                                 "As(III)+As(V) is at least the P95 of As(III) and stays in level A′.")

    # 7. Exposure mappings still pending expert confirmation (R1-C4)
    pend_ids = set(s6.loc[s6.matching_status == "pending_confirmation", "substance_id"])
    is_pend = s7.substance_id.isin(pend_ids)
    alt_excl = base.where(~is_pend, "NR")
    us = s7.p95_us_lower_bound_ug_kg_bw_day
    alt_us = base.copy()
    alt_us[is_pend] = [cls(s, exposure_level(u, th0)) if pd.notna(u) else "NR"
                       for s, u in zip(s7.anses_severity_category[is_pend], us[is_pend])]
    res["R7_pending_mappings"] = {
        "pending_in_classified": sorted(names[is_pend & base.isin(CLASSES)]),
        "excluded_as_non_prioritizable": compare(base, alt_excl, names),
        "replaced_by_us_fallback": compare(base, alt_us, names, "pending_mappings_us_fallback"),
    }

    # 8. LLM-derived records removed from hazard identification (R1-C2)
    def opens_without_llm(sources, ids):
        src = [x.strip() for x in str(sources).split(";") if x.strip() and x != "nan"]
        non_record = [x for x in src if "records:" not in x]
        if non_record:
            return True
        ids = [x for x in str(ids).split("|") if x and x != "nan"]
        return any(x.startswith("T4T-") for x in ids)
    ret = hz[hz.status == "retained"].copy()
    gates = {"food_link": ("food_link_sources", "food_link_record_ids"),
             "adverse_effect": ("adverse_effect_sources", "adverse_effect_record_ids"),
             "hazard_value": ("hazard_value_sources", "hazard_value_record_ids"),
             "exposure_value": ("exposure_value_sources", "exposure_value_record_ids")}
    llm_dep = {}
    for g, (sc, ic) in gates.items():
        ok = [opens_without_llm(s, i) for s, i in zip(ret[sc], ret[ic])]
        llm_dep[g] = sorted(ret.loc[[not x for x in ok], "canonical_name"])
    lost = sorted(set().union(*llm_dep.values()))
    adverse_llm_ids = ret.adverse_effect_record_ids.fillna("").str.split("|").explode()
    res["R8_llm_records_removed"] = {
        "substances_losing_a_gate": lost,
        "by_gate": llm_dep,
        "retained_with_any_llm_record_in_gate2": int(ret.adverse_effect_record_ids.fillna("").str.contains("T4L-").sum()),
        "distinct_llm_records_cited_in_gate2": int(adverse_llm_ids.str.startswith("T4L-").sum()),
        **compare(base, base.where(~names.isin(lost), "NR"), names),
    }

    rob = pd.DataFrame({"substance": names, "severity": s7.anses_severity_category,
                        "exposure": s7.exposure_level_aprime_to_gprime, "base_class": base})
    for k, v in SCENARIOS.items():
        rob[k] = v.reindex(rob.index).fillna("excluded")
    sc = list(SCENARIOS)
    rob["n_scenarios_in_top3"] = rob[sc].isin(TOP3).sum(axis=1)
    rob["n_scenarios_same_class"] = rob[sc].eq(rob.base_class, axis=0).sum(axis=1)
    rob = rob[rob.base_class.isin(CLASSES)].copy()
    rob["_order"] = rob.base_class.map(CLASSES.index)
    rob = rob.sort_values(["_order", "substance"]).drop(columns="_order")
    rob.to_csv(OUT / "robustness_by_substance.csv", index=False, encoding="utf-8-sig")
    res["n_scenarios"] = len(sc)
    res["robustness_top3"] = rob[rob.base_class.isin(TOP3)][["substance", "base_class", "n_scenarios_in_top3",
                                                             "n_scenarios_same_class"]].to_dict("records")

    (OUT / "sensitivity_results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in res.items():
        if not isinstance(v, dict):
            continue
        brief = {x: v[x] for x in ("n_compared", "n_changed", "share_changed", "max_steps", "n_not_classifiable",
                                   "very_high_or_high", "entered_top3", "left_top3", "thresholds",
                                   "classes_reproduced", "substances_losing_a_gate", "by_gate",
                                   "retained_with_any_llm_record_in_gate2") if x in v}
        print(k, json.dumps(brief or v, ensure_ascii=False))


if __name__ == "__main__":
    main()
