"""T4a — Deterministic extraction of evidence records from table grids (§5).

Input : tables.parquet (ruled grids, T1) and tables_caption_anchored.parquet (grids under a caption, T1b),
        quality 'ok' only, canonical documents only; T3 dictionary; pages.parquet for abbreviation definitions.
Output: output/v2/data/t4_table_records.jsonl   one evidence record per table value (T2 schema)
        output/v2/reports/t4_tables_report.json  counts and skip reasons

Each value cell is read with four levels of context, from the most to the least specific:
row labels, column header, section row (a row with labels only), table caption.
Every attribute (substance, food, population, variable, unit, statistic) is taken from the most specific
level that names it. A record is written only when substance, variable and unit are unambiguous and the
unit is compatible with the variable. Food and population are set to NR when the levels disagree.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import pandas as pd
import pyarrow.parquet as pq

from food_lexicon import FOOD_INDEX, POP_INDEX, find_terms, is_non_food
from paths_v2 import DATA, REPORTS
from schema_def import NR, POD_VARIABLES, LIMIT_VARIABLES, TRV_VARIABLES, nr_record
from substance_matcher import MEMBER_CODE_RE, Dictionary, adjudicate, tokenize
from units import harmonize, norm_text, parse_unit, parse_value
from validate_records import CONTEXT_SEP, fill_derived

EXTRACTOR = "t4_tables rule-set 1.1"
OUT_FILE = DATA / "t4_table_records.jsonl"
MAX_HEADER_ROWS = 4

# ------------------------------------------------------------------ cell values

NUM = r"\d+(?:[.,]\d+)?(?:\s*[x×]\s*10\s*-?\s*\d+|[eE][-+]?\d+)?"
MISSING_RE = re.compile(r"^(?:-|—|–|na|n\.a\.?|nr|n\.r\.|ns|n/a|\.\.\.|…|/|nc|nq)$", re.I)
ND_CELL_RE = re.compile(r"^(?:nd|n\.d\.?|<\s*lod|<\s*loq|<\s*dl|<\s*mdl|bdl|bql|not detected)$", re.I)
SINGLE_RE = re.compile(rf"^(?:<=|>=|<|>|≤|≥|~)?\s*{NUM}(?:\s*±\s*{NUM})?$")
RANGE_RE = re.compile(rf"^({NUM})\s*[-–]\s*({NUM})$")
CENTRAL_RANGE_RE = re.compile(rf"^({NUM})\s*\(\s*({NUM})\s*[-–]\s*({NUM})\s*\)$")
NUM_PAREN_RE = re.compile(rf"^[<>]?\s*{NUM}\s*\(")
FOOTNOTE_RE = re.compile(r"(?<=\d)\s?(?:[a-h]|[*†‡§#]{1,3})$")


def clean_cell(s: str) -> str:
    t = norm_text(s)
    return FOOTNOTE_RE.sub("", t).strip()


def classify_cell(raw: str):
    """None (no value), ('nd', raw), ('single', raw), ('range', a, b) or ('central_range', a, b, c)."""
    t = clean_cell(raw)
    if not t or MISSING_RE.match(t):
        return None
    if ND_CELL_RE.match(t):
        return ("nd", t)
    if SINGLE_RE.match(t):
        return ("single", t)
    m = RANGE_RE.match(t)
    if m:
        a, b = parse_value(m.group(1)).number, parse_value(m.group(2)).number
        return ("range", m.group(1), m.group(2)) if a is not None and b is not None and a <= b else None
    m = CENTRAL_RANGE_RE.match(t)
    if m:
        return ("central_range", m.group(1), m.group(2), m.group(3))
    return None


def is_int_cell(raw: str) -> int | None:
    t = clean_cell(raw)
    return int(t) if re.fullmatch(r"\d{1,6}", t) else None

# ------------------------------------------------------------------ variables, statistics, units

VAR_PATTERNS: list[tuple[str, re.Pattern]] = [(v, re.compile(p)) for v, p in [
    ("PTWI", r"\bPTWI\b|provisional tolerable weekly intake"),
    ("PTMI", r"\bPTMI\b|provisional tolerable monthly intake"),
    ("TWI", r"\bTWI\b|tolerable weekly intake"),
    ("TDI", r"\b(?:PM)?TDI\b|tolerable daily intake"),
    ("ADI", r"\bADI\b|acceptable daily intake"),
    ("ARfD", r"\bARfD\b|acute reference dose"),
    ("RfD", r"\bRfDo?\b|oral reference dose|\breference dose"),
    ("NOAEL", r"\bNOAELs?\b"),
    ("LOAEL", r"\bLOAELs?\b"),
    ("BMDL", r"\bBMDL(?:\d+)?\b"),
    ("BMD", r"\bBMD(?:\d+)?\b"),
    ("MOE", r"\bMOEs?\b|margins? of exposure"),
    ("MRL", r"\bMRLs?\b|\bCXLs?\b|maximum residue limits?"),
    ("ML", r"\bMLs?\b|(?i:maximum (?:permissible |permitted |allowable |\(?residue\)? )?(?:levels?|limits?)|permissible (?:limits?|levels?)|"
           r"regulatory limits?|authori[sz]ed|legal limits?)"),
    ("STMR", r"\bSTMRs?\b|supervised trials? median residue"),
    ("HR", r"\bHRs?\b(?=.*(?:mg|µg|ug)\s*/?\s*kg)|highest residue"),
    ("consumption", r"(?i)\bconsumption\b|food intake|\bconsumed\b"),
    ("HQ", r"\bT?HQs?\b|(?i:hazard quotients?)"),
    ("EDI", r"\bEDIs?\b|\bEDD\b|\bEWI\b|(?i:estimated (?:daily|weekly) intakes?|dietary (?:intakes?|exposures?)|daily intakes?|\bexposures?\b|\bintakes?\b)"),
    ("occurrence_rate", r"(?i)positive samples|%\s*positive|positive\s*\(%\)|detection (?:rate|frequency)|frequency of detection|\bincidence\b|\bprevalence\b|occurrence\s*\(%\)|%\s*[>≥]\s*LO[DQ]|detected\s*\(%\)|contaminated samples\s*\(%\)"),
    ("body_weight", r"(?i)\bbody weight\b(?!\s*/)"),
    ("concentration", r"(?i)\bconcentrations?\b|\bconc\.|\bcontents?\b|\blevels?\b|\bresidues?\b|\bamounts?\b"),
]]
EXCLUDE_CONC_RE = re.compile(r"(?i)spik|fortif|recover|calibrat|linearit|\bLO[DQ]s?\b|limits? of (?:detection|quantification)|"
                             r"detection limit|quantification limit|\bstandards?\b|\badded\b|\bRSD|\bCV\b|validation|"
                             r"guideline|permissible|maximum (?:residue )?(?:level|limit)|\bMRLs?\b|\bMLs?\b|reference value|"
                             r"\bdose\b|\bdoses\b|treatment|exposure group|\bmg/kg bw\b")
METHOD_CAPTION_RE = re.compile(r"(?i)spik|fortif|recover|calibrat|linearit|validation|analytical (?:method|performance)|"
                               r"mrm|transitions?|retention time|instrument|chromatograph|mass spectr|\bLO[DQ]s?\b.*\bLO[DQ]s?\b|"
                               r"regression|linear models?|correlation|coefficients?|odds ratio|\blog\s?10\b|log-transformed|"
                               r"processing factors?|conversion factors?|\bp-values?\b")
LOG_UNIT_RE = re.compile(r"(?i)\blog\s?(?:10)?\s*\(|\bln\s*\(")
STOP = {"value", "values", "total", "samples", "sample", "of", "in", "the", "and", "or", "for", "per", "by", "all", "data",
        "result", "results", "estimated", "calculated", "comment", "comments", "bound", "lower",
        "upper", "middle", "dw", "ww", "fw", "fresh", "dry", "wet", "weight", "basis", "bw", "body", "day", "d", "kg", "mg",
        "ug", "g", "l", "ml", "dl", "ppm", "ppb", "unit", "units", "from", "food", "foods", "chronic", "acute",
        "se", "sem", "mean", "average", "with", "as", "a", "an", "to", "at", "on", "is", "are", "group", "groups",
        "matrix", "commodity", "commodities", "type", "product", "products", "item", "items", "category", "level",
        "contamination", "occurrence", "analysed", "analyzed", "detected", "found", "expressed", "week", "month", "x",
        "teq", "who", "person", "capita", "base", "matter", "content", "lipid", "fat", "individual", "range", "max", "min",
        "lb", "ub", "mb", "risk", "assessment", "input", "eu", "codex", "proposed", "current", "existing", "lg", "mcg"}
ECOTOX_RE = re.compile(r"(?i)\bPEC|\bNOECs?\b|\bNOELs?\b|\b[LE][CDR]\s?-?50\b|\bE[brC]C\s?50|\bEbC|\bErC|\bTERs?\b|toxicity|"
                       r"end[- ]?points?|aquatic|daphnia|algae\s+(?:acute|chronic|growth)|earthworms?|\bbees?\b|\bbirds?\b|"
                       r"\bmammals?\b|groundwater|surface water|\bsoils?\b|sediments?|leaching|\bFOCUS\b|spray drift|buffer|"
                       r"\brats?\b|\bmice\b|\bmouse\b|\bdogs?\b|\brabbits?\b|\bhens?\b|\bgoats?\b|\bcows?\b|\blactating\b|"
                       r"\bmetabolism\b|\bDT50\b|\bKoc\b|half-?life|application rate|\bg a\.?s\.?/ha|\bkg a\.?s\.?/ha|"
                       r"\bmg a\.?s\.?|\bµg a\.?s\.?|\bLOAEL|\bNOAEL|percolat|leachat|lysimeter|dietary burden")
ECO_ONLY_RE = re.compile(r"(?i)\bbirds?\b|earthworms?|\bbees?\b|aquatic|daphnia|\bTERs?\b|\bPEC|\bDFI\b|\bmammals?\b|"
                         r"dietary burden|livestock|\bherbivorous\b|\binsectivorous\b")
SKIP_COL_RE = re.compile(r"(?i)\bLO[DQ]s?\b|limits? of (?:detection|quantification)|recover|\bRSD|\bCV\b|\byears?\b|"
                         r"\breferences?\b|\bref\.?\b|\bcountry\b|\bmethod\b|r\s*2\b|\bslope\b|\bm/z\b|\bt\s*r\b|\bcodes?\b|"
                         r"uncertainty factor|\bUF\b|cramer|\bnumber of\b|\bno\.? of\b|\bfrequency\b|\bratio\b")
N_COL_RE = re.compile(r"(?i)^\s*(?:n|no\.?|number(?: of (?:tested |analy[sz]ed )?samples)?|no\. of samples|sample size|samples?\s*\(n\)|"
                      r"n\s*\(samples\)|number of samples analy[sz]ed|total samples)\s*$")
NPOS_COL_RE = re.compile(r"(?i)^\s*(?:n\s*)?(?:positive|positives|detected|n\s*>\s*LO[DQ]|n\s*positive|no\.? positive|"
                         r"number of positive)\s*(?:samples)?\s*$")
STAT_PATTERNS: list[tuple[str, re.Pattern]] = [(s, re.compile(p)) for s, p in [
    ("gm", r"(?i)geometric mean|\bGM\b"),
    ("P97.5", r"(?i)\bP\s?97\.5\b|97\.5(?:th)?\s*(?:percentile|perc\.?|%ile)"),
    ("P95", r"(?i)\bP\s?95\b|95(?:th)?\s*(?:percentile|perc\.?|%ile)"),
    ("P90", r"(?i)\bP\s?90\b|90(?:th)?\s*(?:percentile|perc\.?|%ile)"),
    ("P99", r"(?i)\bP\s?99\b|99(?:th)?\s*(?:percentile|perc\.?|%ile)"),
    ("P50", r"(?i)\bP\s?50\b|50(?:th)?\s*(?:percentile|perc\.?|%ile)"),
    ("median", r"(?i)\bmedian\b"),
    ("mean", r"(?i)\bmean\b|\baverage\b|\bAM\b|\bavg\.?"),
    ("max", r"(?i)\bmax(?:imum)?\b\.?|\bhighest\b"),
    ("min", r"(?i)\bmin(?:imum)?\b\.?|\blowest\b"),
    ("sd", r"\bS\.?D\.?\b|(?i:standard deviation)"),
    ("range", r"(?i)\brange\b"),
]]
ND_TREAT = [("lower_bound", re.compile(r"\bLB\b|(?i:lower[- ]bound)")), ("upper_bound", re.compile(r"\bUB\b|(?i:upper[- ]bound)")),
            ("middle_bound", re.compile(r"\bMB\b|(?i:middle[- ]bound|medium[- ]bound)"))]
MODEL = [("probabilistic", re.compile(r"(?i)probabilistic|monte[- ]carlo")), ("deterministic", re.compile(r"(?i)deterministic|point estimate"))]
SINGLE_VALUE_VARS = TRV_VARIABLES | POD_VARIABLES | LIMIT_VARIABLES
DATA_TYPE = {**{v: "regulatory" for v in TRV_VARIABLES | LIMIT_VARIABLES}, "NOAEL": "measured", "LOAEL": "measured",
             "BMD": "modelled", "BMDL": "modelled", "POD": "modelled", "concentration": "measured",
             "occurrence_rate": "measured", "consumption": "measured", "body_weight": "measured",
             "EDI": "modelled", "HQ": "modelled", "MOE": "modelled"}
POP_VARS = {"EDI", "consumption", "body_weight", "HQ", "MOE"}
MASS_START_RE = re.compile(r"(?<![A-Za-z])(?:pg|ng|µg|ug|mcg|lg|mg|g|ppm|ppb|ppt)(?![A-Za-z])")
UNIT_END_RE = re.compile(r"(?=[\s,;)\]]|$)")


def detect_variables(text: str) -> list[str]:
    t, found = norm_text(text), []
    for v, rx in VAR_PATTERNS:
        if rx.search(t):
            found.append(v)
            t = rx.sub(" ", t)
    return found


def detect_stats(text: str) -> set[str]:
    t, found = norm_text(text), set()
    for s, rx in STAT_PATTERNS:
        if rx.search(t):
            found.add(s)
            t = rx.sub(" ", t)
    return found


def find_units(text: str) -> list[str]:
    """Verbatim unit strings: longest span starting at a mass word that units.parse_unit accepts with a denominator."""
    t = norm_text(text)
    out = []
    for m in MASS_START_RE.finditer(t):
        if m.group(0).startswith("pp"):
            out.append(m.group(0))
            continue
        window = t[m.start():m.start() + 48]
        best = None
        for e in UNIT_END_RE.finditer(window):
            cand = window[:e.start()].strip().rstrip(".")
            if not cand:
                continue
            up = parse_unit(cand)
            if up is None:
                continue
            has_den = up.numerator == "ppx" or up.den_mass_kg or up.den_volume_l or up.den_bw or up.den_time_days or up.per_person
            if has_den:
                best = cand
        if best:
            out.append(best)
    if re.search(r"%", t):
        out.append("%")
    return out


def first_level(levels, fn):
    """Return (value, level_name) from the first level where fn(text) is non-empty."""
    for name, text in levels:
        if text:
            v = fn(text)
            if v:
                return v, name
    return None, None

# ------------------------------------------------------------------ grids

def build_grid(g: pd.DataFrame):
    n_rows, n_cols = int(g["row"].max()) + 1, int(g["col"].max()) + 1
    grid = [[""] * n_cols for _ in range(n_rows)]
    for r, c, t in zip(g["row"], g["col"], g["text_raw"]):
        grid[int(r)][int(c)] = (t or "").strip()
    return grid


def split_header(grid) -> int:
    n = 0
    for row in grid[:MAX_HEADER_ROWS]:
        if any(classify_cell(x) or NUM_PAREN_RE.match(clean_cell(x)) for x in row[1:]):
            break
        n += 1
    return n


def column_roles(grid, h: int):
    n_cols = len(grid[0])
    label, value = set(), set()
    for c in range(n_cols):
        cells = [grid[r][c] for r in range(h, len(grid)) if grid[r][c]]
        if not cells:
            continue
        nv = sum(classify_cell(x) is not None for x in cells)
        if all(re.fullmatch(r"\d{5,}", clean_cell(x)) for x in cells):
            label.add(c)
        elif nv / len(cells) >= 0.5:
            value.add(c)
        elif (len(cells) - nv) / len(cells) >= 0.6 and not all(is_int_cell(x) is not None for x in cells):
            label.add(c)
    return label, value


def header_segments(grid, h: int, c: int) -> list[str]:
    segs = []
    for r in range(h):
        cell = grid[r][c]
        if not cell and r < h - 1:
            k = c - 1
            while k >= 0 and not grid[r][k]:
                k -= 1
            cell = grid[r][k] if k >= 0 else ""
        if cell and cell not in segs:
            segs.append(cell)
    return segs

# ------------------------------------------------------------------ worker

_D: Dictionary | None = None


def _init() -> None:
    global _D
    _D = Dictionary.load(DATA)


def _substances(d: Dictionary, text_mentions: dict[str, list], strings: list[str]) -> list[tuple[str, str, str]]:
    """Distinct accepted substances (id, surface, ambiguity note) named in these strings; related ids count once."""
    out: list[tuple[str, str, str]] = []
    for s in strings:
        for m in text_mentions.get(s, []):
            if len(s) <= 40 and _modified(s, m):
                continue
            if m.accepted and m.ambiguity_note.startswith("isomer prefix"):
                continue
            if m.accepted and not any(d.related(m.substance_id, x[0]) for x in out):
                out.append((m.substance_id, m.surface, m.ambiguity_note if m.ambiguity_flag else ""))
    return out


WORD_RE = re.compile(r"[^\W\d_]{2,}")
PREV_WORD_RE = re.compile(r"([^\W\d_]{3,})\s*$")
MODIFIER_OK = STOP | {"total", "free", "sum", "dietary", "daily", "estimated", "residual", "measured", "inorganic",
                      "organic", "maximum", "minimum", "median"}


def _modified(cell: str, m) -> bool:
    """'Sulfuryl fluoride', 'Methyl bromide' in a label cell: the matched name is part of another substance name."""
    pm = PREV_WORD_RE.search(cell[:m.start])
    if not pm:
        return False
    w = pm.group(1)
    return w.lower() not in MODIFIER_OK and not find_terms(w, FOOD_INDEX) and not find_terms(w, POP_INDEX)


def header_residue(d: Dictionary, mentions, col_segs: list[str]) -> list[str]:
    """Words of the column header that no rule explains (not a unit, variable, statistic, substance, food,
    population or stop word). A non-empty residue means the column has a meaning the rules cannot read."""
    text = norm_text(" ".join(col_segs))
    for u in find_units(text):
        text = text.replace(u, " ")
    for _v, rx in VAR_PATTERNS:
        text = rx.sub(" ", text)
    for _s, rx in STAT_PATTERNS:
        text = rx.sub(" ", text)
    for _k, rx in ND_TREAT + MODEL:
        text = rx.sub(" ", text)
    for s in col_segs:
        for m in mentions.get(s, []):
            if m.accepted:
                text = text.replace(norm_text(m.surface), " ")
    for idx in (FOOD_INDEX, POP_INDEX):
        for surf, _c, _s, _e in find_terms(text, idx):
            text = text.replace(surf, " ")
    return [w for w in WORD_RE.findall(text) if w.lower() not in STOP]


# Commodity codes of Annex I to Regulation (EC) No 396/2005 (as amended by Reg. (EU) 2018/62), written with or
# without the leading zero: the first digits give the product group.
EU_CODE_RE = re.compile(r"^(0?\d{6}|1\d{6})(?:\s+(\S.*))?$", re.S)
EU_GROUP = {"01": "fruit", "02": "vegetables", "03": "legumes", "04": "nuts_seeds", "05": "cereals",
            "06": "coffee_tea_cocoa", "07": "other", "08": "spices_herbs", "09": "vegetables", "11": "fish_seafood",
            "12": "animal_feed"}
EU_SUBGROUP = {"0120": "nuts_seeds", "0256": "spices_herbs", "0402": "fruit", "1010": "meat", "1020": "dairy",
               "1030": "eggs", "1040": "sugar_confectionery", "1050": "meat", "1060": "other", "1070": "meat"}


def eu_code_category(code: str) -> str | None:
    c = code.zfill(7)
    if not c.endswith("0"):
        return None
    return EU_SUBGROUP.get(c[:4]) or EU_GROUP.get(c[:2])


def _food_terms(text: str):
    return [t for t in find_terms(text, FOOD_INDEX) if not re.search(r"[A-Z]", t[0][1:]) and t[1] != "other"]


REMARK_RE = re.compile(r"(?i)\d\s*(?:mg|µg|ug)\b|=|\b(?:trials?|support(?:ed|ing|s)?|residues?|data|derived?|GAPs?|"
                       r"complian(?:t|ce)|expected|proposals?|sufficient)\b")


def limit_commodity(row_cells: list[str], chem_surface: str, carried: str, lead_cell: str = ""):
    """Commodity of a limit (MRL, ML) when the term rules found none: (food_raw, food_category, note, level).

    1. a row label holding an Annex I commodity code: the name that follows the code, category from the code;
    2. otherwise the label of the leftmost label column, or of the vertically merged cell above it, if it names a
       food, as written (a limit applies to the commodity as listed, e.g. « Rye and barley »);
    3. otherwise the one other row label that names a food and is not a remark (trial results, values, « = »).
    The category is set when all the food terms of the label share one."""
    chem = chem_surface.lower()
    for i, cell in enumerate(row_cells):
        m = EU_CODE_RE.match(cell.strip())
        if not m or eu_code_category(m.group(1)) is None:
            continue
        name = m.group(2) or (row_cells[i + 1] if i + 1 < len(row_cells) else "")
        name = " ".join(name.split())
        if name and chem not in name.lower() and re.search(r"[^\W\d_]{3,}", name):
            return name, eu_code_category(m.group(1)), "", "row"

    def as_commodity(cell: str, level: str, note: str = ""):
        cats = {t[1] for t in _food_terms(cell)}
        cat = cats.pop() if len(cats) == 1 else NR
        if cat == NR:
            note = "; ".join(x for x in (note, "commodity as written in the row label; several food categories") if x)
        return " ".join(cell.split()), cat, note, level

    ok = lambda c: c and len(c) <= 200 and chem not in c.lower() and not REMARK_RE.search(c) and _food_terms(c)
    if ok(lead_cell):
        return as_commodity(lead_cell, "row")
    if not lead_cell and ok(carried):
        return as_commodity(carried, "carried", "commodity from the merged row label above")
    cands = [c for c in row_cells if ok(c)]
    if len(cands) == 1:
        return as_commodity(cands[0], "row")
    return NR, NR, "", None


def _single_category(terms):
    """One food (or population) only: same category and the same written term."""
    cats = {c for _, c, _, _ in terms}
    surfaces = {s.lower() for s, _, _, _ in terms}
    if len(cats) == 1 and len(surfaces) == 1:
        return terms[0][0], cats.pop()
    return None


def extract_doc(args):
    doc_id, year, doc_text, tables = args
    d = _D
    skip = Counter()
    records = []
    # 1. substance mentions in every label/header/caption string of the document's tables
    strings: dict[str, None] = {}
    prepared = []
    for t in tables:
        grid = build_grid(t["cells"])
        h = split_header(grid)
        if h == 0 or h >= len(grid):
            skip["no_header_or_no_data"] += 1
            continue
        label_cols, value_cols = column_roles(grid, h)
        if not value_cols:
            skip["no_value_column"] += 1
            continue
        prepared.append((t, grid, h, label_cols, value_cols))
        for r in range(len(grid)):
            for c in range(len(grid[0])):
                if grid[r][c] and (r < h or c in label_cols or c not in value_cols):
                    strings[grid[r][c]] = None
        if t["caption"] != NR:
            strings[t["caption"]] = None
    if not prepared:
        return records, skip
    units = []
    for s in strings:
        toks = tokenize(s)
        units.append((s, toks, d.candidates(s, toks)))
    adjudicate(units, d, doc_text)
    mentions = {}
    for s, _toks, ms in units:
        for m in ms:
            if (not m.accepted and m.rule == "symbol" and m.reason == "symbol_no_analytical_context"
                    and len(s) <= 25):
                m.accepted, m.reason = True, "symbol_table_label"
        mentions[s] = ms

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for t, grid, h, label_cols, value_cols in prepared:
        caption = t["caption"] if t["caption"] != NR else ""
        if caption and METHOD_CAPTION_RE.search(caption):
            skip["table_method_validation"] += 1
            continue
        n_cols = len(grid[0])
        heads = {c: header_segments(grid, h, c) for c in range(n_cols)}
        count_cols = {c for c in range(n_cols) if heads[c] and (N_COL_RE.match(norm_text(heads[c][-1]))
                                                                 or NPOS_COL_RE.match(norm_text(heads[c][-1])))}
        n_cand = [c for c in count_cols if N_COL_RE.match(norm_text(heads[c][-1])) and re.search(r"(?i)sample", " ".join(heads[c]))]
        p_cand = [c for c in count_cols if NPOS_COL_RE.match(norm_text(heads[c][-1]))]
        n_col = n_cand[0] if len(n_cand) == 1 else None
        npos_col = p_cand[0] if len(p_cand) == 1 else None
        head_count = Counter(" ".join(heads[c]) for c in value_cols if c not in count_cols)
        section_cells: list[str] = []
        row_texts = [" ".join(x for x in row if x) for row in grid]
        lead = min(label_cols) if label_cols else None
        carry = ""
        for r in range(h, len(grid)):
            row = grid[r]
            values = [(c, classify_cell(row[c])) for c in sorted(value_cols) if c not in count_cols]
            values = [(c, v) for c, v in values if v]
            labels = [row[c] for c in range(n_cols) if row[c] and c not in value_cols]
            if labels and not any(row[c] for c in value_cols):
                section_cells, carry = labels, ""
                continue
            carried = ""
            if lead is not None:
                carried = "" if row[lead] else carry
                carry = row[lead] or carry
            if not values:
                continue
            passage = row_texts[r]
            k = r
            while len(norm_text(passage)) < 15 and k > 0:
                k -= 1
                passage = (row_texts[k] + " " + passage).strip()
            for c, val in values:
                if SKIP_COL_RE.search(" ".join(heads[c])):
                    skip["column_lod_loq_meta"] += 1
                    continue
                if not heads[c] and len(value_cols) > 1:
                    skip["column_header_empty"] += 1
                    continue
                if head_count[" ".join(heads[c])] > 1:
                    skip["column_header_not_unique"] += 1
                    continue
                levels = [("row", labels), ("col", heads[c]), ("section", section_cells),
                          ("caption", [caption] if caption else [])]
                recs, why = _cell_records(d, mentions, levels, val, t["source_type"], carried,
                                          row[lead] if lead is not None else "")
                if not recs:
                    skip[why] += 1
                    continue
                for i, rec in enumerate(recs):
                    rec.update({
                        "record_id": f"T4T-{t['table_id']}-r{r}c{c}-{i}", "doc_id": doc_id, "year": year,
                        "page": int(t["page"]), "source_type": t["source_type"], "table_id": t["table_id"],
                        "source_passage": passage, "extraction_method": "rule", "extractor": EXTRACTOR,
                        "extracted_at": now,
                    })
                    if n_col is not None and is_int_cell(row[n_col]) is not None:
                        rec["n_samples"] = is_int_cell(row[n_col])
                    if npos_col is not None and is_int_cell(row[npos_col]) is not None:
                        rec["n_positive"] = is_int_cell(row[npos_col])
                    records.append(fill_derived(rec))
    return records, skip


def _cell_records(d, mentions, cell_levels, val, source_type="table_ruled", carried="", lead_cell=""):
    """cell_levels: [(level name, [verbatim strings])] for row, col, section, caption.

    Grids rebuilt under a caption (table_region) have unreliable column headers, so the substance
    must then be named in the row or the column, never only in the caption."""
    strings = dict(cell_levels)
    levels = [(name, " ".join(cells)) for name, cells in cell_levels]
    col_segs, section, caption = strings["col"], " ".join(strings["section"]), " ".join(strings["caption"])
    # substance
    lv = {name: _substances(d, mentions, cells) for name, cells in cell_levels}
    if lv["row"] and any(m.reason == "part_of_longer_name" or (len(s) <= 40 and _modified(s, m))
                         for s in strings["row"] for m in mentions.get(s, [])):
        return [], "row_names_a_derivative"
    chem, chem_level = None, None
    for name in ("row", "col", "section", "caption"):
        if lv[name]:
            if len(lv[name]) > 1:
                return [], f"several_substances_{name}"
            chem, chem_level = lv[name][0], name
            break
    if chem is None:
        return [], "no_substance"
    if source_type == "table_region" and chem_level in ("section", "caption"):
        return [], "region_grid_substance_only_in_caption"
    if chem_level != "row" and chem[0].startswith("GRP:") and header_residue(d, mentions, strings["row"]):
        return [], "group_in_header_rows_name_members"
    if chem_level == "row" and lv["col"] and not d.related(lv["col"][0][0], chem[0]):
        return [], "substance_conflict_row_col"
    # food / population
    if chem[0].startswith("GRP:") and any(MEMBER_CODE_RE.match(norm_text(s)) for s in strings["col"]):
        return [], "group_in_header_with_member_code"
    food_terms = {name: [t for t in find_terms(text, FOOD_INDEX) if not re.search(r"[A-Z]", t[0][1:])] if text else []
                  for name, text in levels}
    pop_terms = {name: find_terms(text, POP_INDEX) if text else [] for name, text in levels}
    if chem_level in ("section", "caption") and (
            not (food_terms["row"] or pop_terms["row"] or detect_stats(levels[0][1]))
            or header_residue(d, mentions, strings["row"])):
        return [], "caption_substance_row_not_food"
    food_raw, food_cat, food_note, food_level = NR, NR, "", None
    for name in ("row", "section", "col", "caption"):
        if food_terms[name]:
            one = _single_category(food_terms[name])
            if one:
                food_raw, food_cat = one
                food_level = name
            elif name in ("row", "section"):
                food_note = "several food categories in the row label"
            break
    # variable
    var_found, var_level = first_level(levels[1:2] + levels[0:1] + levels[2:], detect_variables)
    unit_found, unit_level = first_level(levels[1:2] + levels[0:1] + levels[2:], find_units)
    if not unit_found:
        return [], "no_unit"
    units = list(dict.fromkeys(unit_found))
    if len(units) > 1:
        units = [u for u in units if u != "%"] or units
        if len({str(parse_unit(u)) for u in units}) > 1:
            return [], "several_units"
    unit_raw = units[0]
    if var_found is None:
        up = parse_unit(unit_raw)
        excl = EXCLUDE_CONC_RE.search(" ".join(x for _, x in levels))
        if up and not up.den_bw and not up.den_time_days and not up.per_person and (up.den_mass_kg or up.den_volume_l or up.numerator == "ppx") and not excl:
            var_found = ["concentration"]
        else:
            return [], "no_variable"
    if len(var_found) > 1:
        return [], "several_variables"
    var = var_found[0]
    if source_type == "table_region" and (var not in ("concentration", "occurrence_rate", "STMR", "HR")
                                          or "col" not in (var_level, unit_level)):
        return [], "region_grid_only_concentration_from_column"
    if LOG_UNIT_RE.search(levels[1][1]) or LOG_UNIT_RE.search(levels[0][1]):
        return [], "log_transformed_values"
    if (var_level != "col" or chem_level == "caption") and header_residue(d, mentions, col_segs):
        return [], "column_header_unexplained"
    forced_stat = None
    if var in ("STMR", "HR"):
        var, forced_stat = "concentration", ("median" if var == "STMR" else "max")
    if var == "concentration" and (EXCLUDE_CONC_RE.search(levels[1][1]) or EXCLUDE_CONC_RE.search(levels[0][1])):
        return [], "concentration_column_is_limit_or_method"
    if var == "EDI":
        up = parse_unit(unit_raw)
        if up and up.numerator in ("g", "kg"):
            var = "consumption"
        elif up and not (up.den_bw or up.den_time_days):
            return [], "edi_unit_without_bw_or_time"
    if var not in ("concentration", "occurrence_rate") and ECO_ONLY_RE.search(" ".join(x for _, x in levels)):
        return [], "ecotox_or_livestock"
    if var in ("concentration", "occurrence_rate"):
        cap_vars = detect_variables(caption) if caption else []
        if set(cap_vars) & (LIMIT_VARIABLES | TRV_VARIABLES):
            return [], "caption_names_a_limit"
        if ECOTOX_RE.search(" ".join(x for _, x in levels)):
            return [], "ecotox_environment_or_animal_study"
        if food_raw == NR:
            return [], "concentration_without_matrix"
    if var == "occurrence_rate" and unit_raw != "%":
        return [], "occurrence_without_percent"
    if unit_raw == "%" and var != "occurrence_rate":
        return [], "percent_unit_not_occurrence"
    if harmonize(var, 1.0, unit_raw).error:
        return [], "unit_incompatible_with_variable"
    # statistic
    short_row = " ".join(x for x in strings["row"] if len(x) <= 20)
    stats, stat_level = first_level([levels[1], ("row", short_row)] + levels[2:], detect_stats)
    stats = {forced_stat} if forced_stat else (stats or set())
    gm = "gm" in stats
    stats.discard("gm")
    kind = val[0]
    if var in SINGLE_VALUE_VARS:
        plan = [("single", val[1])] if kind == "single" else None
        if kind == "range":
            plan = [("min", val[1]), ("max", val[2])]
    elif kind in ("single", "nd"):
        if kind == "nd" and var not in ("concentration",):
            return [], "nd_for_non_concentration"
        s = stats - {"sd"} if "±" in val[1] else stats
        if len(s) > 1 and stat_level != "caption":
            return [], "several_statistics"
        st = next(iter(s)) if len(s) == 1 else NR
        if st == "range":
            return [], "single_value_in_range_column"
        plan = [(st, val[1])]
    elif kind == "range":
        if var in POP_VARS:
            return [], "range_of_estimates_across_surveys"
        if stats - {"range", "min", "max"} and stat_level != "caption":
            return [], "range_cell_with_other_statistic"
        plan = [("min", val[1]), ("max", val[2])]
    else:
        centre = stats & {"mean", "median"}
        if len(centre) != 1 or not (stats & {"range", "min", "max"}):
            return [], "central_range_without_header"
        plan = [(centre.pop(), val[1]), ("min", val[2]), ("max", val[3])]
    if not plan:
        return [], "cell_format_not_supported"
    # population
    pop_raw, pop_cat = NR, NR
    if var in POP_VARS:
        for name in ("row", "col", "section", "caption"):
            if pop_terms[name]:
                one = _single_category(pop_terms[name])
                if one:
                    pop_raw, pop_cat = one
                break
    nd_treat, _ = first_level(levels[1:2] + levels[0:1] + levels[3:], lambda x: next((k for k, rx in ND_TREAT if rx.search(x)), None))
    model, _ = first_level(levels[1:2] + levels[3:], lambda x: next((k for k, rx in MODEL if rx.search(x)), None))
    if var in LIMIT_VARIABLES and food_raw == NR:
        commodity = limit_commodity(strings["row"], chem[1], carried, lead_cell)
        if commodity[0] != NR:
            food_raw, food_cat, food_note, food_level = commodity
    # context: verbatim segments that justify substance, food, variable, unit, statistic
    used = {chem_level, food_level, var_level, unit_level, stat_level} - {None, "row"}
    ctx = []
    if food_level == "carried":
        ctx.append(carried)
    if caption:
        ctx.append(caption)
    if "col" in used or col_segs:
        ctx += [s for s in col_segs if s not in ctx]
    if "section" in used and section:
        ctx += [s for s in strings["section"] if s not in ctx]
    notes = []
    flag = False
    if chem[2]:
        flag, notes = True, notes + [chem[2]]
    if food_note:
        flag, notes = True, notes + [food_note]
    if gm:
        notes.append("geometric mean (not in the statistic vocabulary)")
        flag = True
    if kind == "single" and "±" in val[1] and not stats:
        flag, notes = True, notes + ["value written 'x ± y' without statistic in the header"]
    if var in SINGLE_VALUE_VARS - LIMIT_VARIABLES:
        food_raw, food_cat, pop_raw, pop_cat = NR, NR, NR, NR
    sid, surface = chem[0], chem[1]
    subs = d.subs.loc[sid]
    out = []
    for st, vraw in plan:
        rec = nr_record()
        rec.update({
            "context_passage": CONTEXT_SEP.join(ctx) if ctx else NR,
            "chemical_raw": surface, "chemical_canonical": subs["canonical_name"], "cas": subs["cas"],
            "family": subs["family"] if subs["family"] else NR,
            "food_raw": food_raw, "food_category": food_cat,
            "population_raw": pop_raw, "population_category": pop_cat,
            "variable": var, "statistic": st if st != NR else NR, "value_raw": vraw, "unit_raw": unit_raw,
            "nd_treatment": nd_treat or NR, "data_type": DATA_TYPE[var],
            "model": (model or NR) if var == "EDI" else NR,
            "ambiguity_flag": flag, "ambiguity_note": "; ".join(notes) if flag else NR,
        })
        out.append(rec)
    return out, "ok"


# ------------------------------------------------------------------ main

def load_inputs():
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig", dtype={"year": str})
    docs = docs[~docs["is_duplicate"].astype(bool)]
    keep = set(docs["doc_id"])
    years = dict(zip(docs["doc_id"], docs["year"].fillna(NR)))
    cols = ["table_id", "doc_id", "page", "row", "col", "text_raw", "caption", "table_quality"]
    by_doc = defaultdict(list)
    for name, stype in (("tables.parquet", "table_ruled"), ("tables_caption_anchored.parquet", "table_region")):
        t = pq.read_table(DATA / name, columns=cols, filters=[("table_quality", "=", "ok")]).to_pandas()
        t = t[t["doc_id"].isin(keep)]
        for tid, g in t.groupby("table_id", sort=False):
            by_doc[g["doc_id"].iloc[0]].append({
                "table_id": tid, "page": int(g["page"].iloc[0]), "source_type": stype,
                "caption": g["caption"].iloc[0] if isinstance(g["caption"].iloc[0], str) and g["caption"].iloc[0].strip() else NR,
                "cells": g[["row", "col", "text_raw"]],
            })
    pages = pq.read_table(DATA / "pages.parquet", columns=["doc_id", "page", "clean_text"],
                          filters=[("doc_id", "in", sorted(by_doc))]).to_pandas().sort_values(["doc_id", "page"])
    text = pages.groupby("doc_id")["clean_text"].apply(lambda s: "\n".join(x or "" for x in s)).to_dict()
    return [(doc, years.get(doc, NR) if str(years.get(doc, NR)) not in ("nan", "") else NR, text.get(doc, ""), tabs)
            for doc, tabs in by_doc.items()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="first N documents only (test runs)")
    args = ap.parse_args()
    t0 = time.time()
    jobs = load_inputs()
    if args.limit:
        jobs = jobs[:args.limit]
    n_tables = sum(len(j[3]) for j in jobs)
    print(f"{len(jobs)} documents, {n_tables} tables loaded in {time.time() - t0:.0f}s", flush=True)
    skip, n = Counter(), 0
    with ProcessPoolExecutor(max_workers=6, initializer=_init) as ex, OUT_FILE.open("w", encoding="utf-8") as f:
        for i, (recs, sk) in enumerate(ex.map(extract_doc, jobs, chunksize=4), 1):
            skip.update(sk)
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += len(recs)
            if i % 200 == 0:
                print(f"{i}/{len(jobs)} docs  records {n}  {time.time() - t0:.0f}s", flush=True)
    rep = {"n_documents": len(jobs), "n_tables": n_tables, "n_records": n, "skip_reasons": dict(skip.most_common()),
           "seconds": round(time.time() - t0)}
    (REPORTS / "t4_tables_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
