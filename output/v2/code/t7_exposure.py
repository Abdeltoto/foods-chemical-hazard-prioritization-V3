"""T7 — Exposure: P95 of the estimated daily intake (§8–9 of the integrated methodology).

No Monte Carlo: the distribution is the observed one, person by person.
  Consumption  NHANES/WWEIA 2021–2023, day-1 24-h recall (DR1IFF_L), reliable recalls only (DR1DRSTZ = 1),
               body weight BMXWT (BMX_L), sampling weight WTDRD1.
  Concentration FDA TDS 2018–2022 (data/tds_samples.parquet), mean per TDS food x analyte.
  Link         crosswalk WWEIA food code -> TDS food (trie/Analysis_Code/US DATA/crosswalks, v01).

For person p and substance s:  EDI_p,s = sum_foods C_food,s [mg/kg] x IR_p,food [kg/day] / BW_p [kg]  x 1000
-> µg/kg bw/day (§8: EDI_i = C_i x IR_i / BW ; EDI_total = sum_i EDI_i). P95 = WTDRD1-weighted 95th percentile
over all persons (non-consumers included, EDI = 0).

Non-detects: lower bound (non-detect = 0) is the main scenario. The median TDS detection frequency of the scored
substances is below 1 %, so with a middle bound (LOD/2) the P95 of most pesticides reflects their LODs, not their
occurrence (a pesticide never detected in 5,080 samples would rank above detected ones). Middle bound (elements:
FDA hybrid bound; pesticides: LOD/2) and upper bound (LOD) are reported as sensitivity analyses. Under the lower
bound, a substance never detected has P95 = 0, hence level G′.

Level (§9, no numeric score): G′ if P95 = 0, otherwise A′–F′ with the sextiles S1–S5 of the methodology (365 positive
P95 of the Canadian master file), so that the US estimate (second source) is on the same scale as the Canadian one.
Sensitivity: sextiles of the US P95 of the T5-retained substances, essential nutrients excluded. Thresholds are
relative prioritization cut-offs, not toxicological values.

Outputs: data/exposure_p95.csv, data/exposure_thresholds.csv, reports/t7_exposure_report.json
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ordinal_grid import SEXTILES, exposure_level, sextiles
from paths_v2 import DATA, REPORTS, ROOT
from schema_def import NR

US = ROOT / "trie" / "Analysis_Code" / "US DATA"
NHANES = US / "NHANES_WWEIA_2021-2023"
XWALK = US / "crosswalks" / "crosswalk_wweia_tds_v01.csv"
# Essential nutrients: their intake is nutritional, so they are left out of the sensitivity thresholds
# (decision of 6 Oct. 2026); they keep a P95 and a level, flagged `essential_nutrient`.
ESSENTIAL = {"Magnesium", "Iron", "Zinc", "Manganese", "Copper", "Molybdenum", "Selenium"}


def weighted_quantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    """Smallest x such that the weighted share of persons with value <= x is >= q (inverse weighted ECDF)."""
    o = np.argsort(x, kind="mergesort")
    cw = np.cumsum(w[o]) / w.sum()
    return float(x[o][np.searchsorted(cw, q, side="left")])


def load_consumption() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    iff = pd.read_sas(NHANES / "DR1IFF_L.xpt", format="xport", encoding="latin1")
    bmx = pd.read_sas(NHANES / "BMX_L.xpt", format="xport", encoding="latin1")
    n_all = iff["SEQN"].nunique()
    iff = iff[iff["DR1DRSTZ"] == 1]
    iff = iff[["SEQN", "WTDRD1", "DR1IFDCD", "DR1IGRMS"]].dropna()
    iff = iff[(iff["DR1IGRMS"] > 0) & (iff["WTDRD1"] > 0)]
    iff["SEQN"] = iff["SEQN"].astype(int)
    iff["food_code"] = iff["DR1IFDCD"].astype(int)
    bw = bmx[["SEQN", "BMXWT"]].dropna()
    bw = bw[bw["BMXWT"] > 2].assign(SEQN=lambda x: x["SEQN"].astype(int))
    person = iff.groupby("SEQN", as_index=False)["WTDRD1"].first().merge(bw, on="SEQN")
    iff = iff[iff["SEQN"].isin(person["SEQN"])]
    xw = pd.read_csv(XWALK)[["wweia_food_code", "tds_food_no", "match_method"]].dropna(subset=["tds_food_no"])
    xw = xw.assign(food_code=xw["wweia_food_code"].astype(int), tds_food_no=xw["tds_food_no"].astype(int))
    rec = iff.merge(xw[["food_code", "tds_food_no", "match_method"]], on="food_code", how="left")
    meta = {"nhanes_day1_persons": int(n_all), "persons_reliable_recall_with_bw": int(len(person)),
            "grams_mapped_share": round(float(rec.loc[rec["tds_food_no"].notna(), "DR1IGRMS"].sum() / rec["DR1IGRMS"].sum()), 4),
            "grams_share_by_match_method": (rec.groupby("match_method")["DR1IGRMS"].sum() / rec["DR1IGRMS"].sum()).round(4).to_dict()}
    rec = rec.dropna(subset=["tds_food_no"])
    return rec, person, meta


def main() -> None:
    rec, person, meta = load_consumption()
    tds = pd.read_parquet(DATA / "tds_samples.parquet", columns=["tds_food_no", "analyte", "conc_lb", "conc_mb", "conc_ub", "detected"])
    amap = pd.read_csv(DATA / "tds_analyte_map.csv", encoding="utf-8-sig")
    amap = amap[amap["substance_id"] != NR]
    tds = tds[tds["analyte"].isin(amap["analyte"])]
    detected = tds.groupby("analyte")["detected"].agg(["sum", "size"])
    conc = tds.groupby(["tds_food_no", "analyte"])[["conc_lb", "conc_mb", "conc_ub"]].mean()

    # person x TDS-food intake matrix, kg/day
    g = rec.assign(kg=rec["DR1IGRMS"] / 1000).groupby(["SEQN", "tds_food_no"])["kg"].sum().unstack(fill_value=0.0)
    g = g.reindex(person["SEQN"], fill_value=0.0)
    bw = person.set_index("SEQN").loc[g.index, "BMXWT"].to_numpy()
    w = person.set_index("SEQN").loc[g.index, "WTDRD1"].to_numpy()

    rows = []
    for bound in ("conc_lb", "conc_mb", "conc_ub"):
        c = conc[bound].unstack(fill_value=0.0)          # TDS food x analyte, mg/kg
        foods = sorted(set(g.columns) & set(c.index))
        edi = g[foods].to_numpy() @ c.loc[foods].to_numpy() / bw[:, None] * 1000.0   # µg/kg bw/day
        for j, a in enumerate(c.columns):
            x = edi[:, j]
            rows.append({"analyte": a, "bound": bound, "p95": weighted_quantile(x, w, 0.95),
                         "p50": weighted_quantile(x, w, 0.50), "mean": float(np.average(x, weights=w)),
                         "n_tds_foods_with_conc": int((c[a] > 0).sum())})
    res = pd.DataFrame(rows).pivot(index="analyte", columns="bound")
    res.columns = [f"{m}_{b.replace('conc_', '')}" for m, b in res.columns]
    res = res.reset_index().merge(amap[["analyte", "substance_id", "canonical_name"]], on="analyte")
    res["tds_samples"] = res["analyte"].map(detected["size"])
    res["tds_detected"] = res["analyte"].map(detected["sum"]).astype(int)
    res["edi_p95_ug_kg_bw_d"] = res["p95_lb"]
    res["detection_frequency"] = res["tds_detected"] / res["tds_samples"]

    hz = pd.read_csv(DATA / "hazard_identification.csv", encoding="utf-8-sig")[["substance_id", "status"]]
    res = res.merge(hz.rename(columns={"status": "t5_status"}), on="substance_id", how="left")

    # A′–G′ with the §9 sextiles (main, same scale as the Canadian master file); sextiles of the US P95 themselves
    # are reported as a sensitivity analysis
    def thresholds(col: str, sel: pd.Series, label: str) -> dict:
        x = res.loc[sel & (res[col] > 0), col]
        return {"set": label, "p95_column": col, "n_positive": int(len(x)), **sextiles(x)}

    res["essential_nutrient"] = res["canonical_name"].isin(ESSENTIAL)
    retained = (res["t5_status"] == "retained") & ~res["essential_nutrient"]
    th_rows = [{"set": "methodology_document (master file, 365 positive P95)", "p95_column": NR, "n_positive": 365, **SEXTILES}]
    for b in ("lb", "mb", "ub"):
        res[f"exposure_level_{b}"] = [exposure_level(p) for p in res[f"p95_{b}"]]
        th = thresholds(f"p95_{b}", retained, f"US_T5_retained_{b} (sensitivity)")
        th_rows.append(th)
        res[f"exposure_level_{b}_us_sextiles"] = [exposure_level(p, th) for p in res[f"p95_{b}"]]
    res["exposure_level"] = res["exposure_level_lb"]
    res["source"] = "NHANES_2021_23_day1_x_FDA_TDS_2018_22"

    # second source: P95 EDIs published in the corpus (validated T4 records)
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    ev = ev[(ev["validation_status"] == "valid") & (ev["variable"] == "EDI") & (ev["statistic"] == "P95")]
    sec = ev[["record_id", "doc_id", "page", "chemical_canonical", "population_raw", "value_harmonized", "unit_harmonized"]]

    cols = ["substance_id", "canonical_name", "analyte", "t5_status", "essential_nutrient", "edi_p95_ug_kg_bw_d", "exposure_level",
            "exposure_level_mb", "exposure_level_ub", "exposure_level_lb_us_sextiles", "p95_lb", "p95_mb", "p95_ub",
            "p50_lb", "mean_lb", "tds_detected", "tds_samples", "detection_frequency", "n_tds_foods_with_conc_lb", "source"]
    out = res[cols].sort_values("edi_p95_ug_kg_bw_d", ascending=False)
    out.to_csv(DATA / "exposure_p95.csv", index=False, encoding="utf-8-sig")
    sec.to_csv(DATA / "exposure_p95_published.csv", index=False, encoding="utf-8-sig")
    th = pd.DataFrame(th_rows)
    for k in SEXTILES:
        th[f"{k}_ratio_to_doc"] = th[k] / SEXTILES[k]
    th.to_csv(DATA / "exposure_thresholds.csv", index=False, encoding="utf-8-sig")
    ret = out[out["t5_status"] == "retained"]
    rep = {**meta, "tds_substances": len(out), "tds_substances_retained_by_t5": len(ret),
           "retained_p95_lb_zero": int((ret["edi_p95_ug_kg_bw_d"] == 0).sum()),
           "retained_median_detection_frequency": round(float(ret["detection_frequency"].median()), 5),
           "thresholds": th.to_dict("records"),
           "level_distribution_retained": ret["exposure_level"].value_counts().sort_index().to_dict(),
           "level_agreement_lb_vs_mb": round(float((ret["exposure_level"] == ret["exposure_level_mb"]).mean()), 3),
           "level_agreement_lb_vs_ub": round(float((ret["exposure_level"] == ret["exposure_level_ub"]).mean()), 3),
           "level_agreement_doc_vs_us_sextiles": round(float((ret["exposure_level"] == ret["exposure_level_lb_us_sextiles"]).mean()), 3),
           "published_p95_edi_records": len(sec)}
    (REPORTS / "t7_exposure_report.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    print(json.dumps(rep, indent=2, default=str))


if __name__ == "__main__":
    main()
