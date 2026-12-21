"""The published validation workbooks are blank templates: instructions and column headers only."""
from pathlib import Path

import pytest
from openpyxl import load_workbook

TEMPLATES = sorted((Path(__file__).resolve().parents[1] / "validation_templates").glob("*.xlsx"))


def test_templates_are_present():
    assert len(TEMPLATES) == 6


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
def test_template_has_no_data_rows(path):
    wb = load_workbook(path, read_only=True)
    assert "Lisez-moi" in wb.sheetnames
    for ws in wb.worksheets:
        if ws.title == "Lisez-moi":
            continue
        rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        assert rows, f"{path.name}/{ws.title}: header row missing"
        assert len(rows) == 1, f"{path.name}/{ws.title}: {len(rows) - 1} data rows; study records must not be published"
