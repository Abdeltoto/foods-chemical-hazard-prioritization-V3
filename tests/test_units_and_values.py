"""Unit conversion and value parsing: positive cases, negative cases, missing values, wrong units."""
import pytest

from units import harmonize, parse_value, value_in_passage


@pytest.mark.parametrize("variable,value,unit,exp_value,exp_unit", [
    ("concentration", 1.0, "mg/kg", 1000.0, "µg/kg"),
    ("concentration", 5.0, "µg/kg", 5.0, "µg/kg"),
    ("concentration", 2.0, "ppb", 2.0, "µg/kg"),
    ("concentration", 1.0, "µg/L", 1.0, "µg/L"),
    ("ADI", 0.5, "mg/kg bw/day", 500.0, "µg/kg bw/day"),
    ("EDI", 3.0, "ng/kg bw/day", 0.003, "µg/kg bw/day"),
])
def test_harmonize_positive(variable, value, unit, exp_value, exp_unit):
    h = harmonize(variable, value, unit)
    assert h.error == ""
    assert h.unit == exp_unit
    assert h.value == pytest.approx(exp_value)


@pytest.mark.parametrize("variable,unit,error", [
    ("ADI", "NR", "E_UNIT_MISSING"),               # missing unit is never guessed
    ("ADI", "furlongs", "E_UNIT_UNKNOWN"),          # incorrect toxicological unit
    ("concentration", "mg/day", "E_UNIT_VARIABLE_MISMATCH"),   # an intake unit for a concentration
])
def test_harmonize_rejects(variable, unit, error):
    h = harmonize(variable, 1.0, unit)
    assert h.error == error
    assert h.value is None


@pytest.mark.parametrize("raw,kind,number,qualifier", [
    ("0.5", "numeric", 0.5, "="),
    ("<0.01", "numeric", 0.01, "<"),
    ("1,5", "numeric", 1.5, "="),
    ("ND", "nd", None, "NR"),
    ("NR", "text", None, "NR"),
    ("abc", "text", None, "NR"),
    ("0.1-0.5", "range", None, "NR"),
])
def test_parse_value(raw, kind, number, qualifier):
    p = parse_value(raw)
    assert (p.kind, p.number, p.qualifier) == (kind, number, qualifier)


def test_value_in_passage_requires_whole_token():
    assert value_in_passage("2.5", "the mean was 2.5 µg/kg")
    assert not value_in_passage("2.5", "the mean was 12.5 µg/kg")   # substring of another number
    assert not value_in_passage("2.5", "no number here")
