"""T5/T7 — One-time cache of FDA Total Diet Study sample results (FY2018–FY2022).

Sources (official FDA TDSi exports, under trie/Analysis_Code/US DATA/FDA_TDS/downloads/):
  TDS_Elements_Report2018_2022.csv            elements, lower / upper / hybrid bounds given by FDA
  TDS_Pesticides_Report_ByYear2018_2022.xlsx  pesticides, one sheet per fiscal year

Output data/tds_samples.parquet, one row per sample x analyte, with concentrations in mg/kg:
  conc_lb   lower bound   (non-detect = 0)
  conc_mb   middle bound  (elements: FDA hybrid bound; pesticides: non-detect = LOD/2)
  conc_ub   upper bound   (elements: FDA upper bound; pesticides: non-detect = LOD)
  detected  True when FDA reports the analyte as detected (Detect or Trace)
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from paths_v2 import DATA, REPORTS, ROOT

TDS_DIR = ROOT / "trie" / "Analysis_Code" / "US DATA" / "FDA_TDS" / "downloads"
OUT = DATA / "tds_samples.parquet"
TO_MGKG = {"ppm": 1.0, "mg/kg": 1.0, "ppb": 1e-3, "ug/kg": 1e-3, "µg/kg": 1e-3}


def _factor(units: pd.Series) -> pd.Series:
    return units.astype(str).str.strip().str.lower().map(TO_MGKG)


def elements() -> pd.DataFrame:
    e = pd.read_csv(TDS_DIR / "TDS_Elements_Report2018_2022.csv")
    f = _factor(e["units"])
    trace = e["trace"].astype(str).str.strip().str.lower()
    return pd.DataFrame({
        "source": "TDS_elements", "fiscal_year": e["fiscal_year"], "collection": e["collection"],
        "region": e["region"], "tds_food_no": e["tds_food_no"], "tds_food_name": e["tds_food_name"],
        "tds_food_category": e["tds_food_category"], "analyte": e["display_analyte"].astype(str).str.strip(),
        "units": e["units"], "lod_mgkg": e["reporting_limit"] * f, "trace": e["trace"],
        "conc_lb": e["lower_bound"] * f, "conc_mb": e["hybrid_bound"] * f, "conc_ub": e["upper_bound"] * f,
        "detected": trace.isin(["detect", "trace"]),
    })


def pesticides() -> pd.DataFrame:
    cols = ["fiscal_year", "collection", "region", "tds_food_no", "tds_food_desc", "tds_food_category",
            "analyte", "concentration", "units", "lod", "trace"]
    frames = []
    for sheet, d in pd.read_excel(TDS_DIR / "TDS_Pesticides_Report_ByYear2018_2022.xlsx", sheet_name=None,
                                  usecols=cols, engine="openpyxl").items():
        print("  pesticide sheet", sheet, len(d), flush=True)
        frames.append(d)
    p = pd.concat(frames, ignore_index=True)
    f = _factor(p["units"])
    conc = pd.to_numeric(p["concentration"], errors="coerce").fillna(0.0)
    lod = pd.to_numeric(p["lod"], errors="coerce").fillna(0.0)
    trace = p["trace"].astype(str).str.strip().str.lower()
    det = trace.isin(["detect", "trace"]) & (conc > 0)
    return pd.DataFrame({
        "source": "TDS_pesticides", "fiscal_year": p["fiscal_year"], "collection": p["collection"],
        "region": p["region"], "tds_food_no": p["tds_food_no"], "tds_food_name": p["tds_food_desc"],
        "tds_food_category": p["tds_food_category"], "analyte": p["analyte"].astype(str).str.strip(),
        "units": p["units"], "lod_mgkg": lod * f, "trace": p["trace"],
        "conc_lb": np.where(det, conc, 0.0) * f, "conc_mb": np.where(det, conc, lod / 2) * f,
        "conc_ub": np.where(det, conc, lod) * f, "detected": det,
    })


def main() -> None:
    t0 = time.time()
    e = elements()
    print("elements", len(e), flush=True)
    p = pesticides()
    df = pd.concat([e, p], ignore_index=True)
    df["tds_food_no"] = pd.to_numeric(df["tds_food_no"], errors="coerce").astype("Int64")
    for c in ("units", "trace", "region", "tds_food_name", "tds_food_category"):
        df[c] = df[c].astype(str)
    bad_units = int(df["conc_mb"].isna().sum())
    df.to_parquet(OUT, index=False)
    rep = {"rows": len(df), "by_source": df["source"].value_counts().to_dict(),
           "trace_values": df["trace"].value_counts().to_dict(), "rows_unknown_unit": bad_units,
           "analytes": int(df["analyte"].nunique()),
           "analytes_detected_at_least_once": int(df.loc[df["detected"], "analyte"].nunique()),
           "tds_foods": int(df["tds_food_no"].nunique()), "seconds": round(time.time() - t0)}
    (REPORTS / "tds_cache_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
