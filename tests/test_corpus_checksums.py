"""The published corpus inventory holds checksums only: no file name, title or content."""
import csv
import re
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "data" / "research_corpus_checksums.csv"


def _rows():
    with PATH.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_columns_and_counts():
    rows = _rows()
    assert list(rows[0]) == ["doc_id", "sha1", "n_pages", "is_duplicate", "duplicate_of"]
    assert len(rows) == 2601
    assert sum(r["is_duplicate"] == "false" for r in rows) == 2458   # documents analysed in the study


def test_values_are_identifiers_only():
    rows = _rows()
    ids = {r["doc_id"] for r in rows}
    assert len(ids) == len(rows)
    for r in rows:
        assert re.fullmatch(r"D[0-9a-f]{10}", r["doc_id"])
        assert re.fullmatch(r"[0-9a-f]{40}", r["sha1"])
        assert r["n_pages"].isdigit()
        assert r["is_duplicate"] in {"true", "false"}
        assert (r["duplicate_of"] in ids) if r["is_duplicate"] == "true" else r["duplicate_of"] == ""
    assert ".pdf" not in PATH.read_text(encoding="utf-8").lower()
