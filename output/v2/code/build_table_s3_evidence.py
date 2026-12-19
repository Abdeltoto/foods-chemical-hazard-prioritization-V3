# -*- coding: utf-8 -*-
"""Build supplementary Table S3 — extracted evidence records for manuscript submission."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import DATA, V2

SUBMIT = V2 / "tables_a_soumettre"
DOCUMENTS = DATA / "documents.csv"
EVIDENCE = DATA / "evidence_records.parquet"
TABLE_SRC = DATA / "t4_table_records_validated.parquet"
LLM_SRC = DATA / "t4_llm_records_validated.parquet"

HEADER_FILL = PatternFill("solid", fgColor="1B4F72")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
THIN = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TITLE = (
    "Table S3. Extracted evidence records, including variables, values, units, "
    "source documents, page numbers, and supporting passages."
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
        maxlen = max(len(str(c.value or "")) for c in col[: min(len(col), 80)])
        ws.column_dimensions[letter].width = min(max(maxlen + 2, 12), 52)


def _excel_safe(v):
    if isinstance(v, str):
        return "".join(ch for ch in v if ord(ch) >= 32 or ch in "\n\t")
    return v


def write_df(wb: Workbook, name: str, df: pd.DataFrame) -> None:
    ws = wb.create_sheet(name[:31])
    for r in dataframe_to_rows(df, index=False, header=True):
        ws.append([_excel_safe(x) for x in r])
    style_header(ws)


def load_merged_evidence() -> pd.DataFrame:
    if not EVIDENCE.exists():
        raise FileNotFoundError(f"Missing merged evidence file: {EVIDENCE}")
    ev = pd.read_parquet(EVIDENCE)
    docs = pd.read_csv(DOCUMENTS, encoding="utf-8-sig", usecols=["doc_id", "pdf_name", "pdf_title", "rel_path", "year"])
    ev = ev.merge(docs, on="doc_id", how="left", suffixes=("", "_doc"))
    title = ev["pdf_title"].fillna("").astype(str).str.strip()
    ev["source_document"] = title.where(title != "", ev["pdf_name"].fillna(ev["doc_id"]))
    return ev


def submission_view(ev: pd.DataFrame) -> pd.DataFrame:
    cols = {
        "record_id": "record_id",
        "doc_id": "document_id",
        "source_document": "source_document",
        "rel_path": "corpus_relative_path",
        "year": "publication_year",
        "page": "page_number",
        "section": "document_section",
        "source_type": "passage_source_type",
        "chemical_canonical": "substance_canonical_name",
        "chemical_raw": "substance_as_in_source",
        "cas": "cas_registry_number",
        "food_raw": "food_matrix_raw",
        "food_category": "food_category",
        "variable": "variable",
        "statistic": "statistic_type",
        "value_raw": "value_as_in_source",
        "value_qualifier": "value_qualifier",
        "value_numeric": "value_numeric_parsed",
        "unit_raw": "unit_as_in_source",
        "value_harmonized": "value_harmonized",
        "unit_harmonized": "unit_harmonized",
        "effect_raw": "effect_or_endpoint_raw",
        "source_passage": "supporting_passage",
        "context_passage": "context_passage",
        "extraction_method": "extraction_method",
        "extractor": "extractor_detail",
        "validation_status": "validation_status",
        "errors": "validation_errors",
        "warnings": "validation_warnings",
    }
    out = ev[list(cols.keys())].rename(columns=cols)
    out = out.sort_values(
        ["validation_status", "document_id", "page_number", "substance_canonical_name", "variable"],
        ascending=[True, True, True, True, True],
        kind="stable",
    ).reset_index(drop=True)
    return out


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    ev = load_merged_evidence()
    table = submission_view(ev)
    valid = table[table["validation_status"] == "valid"].copy()
    invalid = table[table["validation_status"] != "valid"].copy()

    csv_all = SUBMIT / "Table_S3_evidence_records_all_traceable.csv"
    csv_valid = SUBMIT / "Table_S3_evidence_records_valid.csv"
    table.to_csv(csv_all, index=False, encoding="utf-8-sig")
    valid.to_csv(csv_valid, index=False, encoding="utf-8-sig")

    xlsx_path = SUBMIT / "Table_S3_evidence_records.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    n_rule = int((ev["extraction_method"] == "rule").sum())
    n_llm = int((ev["extraction_method"] == "llm").sum())
    for row in (
        ("title", TITLE),
        ("primary_sheet", "S3_evidence_valid — records used in T5–T8 (validation_status = valid)"),
        ("merged_from", f"{TABLE_SRC.name} + {LLM_SRC.name} via output/v2/code/t4_merge.py"),
        ("canonical_data_file", EVIDENCE.name),
        ("n_traceable_merged", len(ev)),
        ("n_valid", len(valid)),
        ("n_invalid_traceable", len(invalid)),
        ("n_rule_extraction", n_rule),
        ("n_llm_extraction", n_llm),
        ("n_source_documents_valid", int(valid["document_id"].nunique())),
        ("n_substances_valid", int(valid["substance_canonical_name"].nunique())),
        (
            "notes",
            "Mock LLM runs and records without page or verbatim passage are excluded before merge. "
            "Full schema columns are preserved in the CSV exports; this workbook focuses on submission columns.",
        ),
    ):
        ws0.append(list(row))
    for cell in ws0[1]:
        cell.font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S3_evidence_valid", valid)
    if len(invalid):
        write_df(wb, "S3_excluded_invalid", invalid)
    write_df(wb, "S3_all_traceable", table)
    wb.save(xlsx_path)

    readme = SUBMIT / "README_Table_S3.txt"
    readme.write_text(
        f"{TITLE}\n\n"
        "=== Fichier à joindre (soumission) ===\n"
        f"  {xlsx_path.name}\n"
        f"    - S3_evidence_valid ({len(valid)} lignes) : jeu principal pour le manuscrit\n"
        f"    - S3_excluded_invalid ({len(invalid)} lignes) : traceables mais rejetés par le schéma T4\n"
        f"    - S3_all_traceable ({len(table)} lignes) : copie complète pour vérification\n\n"
        "=== Exports CSV ===\n"
        f"  {csv_valid.name} — valid only\n"
        f"  {csv_all.name} — all traceable (valid + invalid)\n\n"
        "=== Sources dans le dépôt (fusion déjà faite) ===\n"
        f"  1. {EVIDENCE}\n"
        f"     (copie CSV : {DATA / 'evidence_records.csv'})\n"
        f"     Fusion de :\n"
        f"       - {TABLE_SRC}\n"
        f"       - {LLM_SRC}\n"
        f"     Script : output/v2/code/t4_merge.py\n"
        "  Métadonnées documents : output/v2/data/documents.csv (jointure doc_id → titre / nom PDF)\n"
        "  Rapport de synthèse : output/v2/reports/evidence_records_report.json\n\n"
        "=== Fichiers proches mais non inclus dans Table S3 ===\n"
        "  - t4_table_records.jsonl / t4_llm_records.jsonl : extractions brutes (avant validation)\n"
        "  - t4_*_v1.0.* : version figée antérieure du pilote\n"
        "  - t4_llm_records_t9_* : échantillon T9 (évaluation), pas le corpus complet\n"
        "  - t4_llm_records_mock.jsonl : essais mock exclus du merge\n\n"
        "Regénération :\n"
        "  python output/v2/code/build_table_s3_evidence.py\n",
        encoding="utf-8",
    )
    print(f"Wrote {xlsx_path} ({len(valid)} valid / {len(table)} traceable)")
    print(f"Wrote {csv_valid} and {csv_all}")


if __name__ == "__main__":
    main()