"""Shared fixtures. Nothing here needs a copyrighted PDF, an API key or the private corpus."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CODE = REPO / "output" / "v2" / "code"
for p in (str(REPO), str(CODE)):
    if p not in sys.path:
        sys.path.insert(0, p)

SYNTHETIC_TEXT = [
    "Synthetic test document for the FCHP pipeline. This text is original and contains invented values.",
    "Aflatoxin B1 was detected in 12 of 40 maize samples. The mean concentration of aflatoxin B1 in maize was 2.5 ug/kg.",
    "Lead was measured in 30 samples of rice. The mean lead concentration in rice was 0.08 mg/kg.",
]
SYNTHETIC_TABLE = [
    ("Food", "Contaminant", "Mean (ug/kg)"),
    ("Maize", "Aflatoxin B1", "2.5"),
    ("Wheat", "Ochratoxin A", "0.7"),
    ("Rice", "Cadmium", "12.0"),
]


def make_synthetic_pdf(path: Path) -> None:
    """A small PDF with a text layer, a caption and a ruled table (generated, not copyrighted)."""
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    y = 72
    for line in SYNTHETIC_TEXT:
        page.insert_text((72, y), line, fontsize=9)
        y += 16
    y += 20
    page.insert_text((72, y), "Table 1. Mean contaminant concentrations in foods (synthetic).", fontsize=9)
    y += 12
    x0, widths, rh = 72, (120, 140, 100), 18
    for r, row in enumerate(SYNTHETIC_TABLE):
        x = x0
        for c, cell in enumerate(row):
            rect = fitz.Rect(x, y, x + widths[c], y + rh)
            page.draw_rect(rect, width=0.6)
            page.insert_text((x + 4, y + 12), cell, fontsize=9)
            x += widths[c]
        y += rh
    y += 30
    page.insert_text((72, y), "Table 2. Mean occurrence in foods, no ruling lines (synthetic).", fontsize=9)
    y += 14
    for row in (("Food", "Contaminant", "Mean (mg/kg)"), ("Apple", "Patulin", "0.02"), ("Spinach", "Lead", "0.15"), ("Milk", "Melamine", "0.01")):
        for cx, cell in zip((76, 196, 336), row):
            page.insert_text((cx, y), cell, fontsize=9)
        y += 14
    page.insert_text((72, y + 30), "References", fontsize=9)
    doc.set_metadata({"title": "Synthetic FCHP test document"})
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()


@pytest.fixture(scope="session")
def synthetic_pdf(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("syn") / "synthetic.pdf"
    make_synthetic_pdf(p)
    return p


@pytest.fixture(scope="session")
def demo_dictionary_dir() -> Path:
    d = REPO / "demo" / "dictionary"
    assert (d / "substances.csv").exists(), "run demo/build_demo_dictionary.py"
    return d


def run_stage(script: str, env_root: Path, *args: str, cwd: Path = CODE) -> subprocess.CompletedProcess:
    env = {**os.environ, "FCHP_ROOT": str(env_root), "FCHP_CORPUS": str(env_root / "corpus"),
           "FCHP_DATA": str(env_root / "data"), "FCHP_CACHE": str(env_root / "cache"),
           "FCHP_REPORTS": str(env_root / "reports"), "PYTHONWARNINGS": "ignore"}
    return subprocess.run([sys.executable, script, *args], cwd=cwd, env=env, capture_output=True, text=True)
