# -*- coding: utf-8 -*-
"""Build supplementary Table S7 — hazard prioritization results (T8)."""
from __future__ import annotations

import json

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import DATA, V2

SUBMIT = V2 / "tables_a_soumettre"
PRIORITY = DATA / "priority_final.csv"
CONF_AXES = DATA / "confidence_axes.csv"
REPORT = V2 / "reports" / "t8_priority_report.json"
XLSX_HUMAN = V2 / "final_prioritization.xlsx"


def _style_helpers():
    header_fill = PatternFill("solid", fgColor="1B4F72")
    header_font = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
    thin = Border(*[Side(style="thin", color="BFBFBF")] * 4)
    title = (
        "Table S7. Chemical hazard prioritization results, including severity categories, "
        "exposure levels, priority classes, and proposed evidence confidence."
    )
    return header_fill, header_font, thin, title


HEADER_FILL, HEADER_FONT, THIN, TITLE = _style_helpers()


def style_header(ws):
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = THIN
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        maxlen = max(len(str(c.value or "")) for c in col[: min(len(col), 80)])
        ws.column_dimensions[letter].width = min(max(maxlen + 2, 12), 48)


def _excel_safe(v):
    if isinstance(v, str):
        return "".join(ch for ch in v if ord(ch) >= 32 or ch in "\n\t")
    return v


def write_df(wb: Workbook, name: str, df: pd.DataFrame) -> None:
    ws = wb.create_sheet(name[:31])
    for r in dataframe_to_rows(df, index=False, header=True):
        ws.append([_excel_safe(x) for x in r])
    style_header(ws)


def load_merged() -> pd.DataFrame:
    p = pd.read_csv(PRIORITY, encoding="utf-8-sig")
    ax = pd.read_csv(CONF_AXES, encoding="utf-8-sig")
    ax = ax.rename(
        columns={
            "reliability_severity": "proposed_reliability_severity_basis",
            "reliability_severity_reason": "proposed_reliability_severity_justification",
            "reliability_exposure": "proposed_reliability_exposure_basis",
            "reliability_exposure_reason": "proposed_reliability_exposure_justification",
            "reliability": "proposed_reliability_combined",
            "relevance_severity": "proposed_relevance_severity_basis",
            "relevance_severity_reason": "proposed_relevance_severity_justification",
            "relevance_exposure": "proposed_relevance_exposure_basis",
            "relevance_exposure_reason": "proposed_relevance_exposure_justification",
            "consistency_severity": "proposed_consistency_severity_basis",
            "consistency_severity_reason": "proposed_consistency_severity_justification",
            "consistency_exposure": "proposed_consistency_exposure_basis",
            "consistency_exposure_reason": "proposed_consistency_exposure_justification",
            "n_toxicology_lines": "n_toxicology_evidence_lines",
        }
    )
    drop = [c for c in ax.columns if c in p.columns and c != "substance_id"]
    ax = ax.drop(columns=drop, errors="ignore")
    out = p.merge(ax, on="substance_id", how="left", suffixes=("", "_axes"))
    return out


def submission_view(df: pd.DataFrame) -> pd.DataFrame:
    rename = {
        "substance_id": "substance_id",
        "canonical_name": "substance_canonical_name",
        "family": "substance_family",
        "severity_category": "anses_severity_category",
        "exposure_level": "exposure_level_aprime_to_gprime",
        "priority_class": "priority_class",
        "priority_abbr": "priority_class_abbreviation",
        "edi_p95_ug_kg_bw_d": "p95_edi_ug_kg_bw_day",
        "exposure_source": "exposure_data_source",
        "p95_canada": "p95_canada_ug_kg_bw_day",
        "p95_us_lb": "p95_us_lower_bound_ug_kg_bw_day",
        "exposure_level_gap_canada_us": "exposure_level_gap_canada_vs_us",
        "confidence_proposed": "proposed_confidence_overall",
        "reliability_proposed": "proposed_confidence_reliability",
        "relevance_proposed": "proposed_confidence_relevance",
        "consistency_proposed": "proposed_confidence_consistency",
        "reliability": "expert_confidence_reliability",
        "relevance": "expert_confidence_relevance",
        "consistency": "expert_confidence_consistency",
        "confidence": "expert_confidence_overall",
        "confidence_status": "confidence_validation_status",
        "confidence_comment": "expert_confidence_comment",
        "assessed_by": "confidence_assessed_by",
        "assessed_at": "confidence_assessed_at",
        "interpretation": "priority_interpretation",
        "interpretation_if_proposal_accepted": "interpretation_if_confidence_proposal_accepted",
        "not_prioritizable_reason": "non_prioritizable_reason",
        "severity_status": "severity_validation_status",
        "top_food": "main_food_contributor_canada",
        "ca_analyte": "canadian_master_analyte_name",
    }
    cols = [c for c in rename if c in df.columns]
    out = df[cols].rename(columns={k: rename[k] for k in cols})
    extra = [c for c in df.columns if c not in cols and not c.endswith("_axes")]
    keep_extra = [
        "proposed_reliability_severity_justification",
        "proposed_reliability_exposure_justification",
        "proposed_relevance_severity_justification",
        "proposed_relevance_exposure_justification",
        "proposed_consistency_severity_justification",
        "proposed_consistency_exposure_justification",
        "n_toxicology_evidence_lines",
        "validator_comment",
        "decision",
        "proposed_category",
    ]
    for c in keep_extra:
        if c in df.columns and c not in out.columns:
            out[c] = df[c]
    return out.sort_values(
        ["priority_class_abbreviation", "substance_canonical_name"],
        ascending=[True, True],
        kind="stable",
    )


def crosstab_long(rep: dict) -> pd.DataFrame:
    ct = rep.get("crosstab_severity_x_exposure", {})
    rows = []
    for sev, exps in ct.items():
        for exp, n in exps.items():
            rows.append({"anses_severity_category": sev, "exposure_level": exp, "n_substances": n})
    return pd.DataFrame(rows)


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    merged = load_merged()
    view = submission_view(merged)
    classified = view[view["priority_class"] != "non priorisable"].copy()
    np_rows = view[view["priority_class"] == "non priorisable"].copy()

    csv_all = SUBMIT / "Table_S7_hazard_prioritization_all_retained.csv"
    csv_class = SUBMIT / "Table_S7_hazard_prioritization_classified.csv"
    view.to_csv(csv_all, index=False, encoding="utf-8-sig")
    classified.to_csv(csv_class, index=False, encoding="utf-8-sig")

    rep = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {}
    xlsx = SUBMIT / "Table_S7_chemical_hazard_prioritization.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    for row in (
        ("title", TITLE),
        ("primary_sheet", "S7_classified — 179 hazards with severity × exposure matrix class"),
        ("n_t5_retained", rep.get("retained_t5", len(view))),
        ("n_classified", len(classified)),
        ("n_non_prioritizable_among_retained", len(np_rows)),
        ("pipeline_output", PRIORITY.name),
        ("confidence_detail", CONF_AXES.name),
        (
            "notes",
            "Priority from ordinal 7×7 matrix (TE–TF). Confidence proposed by rules (T8); expert validation pending. "
            "P95 unit: µg/kg bw/day.",
        ),
    ):
        ws0.append(list(row))
    ws0[1][0].font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S7_classified", classified)
    write_df(wb, "S7_all_retained", view)
    if len(np_rows):
        write_df(wb, "S7_non_prioritizable", np_rows)
    ct = crosstab_long(rep)
    if len(ct):
        write_df(wb, "S7_matrix_crosstab", ct)

    wb.save(xlsx)

    readme = SUBMIT / "README_Table_S7.txt"
    readme.write_text(
        f"{TITLE}\n\n"
        "=== Fichier à joindre ===\n"
        f"  {xlsx.name}\n"
        f"    - S7_classified ({len(classified)}) : résultats priorisation (matrice 7×7)\n"
        f"    - S7_all_retained ({len(view)}) : 186 substances retenues en T5\n"
        f"    - S7_non_prioritizable ({len(np_rows)}) : non priorisables (sévérité non validée ou sans exposition)\n"
        "    - S7_matrix_crosstab : effectifs gravité × exposition\n\n"
        "=== Exports CSV ===\n"
        f"  {csv_class.name}\n"
        f"  {csv_all.name}\n\n"
        "=== Sources fusionnées ===\n"
        f"  1. {PRIORITY} — sortie T8 (sévérité T6 + exposition T7 + confiance)\n"
        f"     Script : output/v2/code/t8_priority.py\n"
        f"  2. {CONF_AXES} — justification détaillée des axes Reliability / Relevance / Consistency\n"
        f"     Script : output/v2/code/t8_confidence_axes.py (propositions via t8_confidence.py)\n"
        f"  3. Rapport : {REPORT}\n\n"
        "=== Fichier lié (format lisible, français) ===\n"
        f"  {XLSX_HUMAN} (feuille Priorisation_finale, 186 lignes)\n\n"
        "=== Hors périmètre Table S7 ===\n"
        "  - priority_final_v1.0tables.csv : version pilote antérieure\n"
        "  - confidence_assessment.csv : jugements expert confiance (pas encore rempli)\n\n"
        "Regénération :\n"
        "  python output/v2/code/build_table_s7_prioritization.py\n",
        encoding="utf-8",
    )

    print(f"Wrote {xlsx} ({len(classified)} classified / {len(view)} retained)")
    print(f"Wrote {csv_class}")


if __name__ == "__main__":
    main()