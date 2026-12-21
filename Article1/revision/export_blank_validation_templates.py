"""Blank copies of the validation workbooks, for public release (GitHub / Zenodo).

Only the structure is published: the "Lisez-moi" instructions, the column headers and the drop-down lists.
Every data row is removed, reviewer entries included. The sampled records are not distributed: they are
extracted study records, and they quote passages of copyrighted source documents (source_passage,
context_passage, texte, caption). The filled workbooks in validation/ are only read.

Usage: python export_blank_validation_templates.py <output_dir>
"""
from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import load_workbook

SRC = Path(__file__).resolve().parent / "validation"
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
        if ws.max_row > 1:
            cleared += ws.max_row - 1
            ws.delete_rows(2, ws.max_row)
    wb.properties.creator = None
    wb.properties.lastModifiedBy = None
    wb.save(dst)
    return cleared  # number of data rows removed


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name, new in FILES.items():
        n = blank(SRC / name, out / (new or name))
        print(f"{new or name}: {n} data rows removed")


if __name__ == "__main__":
    main()
