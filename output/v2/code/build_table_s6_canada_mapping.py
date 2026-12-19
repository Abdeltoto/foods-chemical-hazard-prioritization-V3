# -*- coding: utf-8 -*-
"""Build supplementary Table S6 — Canadian exposure analytes matched to the T3 dictionary."""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import DATA, V2
from schema_def import NR

SUBMIT = V2 / "tables_a_soumettre"
CANADA = DATA / "exposure_p95_canada.csv"
MAP_VAL = DATA / "master_mapping_validation.csv"
ID_VAL = DATA / "master_identity_validation.csv"
UNMAPPED = DATA / "master_unmapped_analytes.csv"
SUBSTANCES = DATA / "substances.csv"
REPORT = V2 / "reports" / "t7_master_canada_report.json"
MASTER = V2 / "validation" / "retours" / "Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx"
VAL_AUTO = V2 / "validation" / "retours" / "Validation_Correspondances_auto_T7_2026-10-08_NRabhi.xlsx"
VAL_IDENTITY = V2 / "validation" / "retours" / "Validation_correspondance_analytes_T7_2026-10-07_NRabhi.xlsx"

HEADER_FILL = PatternFill("solid", fgColor="1B4F72")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
THIN = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TITLE = (
    "Table S6. Matching results between Canadian exposure data and the chemical substance "
    "dictionary, including expert-validated correspondences."
)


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


def norm_analyte(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = " ".join(s.split())
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return s.lower()


def load_matching_table() -> pd.DataFrame:
    base = pd.read_csv(CANADA, encoding="utf-8-sig")
    base = base.rename(
        columns={
            "analyte": "standardized_analyte_name",
            "Analyte original retenu": "original_analyte_name_retained",
            "canonical_name": "dictionary_substance_name",
            "matched_as": "dictionary_match_string",
            "mapping_validation": "expert_mapping_decision",
            "mapping_note": "expert_mapping_comment",
            "mapping_validated_by": "expert_mapping_validated_by",
            "identity_note": "expert_identity_note",
            "p95": "chronic_edi_p95_ug_kg_bw_d",
            "level_master": "exposure_level_aprime_to_gprime",
        }
    )
    subs = pd.read_csv(SUBSTANCES, encoding="utf-8-sig", usecols=["substance_id", "cas", "family"])
    subs = subs.rename(columns={"cas": "cas_registry_number", "family": "substance_family"})
    base = base.merge(subs, on="substance_id", how="left")

    idv = pd.read_csv(ID_VAL, encoding="utf-8-sig", keep_default_na=False, dtype=str)
    idv["join_key"] = idv["analyte"].map(norm_analyte)
    idv = idv.rename(
        columns={
            "analyte": "identity_validation_analyte_label",
            "identity_confirmed": "expert_identity_confirmed",
            "substance_name": "expert_suggested_substance_name",
            "out_of_scope": "expert_declared_out_of_scope",
            "comment": "expert_identity_comment",
            "validated_by": "expert_identity_validated_by",
            "validated_at": "expert_identity_validated_at",
        }
    )
    base["join_key"] = base["standardized_analyte_name"].map(norm_analyte)
    base = base.merge(
        idv[
            [
                "join_key",
                "expert_identity_confirmed",
                "expert_suggested_substance_name",
                "expert_declared_out_of_scope",
                "expert_identity_comment",
                "expert_identity_validated_by",
                "expert_identity_validated_at",
            ]
        ],
        on="join_key",
        how="left",
    ).drop(columns=["join_key"])

    base["linked_to_dictionary"] = base["substance_id"].fillna(NR).ne(NR) & base["substance_id"].notna()
    base["expert_correspondence_validated"] = base["expert_mapping_decision"].isin(
        ["oui", "Oui", "yes", "Yes"]
    )
    base["expert_correspondence_rejected"] = base["expert_mapping_decision"].isin(
        ["non", "a_corriger", "precision"]
    ) | base["dictionary_match_string"].astype(str).str.startswith("rejected_by_human")
    base["pending_expert_confirmation"] = base["expert_mapping_decision"].isin(
        ["a_confirmer", "non validé", "non validé "]
    )

    mval = pd.read_csv(MAP_VAL, encoding="utf-8-sig")
    if "decision_raw" in mval.columns:
        mval = mval.rename(columns={"decision_raw": "expert_decision_raw", "decision": "expert_decision_code"})
    else:
        mval = mval.rename(columns={"decision": "expert_decision_code"})
    mval = mval.rename(
        columns={
            "analyte": "standardized_analyte_name",
            "comment": "expert_mapping_comment_archive",
            "validated_by": "expert_mapping_validated_by_archive",
            "validated_at": "expert_mapping_validated_at",
        }
    )
    # Archive file only for rows with human review (substance_id known at validation time)
    base = base.merge(
        mval[
            [
                c
                for c in [
                    "standardized_analyte_name",
                    "substance_id",
                    "expert_decision_code",
                    "expert_decision_raw",
                    "expert_mapping_comment_archive",
                    "expert_mapping_validated_by_archive",
                    "expert_mapping_validated_at",
                ]
                if c in mval.columns
            ]
        ],
        on=["standardized_analyte_name", "substance_id"],
        how="left",
    )

    status = []
    for r in base.itertuples(index=False):
        if not r.linked_to_dictionary:
            status.append("not_mapped_to_dictionary")
        elif r.expert_correspondence_rejected:
            status.append("rejected_by_expert")
        elif r.expert_correspondence_validated:
            status.append("expert_validated_match")
        elif r.pending_expert_confirmation:
            status.append("pending_confirmation")
        else:
            status.append("automatic_match_not_reviewed")
    base["matching_status"] = status
    return base


def submission_columns(df: pd.DataFrame) -> pd.DataFrame:
    order = [
        "standardized_analyte_name",
        "original_analyte_name_retained",
        "matching_status",
        "linked_to_dictionary",
        "substance_id",
        "dictionary_substance_name",
        "cas_registry_number",
        "substance_family",
        "dictionary_match_string",
        "aggregate",
        "scope",
        "expert_mapping_decision",
        "expert_mapping_comment",
        "expert_mapping_validated_by",
        "expert_decision_code",
        "expert_decision_raw",
        "expert_mapping_validated_at",
        "expert_identity_confirmed",
        "expert_identity_note",
        "expert_declared_out_of_scope",
        "expert_identity_comment",
        "expert_identity_validated_by",
        "expert_identity_validated_at",
        "chronic_edi_p95_ug_kg_bw_d",
        "exposure_level_aprime_to_gprime",
        "mc_source",
        "origin",
    ]
    cols = [c for c in order if c in df.columns]
    extra = [c for c in df.columns if c not in cols]
    return df[cols + extra].sort_values(
        ["matching_status", "standardized_analyte_name"], ascending=[True, True], kind="stable"
    )


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    full = submission_columns(load_matching_table())
    validated = full[full["matching_status"] == "expert_validated_match"].copy()
    pending = full[full["matching_status"] == "pending_confirmation"].copy()
    rejected = full[full["matching_status"].isin(["rejected_by_expert", "not_mapped_to_dictionary"])].copy()
    unmapped = pd.read_csv(UNMAPPED, encoding="utf-8-sig") if UNMAPPED.exists() else pd.DataFrame()

    idv = pd.read_csv(ID_VAL, encoding="utf-8-sig", keep_default_na=False, dtype=str)
    mval = pd.read_csv(MAP_VAL, encoding="utf-8-sig")

    csv_all = SUBMIT / "Table_S6_canada_dictionary_matching.csv"
    csv_val = SUBMIT / "Table_S6_expert_validated_correspondences.csv"
    full.to_csv(csv_all, index=False, encoding="utf-8-sig")
    validated.to_csv(csv_val, index=False, encoding="utf-8-sig")

    xlsx = SUBMIT / "Table_S6_canada_exposure_dictionary_matching.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    rep = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {}
    for row in (
        ("title", TITLE),
        ("primary_sheet", "S6_all_analytes — 428 Canadian master-file analytes"),
        ("master_file", MASTER.name),
        ("pipeline_table", CANADA.name),
        ("n_analytes", len(full)),
        ("n_expert_validated", len(validated)),
        ("n_pending", len(pending)),
        ("n_not_mapped", int((full["matching_status"] == "not_mapped_to_dictionary").sum())),
        ("mapping_validation_counts", str(rep.get("mapping_validation", ""))),
        (
            "notes",
            "Automatic matching uses T3 dictionary + master_names_en.yaml (no fuzzy match). "
            "Expert decisions are from Oct 2026 validation (identity 7 Oct, correspondences 8 Oct).",
        ),
    ):
        ws0.append(list(row))
    ws0[1][0].font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S6_all_analytes", full)
    write_df(wb, "S6_expert_validated", validated)
    if len(pending):
        write_df(wb, "S6_pending_confirmation", pending)
    if len(rejected):
        write_df(wb, "S6_rejected_unmapped", rejected)
    if len(unmapped):
        write_df(wb, "S6_unmapped_detail", unmapped)
    write_df(wb, "S6_mapping_validation_log", mval)
    write_df(wb, "S6_identity_validation_log", idv)
    wb.save(xlsx)

    readme = SUBMIT / "README_Table_S6.txt"
    readme.write_text(
        f"{TITLE}\n\n"
        "=== Fichier à joindre ===\n"
        f"  {xlsx.name}\n"
        f"    - S6_all_analytes ({len(full)})\n"
        f"    - S6_expert_validated ({len(validated)}) : correspondances confirmées par l’experte\n"
        f"    - S6_pending_confirmation ({len(pending)})\n"
        f"    - S6_rejected_unmapped ({len(rejected)})\n"
        f"    - S6_unmapped_detail : détail des non mappés\n"
        "    - S6_mapping_validation_log / S6_identity_validation_log : journaux bruts\n\n"
        "=== Exports CSV ===\n"
        f"  {csv_all.name}\n"
        f"  {csv_val.name}\n\n"
        "=== Sources fusionnées ===\n"
        f"  1. {CANADA} (table T7 : appariement auto + décisions fusionnées)\n"
        f"  2. {MAP_VAL} — validation des correspondances automatiques\n"
        f"  3. {ID_VAL} — validation identité / périmètre des analytes\n"
        f"  4. {UNMAPPED} — analytes sans substance T3\n"
        f"  5. {SUBSTANCES} — CAS et famille\n"
        f"  Script : output/v2/code/t7_master_canada.py\n"
        f"  Rapport : {REPORT}\n\n"
        "=== Archives validation (non requises si S6 fourni) ===\n"
        f"  {VAL_IDENTITY.name} (7 oct. 2026)\n"
        f"  {VAL_AUTO.name} (8 oct. 2026)\n\n"
        "Regénération :\n"
        "  python output/v2/code/build_table_s6_canada_mapping.py\n",
        encoding="utf-8",
    )

    print(f"Wrote {xlsx} ({len(validated)} expert-validated / {len(full)} analytes)")
    print(f"Wrote {csv_all}")


if __name__ == "__main__":
    main()