"""T9 scorer tests on real AI records used as a fake gold standard.

Run:  python -m pytest output/v2/code/test_score_extraction.py -q
"""
from __future__ import annotations

import pandas as pd
import pytest

from paths_v2 import DATA
from score_extraction import score


@pytest.fixture(scope="module")
def ai() -> pd.DataFrame:
    x = pd.read_parquet(DATA / "evidence_records.parquet")
    x = x[x["validation_status"] == "valid"]
    docs = x["doc_id"].value_counts().index[:6]
    return x[x["doc_id"].isin(docs)].reset_index(drop=True)


def test_identical_is_perfect(ai):
    s = score(ai, ai)
    assert s["record_strict"]["precision"] == s["record_strict"]["recall"] == 1.0
    assert s["accuracy_field"]["accuracy"] == 1.0
    assert all(f["f1"] in (1.0, None) for f in s["fields"].values())


def test_missing_gold_lowers_precision_only(ai):
    half = ai.iloc[::2]
    s = score(half, ai)["record_strict"]
    assert s["recall"] == 1.0
    assert s["precision"] == pytest.approx(len(half) / len(ai), abs=0.01)


def test_wrong_unit_or_food_is_an_error(ai):
    bad = ai.copy()
    num = bad["unit_harmonized"] != "NR"
    i = bad.index[num][:10]
    bad.loc[i, "unit_harmonized"] = "g/kg"
    s = score(ai, bad)
    assert s["record_strict"]["tp"] == len(ai) - len(i)
    assert s["accuracy_field"]["by_field"]["unit_harmonized"] < 1.0
    occ = bad.index[bad["variable"].isin(["concentration"]) & (bad["food_category"] != "NR")][:5]
    bad2 = ai.copy()
    bad2.loc[occ, "food_category"] = "animal_feed"
    assert score(ai, bad2)["fields"]["food"]["precision"] < 1.0 or len(occ) == 0


def test_value_within_rounding_matches(ai):
    shifted = ai.copy()
    num = pd.to_numeric(shifted["value_harmonized"], errors="coerce")
    shifted["value_harmonized"] = (num * 1.0001).where(num.notna(), shifted["value_harmonized"])
    assert score(ai, shifted)["record_strict"]["recall"] > 0.95
