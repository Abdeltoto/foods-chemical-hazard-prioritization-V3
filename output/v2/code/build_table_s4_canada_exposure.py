# -*- coding: utf-8 -*-
"""Build supplementary Table S4 — Canadian chronic dietary exposure estimates."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import DATA, V2
from schema_def import NR

SUBMIT = V2 / "tables_a_soumettre"
MASTER = V2 / "validation" / "retours" / "Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx"
MAPPED = DATA / "exposure_p95_canada.csv"
UNMAPPED = DATA / "master_unmapped_analytes.csv"
SUBSTANCES = DATA / "substances.csv"
UNIT = "µg/kg body weight/day"

HEADER_FILL = PatternFill("solid", fgColor="1B4F72")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
THIN = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TITLE = "Table S4. Canadian chronic dietary exposure estimates for chemical analytes."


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
        maxlen = max(len(str(c.value or "")) for c in col[: min(len(col), 100)])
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


def load_master_exposure() -> pd.DataFrame:
    raw = pd.read_excel(MASTER, sheet_name="Priorisation_finale")
    raw = raw.loc[:, [c for c in raw.columns if not str(c).startswith("Unnamed")]]
    raw = raw.rename(
        columns={
            "Analyte standardisé": "standardized_analyte_name",
            "Analyte original retenu": "original_analyte_name_retained",
            "Source MC retenue": "monte_carlo_data_source_retained",
            "Origine retenue": "food_supply_origin_retained",
            "EDI moyenne": "chronic_edi_mean",
            "EDI P50": "chronic_edi_p50",
            "EDI P90": "chronic_edi_p90",
            "EDI P95": "chronic_edi_p95",
            "EDI P99": "chronic_edi_p99",
            "Niveau Exposition A′–G′": "exposure_level_aprime_to_gprime",
            "Méthode exposition": "exposure_estimation_method",
            "Solidité / Confiance": "exposure_estimate_confidence",
            "Contributeur #1 (TDS)": "top_contributing_food_1",
            "Contribution #1 (%)": "top_contributing_food_1_pct",
            "Contributeur #2 (TDS)": "top_contributing_food_2",
            "Contribution #2 (%)": "top_contributing_food_2_pct",
            "Contributeur #3 (TDS)": "top_contributing_food_3",
            "Contribution #3 (%)": "top_contributing_food_3_pct",
            "Nb estimations MC disponibles": "n_monte_carlo_estimates_available",
            "Sources MC disponibles": "monte_carlo_sources_available",
            "Commentaire": "comment",
            "Règles exposition A′–G′": "exposure_level_rules",
            "Seuil P95 EDI": "p95_edi_threshold_reference",
        }
    )
    raw = raw[raw["standardized_analyte_name"].notna()].copy()
    for c in ("chronic_edi_mean", "chronic_edi_p50", "chronic_edi_p90", "chronic_edi_p95", "chronic_edi_p99"):
        raw[c] = pd.to_numeric(raw[c], errors="coerce")
    raw["exposure_unit"] = UNIT
    raw["population"] = "Adults ≥ 19 years (Canadian chronic dietary exposure model)"
    return raw


def enrich_mapping(master: pd.DataFrame) -> pd.DataFrame:
    mapping = pd.read_csv(MAPPED, encoding="utf-8-sig")
    mapping = mapping.rename(columns={"analyte": "standardized_analyte_name", "p95": "p95_from_pipeline_recheck"})
    keep_map = [
        "standardized_analyte_name",
        "substance_id",
        "canonical_name",
        "matched_as",
        "aggregate",
        "scope",
        "identity_note",
        "mapping_validation",
        "mapping_note",
        "mapping_validated_by",
        "level_recomputed",
        "mc_source",
        "origin",
        "top_food",
        "top_food_pct",
    ]
    mapping = mapping[keep_map]
    out = master.merge(mapping, on="standardized_analyte_name", how="left", suffixes=("", "_pipe"))
    subs = pd.read_csv(SUBSTANCES, encoding="utf-8-sig", usecols=["substance_id", "cas", "family"])
    subs = subs.rename(columns={"cas": "cas_registry_number", "family": "substance_family"})
    out = out.merge(subs, on="substance_id", how="left")
    out = out.rename(
        columns={
            "canonical_name": "dictionary_substance_name",
            "matched_as": "dictionary_match_string",
            "top_food": "top_contributing_food_retained",
            "top_food_pct": "top_contributing_food_retained_pct",
            "mc_source": "monte_carlo_source_pipeline",
            "origin": "food_origin_pipeline",
        }
    )
    out["linked_to_t3_dictionary"] = out["substance_id"].fillna(NR).ne(NR) & out["substance_id"].notna()
    return out


def submission_order(df: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "standardized_analyte_name",
        "original_analyte_name_retained",
        "population",
        "exposure_unit",
        "chronic_edi_mean",
        "chronic_edi_p50",
        "chronic_edi_p90",
        "chronic_edi_p95",
        "chronic_edi_p99",
        "exposure_level_aprime_to_gprime",
        "level_recomputed",
        "exposure_estimation_method",
        "exposure_estimate_confidence",
        "monte_carlo_data_source_retained",
        "food_supply_origin_retained",
        "top_contributing_food_1",
        "top_contributing_food_1_pct",
        "top_contributing_food_2",
        "top_contributing_food_2_pct",
        "top_contributing_food_3",
        "top_contributing_food_3_pct",
        "n_monte_carlo_estimates_available",
        "monte_carlo_sources_available",
        "linked_to_t3_dictionary",
        "substance_id",
        "dictionary_substance_name",
        "cas_registry_number",
        "substance_family",
        "dictionary_match_string",
        "aggregate",
        "scope",
        "mapping_validation",
        "mapping_note",
        "mapping_validated_by",
        "identity_note",
        "comment",
        "exposure_level_rules",
        "p95_edi_threshold_reference",
    ]
    cols = [c for c in cols if c in df.columns]
    extra = [c for c in df.columns if c not in cols]
    return df[cols + extra].sort_values(
        ["linked_to_t3_dictionary", "chronic_edi_p95"],
        ascending=[False, False],
        kind="stable",
    ).reset_index(drop=True)


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    master = load_master_exposure()
    full = submission_order(enrich_mapping(master))
    mapped = full[full["linked_to_t3_dictionary"]].copy()
    unmapped = pd.read_csv(UNMAPPED, encoding="utf-8-sig") if UNMAPPED.exists() else pd.DataFrame()

    csv_all = SUBMIT / "Table_S4_canadian_chronic_dietary_exposure.csv"
    csv_mapped = SUBMIT / "Table_S4_canadian_exposure_dictionary_mapped.csv"
    full.to_csv(csv_all, index=False, encoding="utf-8-sig")
    mapped.to_csv(csv_mapped, index=False, encoding="utf-8-sig")

    xlsx_path = SUBMIT / "Table_S4_canadian_chronic_dietary_exposure.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    for row in (
        ("title", TITLE),
        ("unit", UNIT),
        ("population", "Adults ≥ 19 years; P95 of estimated daily intake (EDI) from Canadian master file"),
        ("primary_sheet", "S4_all_analytes — one row per analyte in the master file (428)"),
        ("master_source", str(MASTER.relative_to(V2.parent.parent))),
        ("pipeline_derivative", MAPPED.name),
        ("n_analytes", len(full)),
        ("n_linked_to_dictionary", len(mapped)),
        ("n_unmapped", len(unmapped)),
        ("n_positive_p95", int((full["chronic_edi_p95"] > 0).sum())),
        (
            "notes",
            "Exposure levels A′–G′ are relative prioritization classes from the master file sextiles, not toxicological limits. "
            "US NHANES×FDA TDS estimates are in exposure_p95.csv / exposure_final.csv (Table not S4).",
        ),
    ):
        ws0.append(list(row))
    ws0[1][0].font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S4_all_analytes", full)
    write_df(wb, "S4_dictionary_mapped", mapped)
    if len(unmapped):
        write_df(wb, "S4_unmapped_analytes", unmapped)
    wb.save(xlsx_path)

    readme = SUBMIT / "README_Table_S4.txt"
    readme.write_text(
        f"{TITLE}\n\n"
        "=== Fichier à joindre ===\n"
        f"  {xlsx_path.name}\n"
        f"    - S4_all_analytes ({len(full)} lignes) : estimations chroniques complètes\n"
        f"    - S4_dictionary_mapped ({len(mapped)} lignes) : analytes reliés au dictionnaire T3\n"
        f"    - S4_unmapped_analytes ({len(unmapped)} lignes) : non mappés (raison documentée)\n\n"
        "=== Exports CSV ===\n"
        f"  {csv_all.name}\n"
        f"  {csv_mapped.name}\n\n"
        "=== Sources dans le dépôt ===\n"
        f"  1. Fichier maître (source des EDI) :\n"
        f"     {MASTER}\n"
        f"     Feuille : Priorisation_finale (428 analytes, simulation Monte Carlo, P95 adultes 19+)\n\n"
        f"  2. Table dérivée pipeline (appariement T3 + validations humaines) :\n"
        f"     {MAPPED}\n"
        f"     Script : output/v2/code/t7_master_canada.py\n"
        f"     Validations : data/master_mapping_validation.csv, master_identity_validation.csv\n\n"
        f"  3. Analytes non mappés : {UNMAPPED}\n\n"
        f"  Rapport : output/v2/reports/t7_master_canada_report.json\n\n"
        "=== Fichiers liés mais hors Table S4 ===\n"
        "  - exposure_p95.csv / exposure_final.csv : expositions US (NHANES×TDS) et source finale T7–T8\n"
        "  - exposure_thresholds.csv : seuils S1–S5 (sextiles)\n\n"
        "Regénération :\n"
        "  python output/v2/code/build_table_s4_canada_exposure.py\n",
        encoding="utf-8",
    )

    print(f"Wrote {xlsx_path} ({len(full)} analytes, {len(mapped)} mapped)")
    print(f"Wrote {csv_all}")


if __name__ == "__main__":
    main()