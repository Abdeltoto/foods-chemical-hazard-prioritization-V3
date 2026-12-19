"""Human validation workbook (T10 §16): every item that needs a human decision, one sheet per task.

Output: output/v2/validation/Validation_humaine_<date>.xlsx
Decisions are read back by read_validation_workbook.py (columns in green are the only ones to fill).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from paths_v2 import DATA, REPORTS, V2

OUT_DIR = V2 / "validation"
FILL_TODO = PatternFill("solid", fgColor="E2F0D9")
FILL_HEAD = PatternFill("solid", fgColor="1F4E78")
LLM_SAMPLE = REPORTS / "t4_llm_review_sample_judged.csv"

README = [
    ("Validation humaine — Priorisation des dangers chimiques alimentaires", True),
    ("", False),
    ("Seules les colonnes VERTES sont à remplir. Les autres colonnes donnent les preuves (passage source, page, règle appliquée).", False),
    ("Chaque feuille correspond à une étape du pipeline ; l’ordre ci-dessous est l’ordre de priorité.", False),
    ("", False),
    ("1. Severite_T6 (obligatoire avant le calcul du risque) — une ligne par substance retenue en T5.", True),
    ("   Catégorie ANSES A–G proposée : règle P1 = catégorie publiée par l’Anses (2020, annexe 3.f) ; sinon arbre de décision Anses (p. 108–109)", False),
    ("   appliqué à l’effet critique (effet retenu pour la VTR). decision = accepté, corrigé ou non résolu ; validated_category = A…G ou none.", False),
    ("   La catégorie validée entre telle quelle dans la matrice 7 × 7 (aucun score numérique) ; « non résolu » = non priorisable.", False),
    ("2. Correspondance_analytes_T7 — analytes du fichier maître canadien non reliés automatiquement au dictionnaire.", True),
    ("   Indiquer le nom de la substance (ou « hors périmètre »). Les correspondances automatiques sont listées dans la feuille suivante pour contrôle.", False),
    ("3. Extraction_tableaux_T4 — 50 valeurs extraites des tableaux, jugées par l’IA (colonne correct).", True),
    ("   human_check = d’accord ou pas d’accord avec le jugement de l’IA (comparer avec le PDF, page indiquée).", False),
    ("4. Extraction_texte_LLM_T4 — échantillon des valeurs extraites du texte par le LLM (gpt-4o-mini), jugées par l’IA. Même consigne.", True),
    ("   review_round : 1 = tiré avant les garde-fous automatiques (une partie de ces lignes est depuis écartée), 2 = tiré après (mesure retenue).", False),
    ("5. Mentions_substances_T3 (facultatif) — mentions de substances jugées par l’IA lors de l’acceptation T3.", True),
    ("", False),
    ("Une valeur juste mais rattachée au mauvais aliment, à la mauvaise substance ou à la mauvaise statistique est incorrecte.", False),
    ("Renseigner validated_by (initiales) et validated_at (date) sur chaque ligne validée.", False),
]


def add_sheet(wb: Workbook, title: str, df: pd.DataFrame, todo: dict[str, list[str] | None], widths: dict[str, int] | None = None):
    ws = wb.create_sheet(title)
    cols = list(df.columns) + [c for c in todo if c not in df.columns]
    ws.append(cols)
    for row in df.itertuples(index=False):
        vals = list(row) + [""] * (len(cols) - len(df.columns))
        ws.append(["" if (isinstance(v, float) and pd.isna(v)) else ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v
                   for v in vals])
    for j, c in enumerate(cols, 1):
        cell = ws.cell(1, j)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = FILL_HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        letter = get_column_letter(j)
        ws.column_dimensions[letter].width = (widths or {}).get(c, 18 if c not in todo else 16)
        if c in todo:
            cell.fill = PatternFill("solid", fgColor="548235")
            for i in range(2, len(df) + 2):
                ws.cell(i, j).fill = FILL_TODO
            if todo[c] and len(df):
                dv = DataValidation(type="list", formula1='"' + ",".join(todo[c]) + '"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{letter}2:{letter}{len(df) + 1}")
    for r in ws.iter_rows(min_row=2):
        for cell in r:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for text, bold in README:
        ws.append([text])
        ws.cell(ws.max_row, 1).font = Font(bold=bold, size=13 if ws.max_row == 1 else 11)
    ws.column_dimensions["A"].width = 160

    who = ["validated_by", "validated_at"]
    sev = pd.read_csv(DATA / "severity_validation_queue.csv", encoding="utf-8-sig", keep_default_na=False)
    sev = sev.drop(columns=[c for c in ("decision", "validated_category", "validated_by", "validated_at", "validator_comment",
                                        "validator_source") if c in sev])
    add_sheet(wb, "Severite_T6", sev, {"decision": ["accepté", "corrigé", "non résolu"],
                                       "validated_category": ["A", "B", "C", "D", "E", "F", "G", "none"],
                                       "validated_by": None, "validated_at": None, "validator_comment": None, "validator_source": None},
              {"evidence_text": 60, "matched": 30, "context_not_used": 40, "note": 30, "canonical_name": 24})

    unm = pd.read_csv(DATA / "master_unmapped_analytes.csv", encoding="utf-8-sig", keep_default_na=False)
    unm = unm.drop(columns=["substance_id_proposed", "validated_by", "comment"], errors="ignore")
    add_sheet(wb, "Correspondance_analytes_T7", unm, {"substance_validee": None, "hors_perimetre": ["oui", "non"],
                                                      "validated_by": None, "validated_at": None, "commentaire": None},
              {"analyte": 30, "Analyte original retenu": 30})
    ca = pd.read_csv(DATA / "exposure_p95_canada.csv", encoding="utf-8-sig", keep_default_na=False)
    ca = ca[ca["substance_id"] != "NR"][["analyte", "canonical_name", "substance_id", "matched_as", "p95", "level_master"]]
    add_sheet(wb, "Correspondances_auto_T7", ca, {"correct": ["oui", "non"], "commentaire": None}, {"analyte": 30, "canonical_name": 30})

    keep = ["record_id", "doc_id", "page", "source_type", "chemical_raw", "chemical_canonical", "food_raw", "population_raw",
            "variable", "statistic", "value_raw", "unit_raw", "value_harmonized", "unit_harmonized", "source_passage",
            "context_passage", "correct", "review_note"]
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name"]]
    t4 = pd.read_csv(REPORTS / "t4_table_acceptance_final_judged.csv", encoding="utf-8-sig", keep_default_na=False)[keep]
    t4 = t4.merge(docs, on="doc_id", how="left")
    big = {"source_passage": 50, "context_passage": 40, "review_note": 35, "pdf_name": 35}
    add_sheet(wb, "Extraction_tableaux_T4", t4.rename(columns={"correct": "jugement_IA"}),
              {"human_check": ["d'accord", "pas d'accord"], "validated_by": None, "validated_at": None, "commentaire": None}, big)
    if LLM_SAMPLE.exists():
        llm = pd.read_csv(LLM_SAMPLE, encoding="utf-8-sig", keep_default_na=False)
        llm = llm[[c for c in ["review_round"] + keep + ["effect_raw"] if c in llm.columns]].merge(docs, on="doc_id", how="left")
        add_sheet(wb, "Extraction_texte_LLM_T4", llm.rename(columns={"correct": "jugement_IA"}),
                  {"human_check": ["d'accord", "pas d'accord"], "validated_by": None, "validated_at": None, "commentaire": None}, big)

    t3 = pd.read_csv(REPORTS / "t3_acceptance_sample_judged.csv", encoding="utf-8-sig", keep_default_na=False)
    t3 = t3[["review_id", "sample", "pdf_name", "page", "surface", "canonical_name", "accepted", "context", "judgement", "note"]]
    add_sheet(wb, "Mentions_substances_T3", t3.rename(columns={"judgement": "jugement_IA"}),
              {"human_check": ["d'accord", "pas d'accord"], "validated_by": None, "commentaire": None}, {"context": 60, "pdf_name": 35})

    out = OUT_DIR / f"Validation_humaine_{date.today().isoformat()}.xlsx"
    wb.save(out)
    print(out, {s.title: s.max_row - 1 for s in wb.worksheets})


if __name__ == "__main__":
    main()
