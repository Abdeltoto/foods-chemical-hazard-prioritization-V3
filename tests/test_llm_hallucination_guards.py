"""LLM output is never trusted: invented passages, chemicals absent from the passage, limits presented as
occurrences, missing foods and unresolved substances are all dropped by the original guards (t4_llm_extract.to_records)."""
from types import SimpleNamespace

import pytest

from substance_matcher import Dictionary
import t4_llm_extract as t4

BLOCK = ("In this synthetic survey aflatoxin B1 was found in maize at a mean concentration of 2.5 µg/kg "
         "in 40 samples collected from retail markets.")


@pytest.fixture(scope="module")
def dictionary(demo_dictionary_dir):
    return Dictionary.load(demo_dictionary_dir)


def _row():
    return SimpleNamespace(text_raw=BLOCK, doc_id="DTEST000000", page=1, block_no=3, section="Results")


def _rec(**kw):
    base = dict(chemical_raw="aflatoxin B1", food_raw="maize", variable="concentration", value_raw="2.5", unit_raw="µg/kg",
                statistic="mean", source_passage="aflatoxin B1 was found in maize at a mean concentration of 2.5 µg/kg")
    base.update(kw)
    return base


def _run(dictionary, rec):
    return t4.to_records({"records": [rec]}, _row(), dictionary, "2020", "test:model", "2026-01-01T00:00:00+00:00")


def test_faithful_record_is_kept(dictionary):
    recs, dropped = _run(dictionary, _rec())
    assert dropped == [] and len(recs) == 1
    assert recs[0]["extraction_method"] == "llm" and recs[0]["page"] == 1


@pytest.mark.parametrize("changes,reason", [
    (dict(source_passage="aflatoxin B1 was found in maize at a mean concentration of 9.9 µg/kg"), "passage_not_verbatim"),
    (dict(source_passage="short"), "passage_not_verbatim"),
    (dict(chemical_raw="ochratoxin A"), "chemical_not_in_passage"),
    (dict(food_raw="NR"), "occurrence_without_food"),
])
def test_hallucinations_are_dropped(dictionary, changes, reason):
    recs, dropped = _run(dictionary, _rec(**changes))
    assert recs == [] and dropped == [reason]


def test_regulatory_limit_is_not_an_occurrence(dictionary):
    block = "The maximum permitted level of aflatoxin B1 in maize is 2.0 µg/kg according to the regulation."
    row = SimpleNamespace(text_raw=block, doc_id="DTEST000000", page=1, block_no=1, section="Intro")
    rec = _rec(source_passage="The maximum permitted level of aflatoxin B1 in maize is 2.0 µg/kg", value_raw="2.0")
    recs, dropped = t4.to_records({"records": [rec]}, row, dictionary, "2020", "t", "now")
    assert recs == [] and dropped == ["limit_wording_not_ML"]


def test_non_object_and_empty_responses(dictionary):
    assert t4.to_records({"records": ["oops"]}, _row(), dictionary, "2020", "t", "now") == ([], ["not_an_object"])
    assert t4.to_records({}, _row(), dictionary, "2020", "t", "now") == ([], [])


def test_prompt_file_matches_live_prompt():
    """prompts/t4-llm-prompt-1.0.txt is the exact system prompt; changing it requires a new PROMPT_VERSION."""
    from pathlib import Path
    f = Path(__file__).resolve().parents[1] / "prompts" / "t4-llm-prompt-1.0.txt"
    assert t4.PROMPT_VERSION == "t4-llm-prompt-1.0"
    assert f.read_text(encoding="utf-8") == t4.SYSTEM_PROMPT
