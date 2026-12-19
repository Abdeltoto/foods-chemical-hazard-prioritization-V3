"""T7 acceptance — independent recalculation of the P95 EDI for 3 substances (target: within ±1 %).

Different code path from t7_exposure.py:
  - concentrations of lead and cadmium are read from the raw FDA CSV (not from the tds_samples cache);
    chlorpyrifos from the cache rows, re-aggregated here;
  - EDI computed by joining each food record to its concentration and summing per person (no matrix product);
  - weighted percentile computed with pandas on the persons sorted by EDI (cumulative weight share >= 0.95).
"""
from __future__ import annotations

import json

import pandas as pd

from paths_v2 import DATA, REPORTS, ROOT

US = ROOT / "trie" / "Analysis_Code" / "US DATA"
CHECK = {"Lead": "Lead", "Cadmium": "Cadmium", "Chlorpyrifos": "Chlorpyrifos"}


def conc_lb(analyte: str) -> pd.Series:
    if analyte in ("Lead", "Cadmium"):
        e = pd.read_csv(US / "FDA_TDS" / "downloads" / "TDS_Elements_Report2018_2022.csv")
        e = e[e["display_analyte"].str.strip() == analyte]
        factor = e["units"].str.lower().map({"ppb": 0.001, "ppm": 1.0})
        return (e["lower_bound"] * factor).groupby(e["tds_food_no"].astype(int)).mean()
    t = pd.read_parquet(DATA / "tds_samples.parquet", filters=[("analyte", "=", analyte)])
    return t["conc_lb"].groupby(t["tds_food_no"].astype(int)).mean()


def main() -> None:
    iff = pd.read_sas(US / "NHANES_WWEIA_2021-2023" / "DR1IFF_L.xpt", format="xport", encoding="latin1")
    bmx = pd.read_sas(US / "NHANES_WWEIA_2021-2023" / "BMX_L.xpt", format="xport", encoding="latin1")
    iff = iff.query("DR1DRSTZ == 1 and DR1IGRMS > 0 and WTDRD1 > 0").dropna(subset=["DR1IFDCD", "DR1IGRMS"])
    bmx = bmx.query("BMXWT > 2")
    people = iff.groupby("SEQN")["WTDRD1"].first().to_frame().join(bmx.set_index("SEQN")["BMXWT"], how="inner")
    xw = pd.read_csv(US / "crosswalks" / "crosswalk_wweia_tds_v01.csv").dropna(subset=["tds_food_no"])
    food_to_tds = dict(zip(xw["wweia_food_code"].astype(int), xw["tds_food_no"].astype(int)))
    iff = iff[iff["SEQN"].isin(people.index)].copy()
    iff["tds"] = iff["DR1IFDCD"].astype(int).map(food_to_tds)
    ref = pd.read_csv(DATA / "exposure_p95.csv", encoding="utf-8-sig").set_index("canonical_name")
    out = []
    for name, analyte in CHECK.items():
        c = conc_lb(analyte)
        ug = iff["DR1IGRMS"] / 1000 * iff["tds"].map(c).fillna(0) * 1000          # µg/day per food record
        per = ug.groupby(iff["SEQN"]).sum().reindex(people.index, fill_value=0) / people["BMXWT"]
        df = pd.DataFrame({"edi": per, "w": people["WTDRD1"]}).sort_values("edi", kind="mergesort")
        share = df["w"].cumsum() / df["w"].sum()
        p95 = float(df.loc[share >= 0.95, "edi"].iloc[0])
        main = float(ref.loc[name, "edi_p95_ug_kg_bw_d"])
        out.append({"substance": name, "p95_check": p95, "p95_t7": main,
                    "rel_diff": abs(p95 - main) / main if main else float("nan"),
                    "within_1pct": abs(p95 - main) <= 0.01 * main})
    rep = {"criterion": "independent recalculation within ±1 %", "results": out, "passed": all(r["within_1pct"] for r in out)}
    (REPORTS / "t7_acceptance_check.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
