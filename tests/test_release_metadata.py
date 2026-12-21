"""Release metadata is consistent and contains no invented identifier."""
import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]


def _load():
    cff = yaml.safe_load((REPO / "CITATION.cff").read_text(encoding="utf-8"))
    zen = json.loads((REPO / ".zenodo.json").read_text(encoding="utf-8"))
    return cff, zen


def test_authors_and_versions_agree():
    cff, zen = _load()
    cff_names = [f"{a['family-names']}, {a['given-names']}" for a in cff["authors"]]
    assert cff_names == [c["name"] for c in zen["creators"]]
    assert cff["version"] == zen["version"] == "1.0.1"
    assert cff["title"] == zen["title"]


def test_no_invented_doi_or_orcid():
    cff, zen = _load()
    text = (REPO / "CITATION.cff").read_text(encoding="utf-8") + (REPO / ".zenodo.json").read_text(encoding="utf-8")
    assert not re.search(r"10\.5281/zenodo\.\d+", text)         # a Zenodo DOI exists only after publication
    assert "doi" not in cff and "doi" not in zen
    assert "orcid" not in text.lower() or "0000-0000-0000-0000" in text   # ORCIDs are added only when verified by the authors


def test_licence_boundaries_stated():
    cff, zen = _load()
    assert set(cff["license"]) == {"Apache-2.0", "CC-BY-4.0"}
    assert zen["license"] == "Apache-2.0"
    assert (REPO / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("Apache License")
    assert (REPO / "NOTICE").exists()
    assert "CC BY 4.0" in zen["description"] and "own licence" in zen["description"]
