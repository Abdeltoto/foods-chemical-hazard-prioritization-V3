"""Main ranking without essential nutrients (R1-C6): Tables 3a, 3b and 4 values, Figure 6 and Figure S3.

Exposure levels are recomputed with the sextile thresholds of the Canadian master file without the essential
analytes (same thresholds as scenario R1_nutrients_excluded of sensitivity_analyses.py). Overall confidence uses
the revised rule of Section 2.10: a Low toxicological consistency lowers the proposed level by one step.

Outputs (Article1/revision/out/): main_ranking_no_nutrients.csv, table4_confidence_by_class.csv,
Figure_6_matrix_7x7_no_nutrients.png, Figure_S3_priority_by_family_no_nutrients.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "output" / "v2" / "code"))
import make_figures_v2 as mf  # noqa: E402
from ordinal_grid import EXPOSURE, MATRIX, PRIORITY, PRIORITY_ABBR, SEVERITY, exposure_level, sextiles  # noqa: E402
from sensitivity_analyses import ESSENTIAL_ANALYTES, ESSENTIAL_SUBSTANCES, load  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
DATA = ROOT / "output" / "v2" / "data"
CLASSES = list(PRIORITY_ABBR.values())
ABBR_TO_CLASS = {a: p for p, a in PRIORITY_ABBR.items()}
CONF = ["High", "Moderate", "Low", "Indeterminate"]


def revised_confidence(proposed: str, tox_consistency: str) -> str:
    if tox_consistency == "Low":
        return {"High": "Moderate", "Moderate": "Low"}.get(proposed, proposed)
    return proposed


def main() -> None:
    s4 = load()[0]
    th = sextiles(s4[~s4.standardized_analyte_name.isin(ESSENTIAL_ANALYTES)].chronic_edi_p95)

    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig", keep_default_na=False)
    ax = pd.read_csv(DATA / "confidence_axes.csv", encoding="utf-8-sig", keep_default_na=False).set_index("substance_id")
    cl = p[p.priority_abbr != "NP"].copy()
    cl["confidence_revised"] = [revised_confidence(ax.at[s, "confidence_proposed"], ax.at[s, "consistency_severity"])
                                for s in cl.substance_id]
    nut = cl.canonical_name.isin(ESSENTIAL_SUBSTANCES)
    v = pd.to_numeric(cl.edi_p95_ug_kg_bw_d, errors="coerce")
    cl["exposure_level_no_nutrients"] = [exposure_level(x, th) if not n else e
                                         for x, e, n in zip(v, cl.exposure_level, nut)]
    cl["priority_abbr_no_nutrients"] = [
        "nutrient" if n else MATRIX[SEVERITY.index(s)][EXPOSURE.index(e)]
        for s, e, n in zip(cl.severity_category, cl.exposure_level_no_nutrients, nut)]
    cl.to_csv(OUT / "main_ranking_no_nutrients.csv", index=False, encoding="utf-8-sig")

    main_ = cl[~nut]
    t4 = pd.crosstab(main_.priority_abbr_no_nutrients, main_.confidence_revised).reindex(
        index=CLASSES, columns=CONF, fill_value=0)
    t4.loc["Essential nutrients"] = cl[nut].confidence_revised.value_counts().reindex(CONF, fill_value=0)
    t4["Total"] = t4.sum(axis=1)
    t4.loc["Total"] = t4.sum()
    t4.to_csv(OUT / "table4_confidence_by_class.csv", encoding="utf-8-sig")
    print("thresholds", {k: float(f"{x:.4g}") for k, x in th.items()})
    print(t4)

    # Figures: feed make_figures_v2 a priority file restricted to the main ranking
    fig_data = OUT / "_fig_data"
    fig_data.mkdir(exist_ok=True)
    f = p[~p.canonical_name.isin(ESSENTIAL_SUBSTANCES)].copy()
    m = cl.set_index("substance_id")
    hit = f.substance_id.isin(m.index)
    f.loc[hit, "exposure_level"] = f.loc[hit, "substance_id"].map(m.exposure_level_no_nutrients)
    f.loc[hit, "priority_abbr"] = f.loc[hit, "substance_id"].map(m.priority_abbr_no_nutrients)
    f.loc[hit, "priority_class"] = f.loc[hit, "priority_abbr"].map(ABBR_TO_CLASS)
    f.to_csv(fig_data / "priority_final.csv", index=False, encoding="utf-8-sig")
    mf.DATA, mf.FIG = fig_data, OUT
    mf.fig6()
    mf.fig7()
    (OUT / "Figure_6_matrix_7x7.png").replace(OUT / "Figure_6_matrix_7x7_no_nutrients.png")
    (OUT / "Figure_7_priority_by_family.png").replace(OUT / "Figure_S3_priority_by_family_no_nutrients.png")


if __name__ == "__main__":
    main()
