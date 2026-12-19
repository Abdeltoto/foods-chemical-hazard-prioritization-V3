"""Secondary evidence sources shared by T5–T7, each joined to the T3 substance_id.

- Chemi (trie/data/chemi_effects_24aug.csv): TDI/RfD/ADI, POD, critical effect, IARC class, food category.
  Joined through `substances.chemi_name` (the dictionary was built from this file in T3).
- FDA TDS sample results (data/tds_samples.parquet, built by tds_cache.py): analyte names resolved with
  the T3 dictionary (`resolve`), never by fuzzy matching. The map is written to data/tds_analyte_map.csv.
"""
from __future__ import annotations

import re

import pandas as pd

from paths_v2 import DATA, ROOT
from schema_def import NR
from substance_matcher import Dictionary, resolve

CHEMI_FILE = ROOT / "trie" / "data" / "chemi_effects_24aug.csv"


def chemi_by_sid() -> pd.DataFrame:
    s = pd.read_csv(DATA / "substances.csv", encoding="utf-8-sig")
    s = s[s["in_chemi"] & (s["chemi_name"] != NR)][["substance_id", "chemi_name"]]
    c = pd.read_csv(CHEMI_FILE, encoding="utf-8-sig")
    out = s.merge(c, left_on="chemi_name", right_on="chemical", how="inner")
    for col in ("tdi_rfd_adi", "pod", "oral_slope_factor"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out["iarc_from_chemi"] = out["iarc_from_chemi"].astype(str).str.strip().replace({"nan": NR})
    return out.drop_duplicates("substance_id")


TOTAL_RE = re.compile(r"(?i),?\s*\(?total\)?$")
PAREN_RE = re.compile(r"\s*\(([^)]*)\)\s*")


def resolve_analyte(d: Dictionary, analyte: str) -> tuple[str, str]:
    """(substance_id, how) for a TDS analyte name; (NR, reason) when not resolved without guessing."""
    tries = [("exact", analyte)]
    base = TOTAL_RE.sub("", analyte).strip()
    if base != analyte:
        tries.append(("total_stripped", base))
    m = PAREN_RE.search(base)
    if m:
        tries.append(("parenthesis_removed", PAREN_RE.sub(" ", base).strip()))
        tries.append(("parenthesis_content", m.group(1).strip()))
    for how, name in tries:
        r = resolve(d, name)
        if r["substance_id"] != NR and not r["ambiguity_flag"]:
            return r["substance_id"], how
    return NR, "not_in_dictionary"


def tds_analyte_map(d: Dictionary, analytes) -> pd.DataFrame:
    rows = []
    for a in sorted(set(analytes)):
        sid, how = resolve_analyte(d, a)
        rows.append({"analyte": a, "substance_id": sid, "how": how,
                     "canonical_name": d.subs.loc[sid, "canonical_name"] if sid != NR else NR})
    m = pd.DataFrame(rows)
    m.to_csv(DATA / "tds_analyte_map.csv", index=False, encoding="utf-8-sig")
    return m
