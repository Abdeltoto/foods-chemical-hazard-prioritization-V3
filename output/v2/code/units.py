"""Unit and value parsing / harmonization for evidence records.

Canonical units:
  concentration in food (mass/mass)     µg/kg      (+ basis suffix: dw, ww, fat, TEQ)
  concentration in liquid (mass/vol)    µg/L
  dose rate (TRV, POD, EDI)             µg/kg bw/day
  intake without body weight            µg/day
  food consumption                      g/day  or  g/kg bw/day
  body weight                           kg
  occurrence rate                       %
  HQ, MOE                               unitless
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

NR = "NR"

MASS_UG = {"pg": 1e-6, "ng": 1e-3, "ug": 1.0, "mg": 1e3, "g": 1e6, "kg": 1e9}
VOLUME_L = {"ul": 1e-6, "ml": 1e-3, "cl": 1e-2, "dl": 1e-1, "l": 1.0}
TIME_DAYS = {"day": 1.0, "week": 7.0, "month": 30.0, "year": 365.0}
PPX_UG_PER_KG = {"ppm": 1e3, "ppb": 1.0, "ppt": 1e-3}
BASIS = {
    "dw": "dw", "dry weight": "dw", "dm": "dw", "dry matter": "dw",
    "ww": "ww", "wet weight": "ww", "fw": "ww", "fresh weight": "ww",
    "fat": "fat", "lipid": "fat", "lw": "fat", "lipid weight": "fat",
}
DAILY_BY_DEFINITION = {"ADI", "TDI", "ARfD", "RfD", "NOAEL", "LOAEL", "BMD", "BMDL", "POD", "EDI"}
WEEKLY_BY_DEFINITION = {"TWI", "PTWI"}
MONTHLY_BY_DEFINITION = {"PTMI"}
DOSE_VARIABLES = DAILY_BY_DEFINITION | WEEKLY_BY_DEFINITION | MONTHLY_BY_DEFINITION
CONC_VARIABLES = {"concentration", "MRL", "ML"}
UNITLESS_VARIABLES = {"HQ", "MOE"}
UNITLESS_RAW = {"", "nr", "-", "unitless", "dimensionless", "none", "n/a"}


def norm_text(s: str) -> str:
    """NFKC, unified micro sign, minus and dashes, collapsed whitespace."""
    t = unicodedata.normalize("NFKC", s or "")
    t = t.replace("μ", "µ").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    t = t.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", t).strip()


def squash(s: str) -> str:
    """Lowercase alphanumerics only, for verbatim-presence checks robust to layout."""
    return re.sub(r"[\W_]+", "", norm_text(s).lower())


# ---------------------------------------------------------------- values

@dataclass
class ParsedValue:
    kind: str            # numeric | nd | range | text
    number: float | None
    qualifier: str       # = < > <= >= ~ NR
    note: str = ""


ND_RE = re.compile(r"^(?:<\s*)?(?:lod|loq|nd|n\.d\.?|not detected|bdl|<dl|below lod|below loq|-)$", re.I)
SCI_RE = re.compile(r"^([+-]?\d+(?:[.,]\d+)?)\s*[x×*]\s*10\s*\^?\s*([+-]?\d+)$")


def _to_float(s: str) -> float | None:
    s = s.strip()
    m = SCI_RE.match(s)
    if m:
        return float(m.group(1).replace(",", ".")) * 10 ** int(m.group(2))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"[+-]?\d+,\d+", s):
        s = s.replace(",", ".")
    s = s.replace(" ", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_value(raw: str) -> ParsedValue:
    if raw is None or raw == NR:
        return ParsedValue("text", None, NR)
    t = norm_text(raw).replace("≤", "<=").replace("≥", ">=")
    t = re.sub(r"\s*%\s*$", "", t)
    if ND_RE.match(t):
        return ParsedValue("nd", None, "<" if t.startswith("<") else NR, "non-detect")
    qual = NR
    m = re.match(r"^(<=|>=|<|>|~|≈|ca\.?|approx\.?)\s*(.*)$", t, re.I)
    if m:
        q = m.group(1).lower()
        qual = {"≈": "~", "ca": "~", "ca.": "~", "approx": "~", "approx.": "~"}.get(q, q)
        t = m.group(2)
        if ND_RE.match(t):
            return ParsedValue("nd", None, qual, "non-detect")
    note = ""
    pm = re.match(r"^(.+?)\s*±\s*.+$", t)
    if pm:
        t = pm.group(1)
        note = "± part not kept; record sd as a separate record"
    if re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?\s*-\s*\d+(?:[.,]\d+)?", t) or " to " in t.lower():
        return ParsedValue("range", None, qual, "range must be split into min and max records")
    num = _to_float(t)
    if num is None:
        return ParsedValue("text", None, qual)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", t.strip()):
        note = "comma read as thousands separator; verify against the document's decimal convention"
    return ParsedValue("numeric", num, qual if qual != NR else "=", note)


def value_in_passage(value_raw: str, passage: str) -> bool:
    """True if the written value appears in the passage as a whole number token."""
    v = norm_text(value_raw).replace("≤", "<=").replace("≥", ">=")
    p = norm_text(passage).replace("≤", "<=").replace("≥", ">=")
    toks = [re.escape(ch) for ch in v.replace(" ", "")]
    pattern = r"(?<![\d.,])" + r"\s*".join(toks) + r"(?![\d])"
    return re.search(pattern, p, re.I) is not None


# ---------------------------------------------------------------- units

@dataclass
class UnitParse:
    numerator: str              # mass key, 'ppx', 'percent', 'unitless'
    num_factor: float           # to µg (mass) or µg/kg (ppx)
    tags: list[str]             # TEQ etc.
    den_mass_kg: float | None   # matrix mass in kg
    den_volume_l: float | None
    den_bw: bool
    den_time_days: float | None
    den_kg_plain: bool          # '/kg' with no bw marker (dose units often omit bw)
    basis: str                  # dw / ww / fat / ''
    per_person: bool
    glyph_fix: bool = False     # 'lg' read as 'µg' (PDF font encoding of µ as l)


GLYPH_LG_RE = re.compile(r"(?<![a-z])lg(?=\s*(?:/|\s[a-z]|$))")
GLYPH_NOTE = "'lg' read as 'µg' (PDF font maps µ to l)"


def _prep_unit(raw: str) -> str:
    s = norm_text(raw).lower()
    s = GLYPH_LG_RE.sub("ug", s)
    s = s.replace("µ", "u").replace("mcg", "ug")
    s = re.sub(r"b\s*\.\s*w\s*\.?", "bw", s)
    s = re.sub(r"body\s*w(?:eigh)?t\.?", "bw", s)
    s = re.sub(r"\bper\b", "/", s)
    s = re.sub(r"\(([^)]*)\)", r" \1 ", s)
    s = re.sub(r"([a-z]+)\s*\^?\s*-\s*1\b", r"/\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


TIME_WORDS = {
    "day": "day", "days": "day", "d": "day", "24h": "day", "24 h": "day",
    "week": "week", "weeks": "week", "wk": "week", "w": "week",
    "month": "month", "months": "month", "mo": "month",
    "year": "year", "years": "year", "yr": "year", "y": "year", "a": "year",
}


def parse_unit(raw: str) -> UnitParse | None:
    if raw is None or raw == NR:
        return None
    glyph = bool(GLYPH_LG_RE.search(norm_text(raw).lower()))
    up = _parse_unit(raw)
    if up is not None:
        up.glyph_fix = glyph
    return up


def _parse_unit(raw: str) -> UnitParse | None:
    s = _prep_unit(raw)
    if s in UNITLESS_RAW:
        return UnitParse("unitless", 1.0, [], None, None, False, None, False, "", False)
    if s in ("%", "percent", "per cent"):
        return UnitParse("percent", 1.0, [], None, None, False, None, False, "", False)
    basis = ""
    for k in sorted(BASIS, key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", s):
            basis = BASIS[k]
            s = re.sub(rf"(?<![a-z]){re.escape(k)}(?![a-z])", " ", s)
    tags = []
    if re.search(r"\bteq\b|who-?teq|\bteq\b", s):
        tags.append("TEQ")
        s = re.sub(r"(?:who-?)?\bteq\b(?:\d+)?", " ", s)
    parts = [p.strip() for p in s.split("/")]
    parts = [p for p in parts if p]
    if not parts:
        return None
    num = parts[0].split()
    if len(num) != 1:
        num = [w for w in num if w in MASS_UG or w in PPX_UG_PER_KG]
        if len(num) != 1:
            return None
    n = num[0]
    if n in PPX_UG_PER_KG and len(parts) == 1:
        return UnitParse("ppx", PPX_UG_PER_KG[n], tags, None, None, False, None, False, basis, False)
    if n not in MASS_UG:
        return None
    up = UnitParse(n, MASS_UG[n], tags, None, None, False, None, False, basis, False)
    for part in parts[1:]:
        words = part.split()
        i = 0
        while i < len(words):
            w = words[i]
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if w in ("person", "capita", "individual", "child", "adult", "serving"):
                up.per_person = True
            elif w == "bw":
                up.den_bw = True
                if up.den_mass_kg == 1.0 and up.den_kg_plain:
                    up.den_mass_kg, up.den_kg_plain = None, False
            elif w in MASS_UG and w in ("mg", "g", "kg"):
                kg = MASS_UG[w] / 1e9
                if nxt == "bw" or w + nxt == "kgbw":
                    up.den_bw = True
                    if w != "kg":
                        return None
                    i += 1
                elif w == "kgbw":
                    up.den_bw = True
                elif up.den_mass_kg is None and not up.den_bw:
                    up.den_mass_kg = kg
                    up.den_kg_plain = w == "kg"
                else:
                    return None
            elif w == "kgbw":
                up.den_bw = True
            elif w in VOLUME_L:
                if up.den_volume_l is not None:
                    return None
                up.den_volume_l = VOLUME_L[w]
            elif w in TIME_WORDS or (w + " " + nxt) in TIME_WORDS:
                key = TIME_WORDS.get(w) or TIME_WORDS[w + " " + nxt]
                if up.den_time_days is not None:
                    return None
                up.den_time_days = TIME_DAYS[key]
            else:
                return None
            i += 1
    return up


@dataclass
class Harmonized:
    value: float | None
    unit: str
    note: str
    error: str = ""   # E_UNIT_* code when the unit cannot be used for this variable


def _basis_suffix(up: UnitParse) -> str:
    bits = [b for b in (up.basis,) if b]
    return f" ({', '.join(bits)})" if bits else ""


def harmonize(variable: str, value: float | None, unit_raw: str) -> Harmonized:
    """Convert a parsed value to the canonical unit of its variable.

    Returns error E_UNIT_MISSING / E_UNIT_UNKNOWN / E_UNIT_VARIABLE_MISMATCH when not possible.
    """
    h = _harmonize(variable, value, unit_raw)
    up = parse_unit(unit_raw) if unit_raw not in (None, NR) else None
    if up is not None and up.glyph_fix and not h.error:
        h.note = f"{GLYPH_NOTE}; {h.note}" if h.note else GLYPH_NOTE
    return h


def _harmonize(variable: str, value: float | None, unit_raw: str) -> Harmonized:
    if variable in UNITLESS_VARIABLES:
        up = parse_unit(unit_raw) if unit_raw not in (None, NR) else None
        if unit_raw not in (None, NR) and (up is None or up.numerator != "unitless"):
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        return Harmonized(value, "unitless", "ratio, no conversion")
    if variable == "occurrence_rate":
        up = parse_unit(unit_raw) if unit_raw not in (None, NR) else None
        if up is None or up.numerator != "percent":
            return Harmonized(None, NR, "", "E_UNIT_MISSING" if unit_raw in (None, NR) else "E_UNIT_VARIABLE_MISMATCH")
        return Harmonized(value, "%", "no conversion")
    if unit_raw in (None, NR):
        return Harmonized(None, NR, "", "E_UNIT_MISSING")
    up = parse_unit(unit_raw)
    if up is None:
        return Harmonized(None, NR, "", "E_UNIT_UNKNOWN")
    tag = (" " + " ".join(up.tags)) if up.tags else ""
    v = value

    if variable in CONC_VARIABLES:
        if up.numerator == "ppx":
            return Harmonized(None if v is None else v * up.num_factor, f"µg{tag}/kg{_basis_suffix(up)}", f"{unit_raw} = mass fraction")
        if up.numerator not in MASS_UG or up.den_bw or up.den_time_days or up.per_person:
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        if up.den_mass_kg is not None and up.den_volume_l is None:
            return Harmonized(None if v is None else v * up.num_factor / up.den_mass_kg, f"µg{tag}/kg{_basis_suffix(up)}", "mass/mass")
        if up.den_volume_l is not None and up.den_mass_kg is None:
            return Harmonized(None if v is None else v * up.num_factor / up.den_volume_l, f"µg{tag}/L", "mass/volume")
        return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")

    if variable in DOSE_VARIABLES:
        if up.numerator not in MASS_UG or up.den_volume_l is not None or up.basis:
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        notes = []
        bw = up.den_bw
        if not bw and up.den_kg_plain and up.den_mass_kg == 1.0:
            bw = True
            notes.append("'/kg' read as per kg body weight (dose unit)")
        if not bw:
            if up.per_person or up.den_mass_kg is None:
                if variable == "EDI" and up.den_time_days:
                    days = up.den_time_days
                    return Harmonized(None if v is None else v * up.num_factor / days, f"µg{tag}/day",
                                      "intake per person; not divided by body weight")
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        days = up.den_time_days
        if days is None:
            if variable in WEEKLY_BY_DEFINITION:
                days = 7.0
                notes.append("weekly by definition of the TRV")
            elif variable in MONTHLY_BY_DEFINITION:
                days = 30.0
                notes.append("monthly by definition of the TRV")
            else:
                days = 1.0
                notes.append("per day by definition of the variable")
        if days != 1.0:
            notes.append(f"divided by {days:g} to express per day")
        return Harmonized(None if v is None else v * up.num_factor / days, f"µg{tag}/kg bw/day", "; ".join(notes) or "no time conversion")

    if variable == "consumption":
        if up.numerator not in MASS_UG or up.den_volume_l is not None:
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        days = up.den_time_days
        if days is None:
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        grams = None if v is None else v * up.num_factor / 1e6 / days
        if up.den_bw or (up.den_kg_plain and up.den_mass_kg == 1.0):
            return Harmonized(grams, "g/kg bw/day", "food mass per kg body weight per day")
        if up.den_mass_kg is None:
            return Harmonized(grams, "g/day", "food mass per person per day")
        return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")

    if variable == "body_weight":
        if up.numerator not in MASS_UG or up.den_mass_kg or up.den_volume_l or up.den_time_days or up.den_bw:
            return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")
        return Harmonized(None if v is None else v * up.num_factor / 1e9, "kg", "mass")

    return Harmonized(None, NR, "", "E_UNIT_VARIABLE_MISMATCH")


def close(a: float, b: float, rel: float = 1e-6) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-15)
