"""Ordinal grids of the methodology (§9-§11): exposure levels, 7x7 priority matrix, confidence rule."""
import numpy as np
import pytest

from ordinal_grid import PRIORITY_ABBR, EXPOSURE, SEVERITY, confidence, exposure_level, priority, sextiles


def test_matrix_corners_and_monotonicity():
    assert PRIORITY_ABBR[priority("A", "A′")] == "TE"      # labels are French in the published method
    assert PRIORITY_ABBR[priority("G", "G′")] == "TF"
    # Priority never decreases when severity or exposure increases (A = most severe)
    order = ["TE", "E", "ME", "M", "MF", "F", "TF"]
    for s in range(len(SEVERITY) - 1):
        for e in range(len(EXPOSURE)):
            a, b = priority(SEVERITY[s], EXPOSURE[e]), priority(SEVERITY[s + 1], EXPOSURE[e])
            assert order.index(PRIORITY_ABBR[a]) <= order.index(PRIORITY_ABBR[b])


@pytest.mark.parametrize("sev,exp", [("Z", "A′"), ("A", "Z"), ("NR", "NR")])
def test_priority_refuses_unknown_levels(sev, exp):
    assert priority(sev, exp) == "NR"          # rule D3: never a default class


def test_exposure_levels_follow_sextiles():
    p95 = list(np.linspace(0.001, 6, 60))
    th = sextiles(p95)
    assert exposure_level(0, th) == "G′"
    assert exposure_level(float("nan"), th) == "NR"
    assert exposure_level(max(p95) * 10, th) == "A′"
    assert exposure_level(min(p95), th) == "F′"


@pytest.mark.parametrize("dims,expected", [
    (("High", "High", "High"), "High"),
    (("High", "Moderate", "Moderate"), "Moderate"),
    (("Low", "High", "High"), "Low"),
    (("High", "Low", "Low"), "Low"),
    (("High", "Indeterminate", "High"), "Indeterminate"),
])
def test_confidence_rule(dims, expected):
    assert confidence(*dims) == expected
