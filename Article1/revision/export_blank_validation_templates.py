"""Blank copies of the validation workbooks, for public release (GitHub / Zenodo).

Reviewer entries are removed: verdicts, decisions, names, dates, comments, recall counts and the listed recall
elements. Record content (extracted fields, source passages), instructions and drop-down lists are kept.
The filled workbooks in validation/ are only read.

Usage: python export_blank_validation_templates.py <output_dir>
"""
from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import load_workbook

SRC = Path(__file__).resolve().parent / "validation"
ENTRY_COLS = {"human_check", "champ_errone", "validated_by", "validated_at", "commentaire", "n_elements_total",
              "decision", "expert_identity_note"}
FILES = {
    "Validation_aveugle_LLM_evaluateur1.xlsx": "Validation_aveugle_LLM_50.xlsx",
    "Validation_aveugle_tableaux_v1.1_complement_regions.xlsx": None,
    "Validation_T4_tableaux_v1.1_2026-10-09.xlsx": None,
    "Validation_correspondances_a_confirmer_27.xlsx": None,
    "Validation_rappel_recall.xlsx": None,
    "Verification_portes_LLM.xlsx": None,
}
DROP_README_LINES = {"Évaluateur 1."}


def blank(src: Path, dst: Path) -> int:
    wb = load_workbook(src)
    cleared = 0
    for ws in wb.worksheets:
        if ws.title == "Lisez-moi":
            for row in ws.iter_rows():
                if row[0].value in DROP_README_LINES:
                    row[0].value = None
            continue
        if ws.title == "Elements":
            cleared += sum(c.value is not None for r in ws.iter_rows(min_row=2) for c in r)
            ws.delete_rows(2, ws.max_row)
            continue
        cols = [c.column for c in ws[1] if c.value in ENTRY_COLS]
        for r in range(2, ws.max_row + 1):
            for c in cols:
                cell = ws.cell(r, c)
                if cell.value is not None:
                    cell.value = None
                    cleared += 1
    wb.properties.creator = None
    wb.properties.lastModifiedBy = None
    wb.save(dst)
    return cleared


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name, new in FILES.items():
        n = blank(SRC / name, out / (new or name))
        print(f"{new or name}: {n} cells cleared")


if __name__ == "__main__":
    main()
