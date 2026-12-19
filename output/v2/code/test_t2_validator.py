"""T2 acceptance tests: real records pass, fabricated records are rejected with the expected code.

Run:  python -m pytest output/v2/code/test_t2_validator.py -q
Also writes the fixtures to output/v2/schema/examples/ for documentation.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from paths_v2 import DATA
from schema_def import SCHEMA_DIR, nr_record
from validate_records import fill_derived, validate

EXAMPLES = SCHEMA_DIR / "examples"


def _region_line(region_id: str, *needles: str) -> tuple[str, str, int, int]:
    r = pd.read_parquet(DATA / "table_regions.parquet", columns=["region_id", "page", "caption_page", "caption", "region_text_raw"])
    x = r[r["region_id"] == region_id].iloc[0]
    line = next(ln for ln in x["region_text_raw"].split("\n") if all(n in ln for n in needles))
    return line.strip(), x["caption"], int(x["page"]), int(x["caption_page"])


def _base(**kw) -> dict:
    rec = nr_record()
    rec.update({
        "extraction_method": "manual",
        "extractor": "t2-fixture",
        "extracted_at": "2026-10-05T20:00:00-04:00",
    })
    rec.update(kw)
    return fill_derived(rec)


DIDP_BLOCK = (
    "An EFSA review of DIDP concluded that effects on liver, reproduction and development are the critical "
    "end-points on which to base a risk assessment of DIDP."
)
DIDP_TDI = (
    "Based on the lowest NOAEL from these studies and application of an uncertainty factor of 100, "
    "a TDI of 0.15 mg/kg bw/day was derived for DIDP (EFSA 2005c)."
)
DIDP_NOAEL = (
    "a NOAEL of 15 mg/kg bw/day was identified for liver effects in a repeated dose toxicity study in dogs."
)
NIV_TDI = "For NIV a TDI of 1.2 μg/kg bw was established based on its immune- and haematotoxic properties"


def positives() -> list[dict]:
    as_line, as_cap, as_page, _ = _region_line("D22d9302cad_p6_c2", "T-EDI", "Adult", "1.15")
    ota_line, ota_cap, ota_page, _ = _region_line("Dc2b8190feb_p7_c6", "Cereals", "5180")
    common_didp = dict(doc_id="Da032109780", page=14, source_type="text", section="5.5 Diisodecyl phthalate (DIDP)",
                       chemical_raw="DIDP", chemical_canonical="Diisodecyl phthalate", cas="26761-40-0",
                       family="food_contact_material")
    return [
        _base(record_id="P1", **common_didp, source_passage=DIDP_TDI, variable="TDI", statistic="single",
              value_raw="0.15", unit_raw="mg/kg bw/day", data_type="regulatory", regulatory_designation="EFSA TDI"),
        _base(record_id="P2", doc_id="D6453263ca9", page=9, source_type="text", section="4.2. NIV",
              source_passage=NIV_TDI, chemical_raw="NIV", chemical_canonical="Nivalenol", cas="23282-20-4",
              family="mycotoxin", variable="TDI", statistic="single", value_raw="1.2", unit_raw="μg/kg bw",
              data_type="regulatory"),
        _base(record_id="P3", **common_didp, source_passage=DIDP_NOAEL, variable="NOAEL", statistic="single",
              value_raw="15", unit_raw="mg/kg bw/day", data_type="measured", effect_raw="liver effects"),
        _base(record_id="P4", **common_didp, source_passage=DIDP_BLOCK, variable="critical_effect",
              effect_raw="effects on liver, reproduction and development", data_type="regulatory"),
        _base(record_id="P5", doc_id="D22d9302cad", page=as_page, source_type="table_region",
              table_id="D22d9302cad_p6_c2", source_passage=as_line, context_passage=as_cap,
              chemical_raw="As", chemical_canonical="Arsenic", cas="7440-38-2", family="metal_element",
              food_raw="wild edible dried Boletus", food_category="vegetables", population_raw="Adult",
              population_category="adults", variable="EDI", statistic="NR", value_raw="1.15",
              unit_raw="ug/kg bw", data_type="modelled"),
        _base(record_id="P6", doc_id="Dc2b8190feb", page=ota_page, source_type="table_region",
              table_id="Dc2b8190feb_p7_c6", source_passage=ota_line, context_passage=ota_cap,
              chemical_raw="Ochratoxin A", chemical_canonical="Ochratoxin A", cas="303-47-9", family="mycotoxin",
              food_raw="Cereals (raw materials and derived products)", food_category="cereals",
              country="European Union", variable="concentration", statistic="mean", value_raw="0.29",
              unit_raw="lg/kg", n_samples=5180, n_positive=2825, lod_raw="0.01–0.5", data_type="measured"),
    ]


def _other_page_table(doc_id: str, page: int) -> str:
    r = pd.read_parquet(DATA / "table_regions.parquet", columns=["region_id", "doc_id", "page"])
    r = r[(r["doc_id"] == doc_id) & (r["page"] != page)]
    return r["region_id"].iloc[0]


def _mut(base: dict, rid: str, refill: bool = True, **changes) -> dict:
    r = copy.deepcopy(base)
    r.update(changes)
    r["record_id"] = rid
    return fill_derived(r) if refill else r


def negatives(pos: list[dict]) -> list[tuple[dict, str]]:
    p1, p2, p3, p4, p5, p6 = pos
    dup_doc = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig").query("is_duplicate == True")["doc_id"].iloc[0]
    extra = copy.deepcopy(p1)
    extra["record_id"] = "N_extra_field"
    extra["confidence"] = "high"
    no_field = copy.deepcopy(p1)
    no_field["record_id"] = "N_missing_field"
    del no_field["food_raw"]
    return [
        (_mut(p1, "N_fabricated_passage", source_passage="A TDI of 0.15 mg/kg bw/day was set for DIDP by Health Canada in 2020."), "E_PASSAGE_NOT_ON_PAGE"),
        (_mut(p1, "N_wrong_page", page=15), "E_PASSAGE_NOT_ON_PAGE"),
        (_mut(p1, "N_page_out_of_range", page=9999), "E_PAGE_OUT_OF_RANGE"),
        (_mut(p1, "N_short_passage", source_passage="TDI of 0.15"), "E_PASSAGE_TOO_SHORT"),
        (_mut(p1, "N_unknown_doc", doc_id="D0000000000"), "E_DOC_UNKNOWN"),
        (_mut(p1, "N_duplicate_doc", doc_id=dup_doc), "E_DOC_NOT_CANONICAL"),
        (_mut(p1, "N_value_not_in_passage", value_raw="0.25"), "E_VALUE_NOT_IN_PASSAGE"),
        (_mut(p1, "N_value_numeric_typed", refill=False, value_numeric=0.5), "E_VALUE_NUMERIC_MISMATCH"),
        (_mut(p1, "N_harmonized_typed", refill=False, value_harmonized=0.15), "E_HARMONIZED_MISMATCH"),
        (_mut(p1, "N_harmonized_unit_wrong", refill=False, unit_harmonized="mg/kg bw/day"), "E_HARMONIZED_UNIT_WRONG"),
        (_mut(p1, "N_unit_not_in_source", unit_raw="µg/kg bw/day"), "E_UNIT_NOT_IN_SOURCE"),
        (_mut(p1, "N_unit_unknown", unit_raw="furlongs"), "E_UNIT_UNKNOWN"),
        (_mut(p1, "N_unit_missing", unit_raw="NR"), "E_UNIT_MISSING"),
        (_mut(p1, "N_unit_variable_mismatch", variable="concentration", data_type="measured"), "E_UNIT_VARIABLE_MISMATCH"),
        (_mut(p1, "N_value_missing", value_raw="NR"), "E_VALUE_MISSING"),
        (_mut(p1, "N_value_text", value_raw="high"), "E_VALUE_UNPARSABLE"),
        (_mut(p6, "N_range_not_split", value_raw="0.01–0.5"), "E_VALUE_RANGE_NOT_SPLIT"),
        (_mut(p6, "N_nd_with_number", refill=False, value_raw="<LOD", value_numeric=0.5), "E_ND_WITH_NUMBER"),
        (_mut(p6, "N_qualifier_mismatch", refill=False, value_qualifier="<"), "E_QUALIFIER_MISMATCH"),
        (_mut(p6, "N_positive_gt_n", n_positive=6000), "E_N_POSITIVE_GT_N"),
        (_mut(p6, "N_table_id_missing", table_id="NR"), "E_TABLE_ID_MISSING"),
        (_mut(p6, "N_table_unknown", table_id="Dc2b8190feb_p7_c99"), "E_TABLE_UNKNOWN"),
        (_mut(p5, "N_table_other_doc", table_id="Dc2b8190feb_p7_c6"), "E_TABLE_OTHER_DOC"),
        (_mut(p6, "N_table_other_page", table_id=_other_page_table("Dc2b8190feb", p6["page"])), "E_TABLE_PAGE_MISMATCH"),
        (_mut(p6, "N_context_fabricated", context_passage="Table 6 Ochratoxin A (µg/kg) in Canadian retail foods."), "E_CONTEXT_NOT_ON_PAGE"),
        (_mut(p6, "N_context_segment_fabricated", context_passage=p6["context_passage"] + " ¦ Mean OTA in Canadian retail foods (µg/kg)"),
         "E_CONTEXT_NOT_ON_PAGE"),
        (_mut(p1, "N_chemical_swapped", chemical_raw="Cadmium"), "E_CHEMICAL_NOT_IN_SOURCE"),
        (_mut(p1, "N_cas_checksum", cas="26761-40-1"), "E_CAS_CHECKSUM"),
        (_mut(p1, "N_cas_format", cas="2676140"), "E_CAS_FORMAT"),
        (_mut(p4, "N_effect_missing", effect_raw="NR"), "E_EFFECT_MISSING"),
        (_mut(p4, "N_effect_fabricated", effect_raw="neurotoxicity in children"), "E_EFFECT_NOT_IN_SOURCE"),
        (_mut(p1, "N_ambiguity_without_note", ambiguity_flag=True), "E_AMBIGUITY_NOTE_MISSING"),
        (_mut(p1, "N_verified_without_verifier", status="verified"), "E_VERIFIER_MISSING"),
        (_mut(p1, "N_empty_string", refill=False, food_raw=""), "E_EMPTY_FIELD"),
        (_mut(p1, "N_null", refill=False, country=None), "E_EMPTY_FIELD"),
        (no_field, "E_EMPTY_FIELD"),
        (extra, "E_SCHEMA"),
        (_mut(p6, "N_bad_vocabulary", food_category="pizza"), "E_SCHEMA"),
        (_mut(p1, "N_bad_data_type", data_type="estimated"), "E_SCHEMA"),
        (_mut(p1, "P1"), "E_RECORD_ID_DUPLICATE"),
    ]


@pytest.fixture(scope="module")
def results():
    pos = positives()
    neg = negatives(pos)
    pos_rows = validate(pos)
    rows = validate(pos + [r for r, _ in neg])
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    (EXAMPLES / "positive.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in pos) + "\n", encoding="utf-8")
    (EXAMPLES / "negative.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r, _ in neg) + "\n", encoding="utf-8")
    (EXAMPLES / "negative_expected.json").write_text(json.dumps([{"record_id": r["record_id"], "expected_error": c} for r, c in neg], indent=2), encoding="utf-8")
    pos_rows.to_csv(EXAMPLES / "positive_validated.csv", index=False, encoding="utf-8-sig")
    rows.to_csv(EXAMPLES / "all_fixtures_validated.csv", index=False, encoding="utf-8-sig")
    return pos, neg, pos_rows, rows


def test_positives_are_valid(results):
    _pos, _neg, pos_rows, _rows = results
    bad = pos_rows[pos_rows["validation_status"] != "valid"][["record_id", "errors"]].values.tolist()
    assert not bad, bad


def test_positive_harmonization(results):
    pos, _neg, rows, _all = results
    by = {r["record_id"]: r for r in pos}
    assert by["P1"]["value_harmonized"] == pytest.approx(150.0) and by["P1"]["unit_harmonized"] == "µg/kg bw/day"
    assert by["P2"]["value_harmonized"] == pytest.approx(1.2) and "per day by definition" in by["P2"]["harmonization_note"]
    assert by["P5"]["unit_harmonized"] == "µg/kg bw/day"
    assert by["P6"]["value_harmonized"] == pytest.approx(0.29) and by["P6"]["unit_harmonized"] == "µg/kg"
    w = rows.set_index("record_id").loc["P6", "warnings"]
    assert "W_UNIT_GLYPH_FIX" in w
    assert "W_EDI_MODEL_NR" in rows.set_index("record_id").loc["P5", "warnings"]


def test_every_fabrication_rejected_with_expected_code(results):
    _pos, neg, _pos_rows, rows = results
    failures = []
    for r, code in neg:
        match = rows[rows["record_id"] == r["record_id"]]
        hit = any(code in str(e) for e in match["errors"])
        invalid = (match["validation_status"] == "invalid").all()
        if not (hit and invalid):
            failures.append((r["record_id"], code, list(match["errors"])))
    assert not failures, failures
