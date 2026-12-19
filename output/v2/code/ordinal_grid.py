"""Ordinal grids of the integrated methodology, v2 (7 Oct. 2026, §7, §9–12). No numeric score is computed.

  Severity    ANSES categories A–G used as such (A most severe).                                         §7
  Exposure    A′–G′: G′ = P95 EDI of zero; positive P95 split at the empirical sextiles S1–S5 of the 365
              positive P95 of the Canadian master file (428 hazards), intervals open on the left.        §9
  Priority    7 × 7 matrix; the classes follow diagonal bands (equal ordinal weight of both axes).        §10
  Confidence  Reliability, Relevance, Consistency in {Low, Moderate, High, Indeterminate}; non-compensatory
              rule.                                                                                       §11
"""
from __future__ import annotations

import math

import numpy as np

SEVERITY = ["A", "B", "C", "D", "E", "F", "G"]
EXPOSURE = ["A′", "B′", "C′", "D′", "E′", "F′", "G′"]
# S5 > S4 > ... > S1, in µg/kg bw/day (methodology §9, table "Grille d'exposition")
SEXTILES = {"S1": 0.0000596844531, "S2": 0.000391517398, "S3": 0.00177370716, "S4": 0.00922580224, "S5": 0.0723605686}

PRIORITY = ["Très élevée", "Élevée", "Modérément élevée", "Modérée", "Modérément faible", "Faible", "Très faible"]
PRIORITY_ABBR = dict(zip(PRIORITY, ["TE", "E", "ME", "M", "MF", "F", "TF"]))
# methodology §10, rows = severity A..G, columns = exposure A′..G′
MATRIX = [
    ["TE", "E", "E", "ME", "ME", "M", "M"],
    ["E", "E", "ME", "ME", "M", "M", "MF"],
    ["E", "ME", "ME", "M", "M", "MF", "MF"],
    ["ME", "ME", "M", "M", "MF", "MF", "F"],
    ["ME", "M", "M", "MF", "MF", "F", "F"],
    ["M", "M", "MF", "MF", "F", "F", "TF"],
    ["M", "MF", "MF", "F", "F", "TF", "TF"],
]
ABBR_PRIORITY = {v: k for k, v in PRIORITY_ABBR.items()}


def sextiles(p95) -> dict:
    """Empirical sextiles of the positive P95 (numpy linear interpolation, the rule that reproduces §9)."""
    pos = np.asarray([p for p in p95 if p and p > 0], dtype=float)
    return dict(zip(SEXTILES, np.percentile(pos, [100 / 6, 200 / 6, 50, 400 / 6, 500 / 6])))


def exposure_level(p95: float, th: dict = SEXTILES) -> str:
    if p95 is None or (isinstance(p95, float) and math.isnan(p95)):
        return "NR"
    if p95 <= 0:
        return "G′"
    for level, s in zip(["F′", "E′", "D′", "C′", "B′"], ["S1", "S2", "S3", "S4", "S5"]):
        if p95 <= th[s]:
            return level
    return "A′"


def priority(severity: str, exposure: str) -> str:
    if severity not in SEVERITY or exposure not in EXPOSURE:
        return "NR"
    return ABBR_PRIORITY[MATRIX[SEVERITY.index(severity)][EXPOSURE.index(exposure)]]


def confidence(reliability: str, relevance: str, consistency: str) -> str:
    """§11. Precedence when a dimension is Indeterminate (not stated in §11, project rule): a Low verdict that
    already holds on the evaluated dimensions stands; otherwise any Indeterminate dimension gives Indeterminate."""
    dims = [reliability, relevance, consistency]
    if reliability == "Low" or dims.count("Low") >= 2:
        return "Low"
    if "Indeterminate" in dims or any(x not in ("Low", "Moderate", "High") for x in dims):
        return "Indeterminate"
    if reliability == "High" and "High" in (relevance, consistency) and "Low" not in dims:
        return "High"
    return "Moderate"
