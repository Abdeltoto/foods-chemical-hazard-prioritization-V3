"""T3 — Substance mention detection with context rules, and name/CAS resolution.

Matching works on whole tokens (unicode letters/digits), so 'tin' never matches inside 'continuous'.
Each alias carries a rule:

  name           long form, case-insensitive, accepted as is
  context_metal  'lead', 'tin': accepted only as the metal (collocations and a metal context window)
  abbrev         case-sensitive; accepted if a long form of the substance occurs in the document and
                 the document does not define the abbreviation as something else
  abbrev_strict  short abbreviation (<= 3 letters, no digit); accepted only if the document defines it
                 for this substance, e.g. 'deoxynivalenol (DON)' or 'DON (deoxynivalenol)'
  symbol         element symbol (Pb, Cd...), case-sensitive; accepted if the element name occurs in the
                 document and the symbol has analytical context (number, unit, other symbol, parentheses)
  cas            CAS RN with valid checksum, resolved through the dictionary
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import pandas as pd

NR = "NR"
TOKEN_RE = re.compile(r"[^\W_]+")
CAS_TEXT_RE = re.compile(r"(?<![\d-])(\d{2,7}-\d{2}-\d)(?![\d-])")
GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "μ": "u", "µ": "u"}
MAX_ALIAS_TOKENS = 10
RULE_ORDER = {"context_metal": 0, "name": 1, "abbrev": 2, "abbrev_strict": 3, "symbol": 4}
WINDOW = 12

UNIT_TOKENS = {"mg", "ug", "µg", "μg", "ng", "pg", "kg", "g", "l", "ml", "dl", "ppm", "ppb", "ppt", "bw", "kgbw"}
METAL_CONTEXT = {
    "pb", "metal", "metals", "heavy", "cadmium", "cd", "mercury", "hg", "arsenic", "chromium", "cr", "nickel",
    "ni", "copper", "cu", "zinc", "zn", "aluminium", "aluminum", "tin", "sn", "antimony", "sb", "element",
    "elements", "trace", "icp", "aas", "oes", "gfaas", "contaminant", "contaminants", "contamination", "toxic",
    "poisoning", "blood", "soil", "soils", "sediment", "sediments", "lead", "mg", "ug", "ng", "kg", "dl",
    "ppm", "ppb", "concentration", "concentrations", "acetate", "isotope", "isotopes", "paint", "gasoline",
    "petrol", "solder", "glaze", "ceramic", "pewter", "leaded", "smelter", "mining", "battery", "batteries",
}
CAN_CONTEXT = {"can", "cans", "canned", "tinplate", "tinned", "organotin", "organotins", "packaging", "migration"}
LEAD_NEG_NEXT = {
    "to", "us", "them", "him", "her", "me", "you", "one", "people", "researcher", "researchers", "author",
    "authors", "investigator", "investigators", "time", "times", "compound", "compounds", "candidate",
    "candidates", "structure", "structures", "optimization", "optimisation", "generation", "role", "roles",
    "agency", "agencies", "country", "countries", "institution", "institutions", "partner", "partners",
    "organization", "organisation", "the", "a", "an", "way", "into", "toward", "towards", "directly", "eventually",
    "ultimately", "consumers", "users", "farmers", "scientist", "scientists", "discovery", "molecule",
    "molecules", "series", "efforts", "project", "member", "state", "states", "unit", "contact", "editor",
    "formulation", "formulations", "indicator", "indicators", "team", "teams", "article", "story", "rapporteur",
    "applicant", "applicants", "organisations", "organizations", "manufacturer", "manufacturers",
}
LEAD_POS_NEXT_EXTRA = {"induced", "related", "contaminated", "tolerant", "resistant", "sources", "source",
                       "emissions", "pollution", "salts", "compounds", "species", "speciation", "bioaccumulation"}
LEAD_STRONG_PREV = {"of", "blood", "dietary", "inorganic", "organic", "total", "metallic", "elemental", "bone",
                    "urinary", "serum", "contained", "contain", "contains", "containing", "release", "releases",
                    "released", "releasing", "emit", "emits", "emitted"}
DERIVATIVE_PREFIX = {"acetyl", "hydroxy", "methyl", "ethyl", "nor", "deoxy", "dihydro", "oxo", "keto", "epi", "iso",
                     "dehydro", "desmethyl", "glucosyl", "glucoside", "sulfo", "chloro", "bromo", "amino", "nitro",
                     "acetoxy", "monoacetoxy", "diacetoxy", "triacetoxy", "hydro", "tetrahydro", "demethyl", "neo",
                     "ac", "glc", "glu", "nor"}
DERIVATIVE_NEXT = {"phenol", "glucoside", "glucuronide", "sulfate", "sulphate", "conjugate", "conjugates",
                   "phosphide", "phosphides"}
MEMBER_CODE_RE = re.compile(r"^[A-Z]\d{1,2}[a-z]?$")
ISOMER_PREFIX = {"alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "kappa", "lambda", "tau"}
DERIVATIVE_SUFFIX_RE = re.compile(r"^-(?:\d|[nos]-|glucoside|glucuronide|sulfate|sulphate|conjugate|glutathione|"
                                  r"cysteine|phenol|ol\b|one\b|acid\b|methyl|ethyl|hydroxy|oxide)", re.I)
LEAD_NEG_PREV = {
    "will", "would", "may", "might", "can", "could", "should", "must", "shall", "which", "who",
    "they", "we", "also", "often", "usually", "eventually", "ultimately", "not", "does", "did", "do", "generally",
    "potentially", "possibly", "thus", "therefore", "consequently", "further", "finally", "subsequently",
}
LEAD_POS_NEXT = {
    "pb", "concentration", "concentrations", "level", "levels", "content", "contents", "exposure", "exposures",
    "poisoning", "acetate", "nitrate", "oxide", "chloride", "chromate", "arsenate", "carbonate", "sulfide",
    "intoxication", "toxicity", "contamination", "accumulation", "isotope", "isotopes", "ii", "iv", "ions",
    "ion", "residues", "intake", "intakes", "uptake", "absorption", "burden", "paint", "pipes", "pipe",
    "solder", "glaze", "shot", "ammunition", "bullets", "pellets", "free", "based", "containing", "exposed",
    "ppm", "mg", "ug", "ng", "and", "cadmium", "mercury", "arsenic", "in", "from", "were", "was", "is",
}
LEAD_POS_PREV = {
    "blood", "dietary", "inorganic", "organic", "total", "of", "metallic", "metal", "metals", "elemental",
    "bone", "urinary", "serum", "cadmium", "mercury", "arsenic", "for", "on", "as", "dissolved", "extractable",
    "bioaccessible", "bioavailable", "mean", "maximum", "median", "with", "chromium", "nickel", "copper",
    "zinc", "by", "in",
}
ELEMENT_SYMBOLS = {
    "Pb", "Cd", "Hg", "As", "Sn", "Cr", "Ni", "Al", "Cu", "Zn", "Mn", "Se", "Co", "Sb", "Ba", "Tl", "Mo",
    "Fe", "Ca", "Mg", "Na", "K", "Ag", "Au", "Sr", "Li", "Ti", "V", "U", "B", "Be", "Bi", "Ga", "Rb", "Cs",
}


def fold(s: str) -> str:
    s = "".join(GREEK.get(ch, ch) for ch in s)
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def tokenize(text: str) -> list[tuple[int, int, str, str]]:
    """(start, end, raw, folded) for each alphanumeric token."""
    return [(m.start(), m.end(), m.group(), fold(m.group())) for m in TOKEN_RE.finditer(text)]


def norm_key(s: str) -> str:
    return " ".join(t[3] for t in tokenize(s))


def raw_tokens(s: str) -> tuple[str, ...]:
    return tuple(t[2] for t in tokenize(s))


def cas_checksum_ok(cas: str) -> bool:
    digits = cas.replace("-", "")
    body, check = digits[:-1], int(digits[-1])
    return sum((i + 1) * int(d) for i, d in enumerate(reversed(body))) % 10 == check


@dataclass
class Alias:
    substance_id: str
    alias: str
    rule: str
    raw: tuple[str, ...]


@dataclass
class Mention:
    start: int
    end: int
    surface: str
    substance_id: str
    rule: str
    tok_i: int
    tok_j: int
    accepted: bool = False
    reason: str = ""
    ambiguity_flag: bool = False
    ambiguity_note: str = ""
    candidates: list[str] = field(default_factory=list)


class Dictionary:
    def __init__(self, substances: pd.DataFrame, aliases: pd.DataFrame):
        self.subs = substances.set_index("substance_id")
        self.name = self.subs["canonical_name"].to_dict()
        self.family = self.subs["family"].to_dict()
        self.parent = {k: v for k, v in self.subs["parent_id"].to_dict().items() if v != NR}
        self.cas_to_sid = {}
        if "cas_secondary" in self.subs.columns:
            for s, cs in self.subs["cas_secondary"].to_dict().items():
                for c in (cs.split("|") if cs and cs != NR else []):
                    self.cas_to_sid.setdefault(c, s)
        self.cas_to_sid.update({c: s for s, c in self.subs["cas"].to_dict().items() if c != NR})
        self.index: dict[tuple[str, ...], list[Alias]] = defaultdict(list)
        self.longforms: dict[str, set[tuple[str, ...]]] = defaultdict(set)
        self.abbrevs: dict[str, set[str]] = defaultdict(set)
        for r in aliases.itertuples(index=False):
            key = tuple(r.alias_key.split())
            if not key or len(key) > MAX_ALIAS_TOKENS:
                continue
            self.index[key].append(Alias(r.substance_id, r.alias, r.rule, raw_tokens(r.alias)))
            if r.rule in ("name", "context_metal"):
                self.longforms[r.substance_id].add(key)
            if r.rule in ("abbrev", "abbrev_strict"):
                self.abbrevs[r.substance_id].add(r.alias)
                plural = raw_tokens(r.alias)
                if plural and not plural[-1].endswith("s"):
                    pk = key[:-1] + (key[-1] + "s",)
                    self.index[pk].append(Alias(r.substance_id, r.alias + "s", r.rule, plural[:-1] + (plural[-1] + "s",)))
        self.max_len = max(len(k) for k in self.index)
        self.first: dict[str, list[int]] = defaultdict(list)
        for k in self.index:
            if len(k) not in self.first[k[0]]:
                self.first[k[0]].append(len(k))
        for v in self.first.values():
            v.sort(reverse=True)

    @classmethod
    def load(cls, data_dir) -> "Dictionary":
        return cls(pd.read_csv(data_dir / "substances.csv", encoding="utf-8-sig", keep_default_na=False),
                   pd.read_csv(data_dir / "substance_aliases.csv", encoding="utf-8-sig", keep_default_na=False))

    def related(self, a: str, b: str) -> bool:
        return a == b or self.parent.get(a) == b or self.parent.get(b) == a

    # ------------------------------------------------------------------ candidates in one text unit

    def candidates(self, text: str, toks: list | None = None) -> list[Mention]:
        toks = toks if toks is not None else tokenize(text)
        folded = [t[3] for t in toks]
        out, i, n = [], 0, len(toks)
        while i < n:
            hit = None
            for L in self.first.get(folded[i], ()):
                if i + L > n:
                    continue
                key = tuple(folded[i:i + L])
                als = self.index.get(key)
                if not als:
                    continue
                raw = tuple(t[2] for t in toks[i:i + L])
                ok = sorted((a for a in als if a.rule in ("name", "context_metal") or a.raw == raw),
                            key=lambda a: RULE_ORDER[a.rule])
                if not ok:
                    continue
                if L > 1 and not _contiguous(text, toks, i, i + L):
                    continue
                hit = (L, ok)
                break
            if hit is None:
                i += 1
                continue
            L, ok = hit
            sids = sorted({a.substance_id for a in ok})
            a = ok[0]
            m = Mention(toks[i][0], toks[i + L - 1][1], text[toks[i][0]:toks[i + L - 1][1]], a.substance_id,
                        a.rule, i, i + L, candidates=sids)
            if len(sids) > 1:
                m.ambiguity_flag = True
                m.ambiguity_note = "alias names several substances: " + ", ".join(sids)
            out.append(m)
            i += L
        for cm in CAS_TEXT_RE.finditer(text):
            cas = cm.group(1)
            if not cas_checksum_ok(cas):
                continue
            sid = self.cas_to_sid.get(cas, f"CAS:{cas}")
            out.append(Mention(cm.start(1), cm.end(1), cas, sid, "cas", -1, -1, candidates=[sid]))
        return out


def _contiguous(text: str, toks, i: int, j: int) -> bool:
    """Tokens of a multi-word alias must be separated only by spaces/punctuation, never by a line of text."""
    for a, b in zip(toks[i:j - 1], toks[i + 1:j]):
        gap = text[a[1]:b[0]]
        if len(gap) > 3 or "\n\n" in gap:
            return False
    return True


# ---------------------------------------------------------------------- document-level adjudication

DEF_PAREN_RE = re.compile(r"\(\s*([A-Za-z0-9][A-Za-z0-9\-\[\]/,\.\(\)]{0,14}?)\s*[\);,]")


def abbreviation_definitions(text: str, d: Dictionary) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Find 'long form (ABBR)' and 'ABBR (long form)' in a document.

    Returns (defined_as[abbr] -> substance ids, defined_other[abbr] -> other long forms)."""
    known = {}
    for sid, abbrs in d.abbrevs.items():
        for a in abbrs:
            known.setdefault(a, set()).add(sid)
            known.setdefault(a + "s", set()).add(sid)
    defined_as: dict[str, set[str]] = defaultdict(set)
    defined_other: dict[str, set[str]] = defaultdict(set)
    for m in DEF_PAREN_RE.finditer(text):
        abbr = m.group(1).rstrip(".,")
        if abbr not in known:
            continue
        before = text[max(0, m.start() - 160):m.start()]
        btoks = tokenize(before)
        folded = [t[3] for t in btoks]
        hit = False
        for sid in known[abbr]:
            for lf in d.longforms.get(sid, ()):
                if len(lf) <= len(folded) and tuple(folded[-len(lf):]) == lf:
                    defined_as[abbr].add(sid)
                    hit = True
        if not hit:
            phrase = _schwartz_hearst(abbr, before)
            if phrase:
                same = [sid for sid in known[abbr] if _same_longform(phrase, d.longforms.get(sid, ()))]
                if same:
                    defined_as[abbr].update(same)
                else:
                    defined_other[abbr].add(phrase)
    for sid, abbrs in d.abbrevs.items():
        for a in abbrs:
            for m in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(a)}s?\s*\(([^()]{{3,80}})\)", text):
                if norm_key(m.group(1)) in {" ".join(lf) for lf in d.longforms.get(sid, ())}:
                    defined_as[a].add(sid)
    return defined_as, defined_other


def _squash(s: str) -> str:
    return "".join(ch for ch in fold(s) if ch.isalnum())


def _same_longform(phrase: str, longforms) -> bool:
    """Spelling variants of a known long form: hyphenation, spaces, ligatures, typos, trailing formula."""
    p = _squash(phrase)
    for lf in longforms:
        k = "".join(lf)
        if len(k) < 5:
            continue
        if k in p or (len(p) >= 5 and p in k and len(p) >= 0.8 * len(k)):
            return True
        if SequenceMatcher(None, p, k).ratio() >= 0.88:
            return True
    return False


def _schwartz_hearst(abbr: str, before: str) -> str | None:
    """Return the long form preceding '(abbr)' if its letters spell the abbreviation (Schwartz & Hearst 2003)."""
    short = re.sub(r"s$", "", abbr) if len(abbr) > 2 else abbr
    letters = [c.lower() for c in short if c.isalnum()]
    if not letters or not letters[0].isalpha():
        return None
    words = re.findall(r"[^\s]+", before)
    max_words = min(len(letters) + 5, len(letters) * 2)
    cand = words[-max_words:]
    s = " ".join(cand).lower()
    si, li = len(s) - 1, len(letters) - 1
    while li >= 0:
        c = letters[li]
        while si >= 0 and (s[si] != c or (li == 0 and si > 0 and s[si - 1].isalnum())):
            si -= 1
        if si < 0:
            return None
        si -= 1
        li -= 1
    phrase = s[si + 1:].strip(" ,;:-")
    if short.lower() in re.findall(r"[a-z0-9]+", phrase):
        return None
    return phrase if len(phrase) > len(short) else None


def adjudicate(units: list[tuple[str, list, list[Mention]]], d: Dictionary, doc_text: str) -> None:
    """Decide accepted/reason for every candidate of one document.

    units: (text, tokens, mentions) per block; doc_text: whole document text (for definitions)."""
    defined_as, defined_other = abbreviation_definitions(doc_text, d)
    longform_docs: set[str] = set()
    for text, toks, ms in units:
        for m in ms:
            if (m.rule in ("name", "abbrev", "abbrev_strict", "context_metal") and not m.substance_id.startswith("GRP:")
                    and _part_of_longer_name(text, toks, m)):
                m.accepted, m.reason = False, "part_of_longer_name"
                continue
            if m.substance_id.startswith("GRP:") and m.tok_j < len(toks) and MEMBER_CODE_RE.match(toks[m.tok_j][2]) \
                    and toks[m.tok_j][0] - m.end <= 1:
                m.accepted, m.reason = False, "group_member_not_in_dictionary"
                continue
            if m.rule == "name":
                m.accepted, m.reason = True, "name"
                iso = _isomer_prefix(text, toks, m)
                if iso:
                    m.ambiguity_flag = True
                    m.ambiguity_note = f"isomer prefix '{iso}-': may be a distinct substance"
            elif m.rule == "context_metal":
                m.accepted, m.reason = _metal_rule(toks, m)
            if m.accepted and m.rule in ("name", "context_metal"):
                longform_docs.add(m.substance_id)
                longform_docs.add(d.parent.get(m.substance_id, m.substance_id))
    for text, toks, ms in units:
        for m in ms:
            if m.rule in ("name", "context_metal") or m.reason == "part_of_longer_name":
                continue
            sid = m.substance_id
            if m.rule == "cas":
                known = sid in d.name
                m.accepted, m.reason = known, "cas" if known else "cas_not_in_dictionary"
            elif m.rule in ("abbrev", "abbrev_strict"):
                variants = {m.surface, m.surface[:-1] if m.surface.endswith("s") else m.surface, m.surface + "s"}
                as_this = any(sid in defined_as.get(v, ()) for v in variants)
                other = set().union(*(defined_other.get(v, set()) for v in variants))
                if m.rule == "abbrev_strict":
                    m.accepted = as_this
                    m.reason = "abbrev_defined" if as_this else ("abbrev_defined_otherwise" if other else "abbrev_not_defined")
                else:
                    if other and not as_this:
                        m.accepted, m.reason = False, "abbrev_defined_otherwise"
                    elif as_this or sid in longform_docs:
                        m.accepted, m.reason = True, "abbrev_defined" if as_this else "abbrev_longform_in_doc"
                    else:
                        m.accepted, m.reason = False, "abbrev_no_longform_in_doc"
                if m.accepted and other:
                    m.ambiguity_flag = True
                    m.ambiguity_note = "abbreviation also defined as: " + "; ".join(sorted(other))[:200]
            elif m.rule == "symbol":
                fam = {sid} | {k for k, v in d.parent.items() if v == sid}
                if not (fam & longform_docs):
                    m.accepted, m.reason = False, "symbol_no_element_name_in_doc"
                else:
                    m.accepted, m.reason = _symbol_rule(text, toks, m)
        _cas_name_conflicts(text, ms, d)


def _part_of_longer_name(text: str, toks, m: Mention) -> bool:
    """'3-hydroxycarbofuran-7-phenol', 'AOH-3-sulfate', '15-acetyl-DON': the match names a different compound."""
    if DERIVATIVE_SUFFIX_RE.match(text[m.end:m.end + 14]):
        return True
    if m.tok_j < len(toks) and toks[m.tok_j][3] in DERIVATIVE_NEXT and toks[m.tok_j][0] - m.end <= 2:
        return True
    if m.tok_i > 0 and text[m.start - 1:m.start] == "-" and toks[m.tok_i - 1][1] == m.start - 1:
        return toks[m.tok_i - 1][3] in DERIVATIVE_PREFIX
    return False


def _isomer_prefix(text: str, toks, m: Mention) -> str | None:
    if m.tok_i > 0 and text[m.start - 1:m.start] == "-" and toks[m.tok_i - 1][1] == m.start - 1:
        p = toks[m.tok_i - 1][3]
        return p if p in ISOMER_PREFIX else None
    return None


def _metal_rule(toks, m: Mention) -> tuple[bool, str]:
    folded = [t[3] for t in toks]
    word = folded[m.tok_i]
    prev = folded[m.tok_i - 1] if m.tok_i > 0 else ""
    nxt = folded[m.tok_j] if m.tok_j < len(folded) else ""
    window = set(folded[max(0, m.tok_i - WINDOW):m.tok_i] + folded[m.tok_j:m.tok_j + WINDOW])
    if m.tok_j - m.tok_i > 1:
        return True, "metal_multiword"
    if word == "lead":
        others = [w for k, w in enumerate(folded) if not (m.tok_i <= k < m.tok_j)]
        if not others or all(w.isdigit() or len(w) == 1 for w in others):
            return True, "metal_heading"
        if nxt == "pb":
            return True, "metal_collocation"
        if prev in LEAD_STRONG_PREV and nxt in {"to", "the", "a", "an", "into"}:
            return True, "metal_collocation"
        if nxt in LEAD_NEG_NEXT or prev in LEAD_NEG_PREV:
            return False, "lead_verb_or_idiom"
        if not nxt:
            before = set(folded[max(0, m.tok_i - 4):m.tok_i])
            if prev in LEAD_POS_PREV or before & (METAL_CONTEXT - {"lead", "mg", "ug", "ng", "kg", "dl", "ppm", "ppb"}):
                return True, "metal_collocation"
            return False, "lead_block_end_unresolved"
        if nxt in (LEAD_POS_NEXT | LEAD_POS_NEXT_EXTRA) and nxt not in {"and", "in", "from", "were", "was", "is"}:
            return True, "metal_collocation"
        if prev in LEAD_STRONG_PREV:
            return True, "metal_collocation"
        if prev in LEAD_POS_PREV and prev not in {"for", "on", "as", "with", "by", "in"}:
            return True, "metal_collocation"
        if window & (METAL_CONTEXT - {"lead"}):
            return True, "metal_context"
        return False, "lead_no_metal_context"
    if word == "tin":
        if window & (METAL_CONTEXT - {"tin"} | CAN_CONTEXT):
            return True, "metal_context"
        return False, "tin_no_metal_context"
    return True, "name"


def _symbol_rule(text: str, toks, m: Mention) -> tuple[bool, str]:
    i, j = m.tok_i, m.tok_j
    raw = [t[2] for t in toks]
    nxt = raw[j] if j < len(raw) else ""
    prev = raw[i - 1] if i > 0 else ""
    if m.surface == "As" and nxt[:1].islower():
        return False, "symbol_as_english_word"
    before = text[max(0, m.start - 2):m.start]
    after = text[m.end:m.end + 2]
    if "(" in before and ")" in after:
        return True, "symbol_parenthetical"
    near = raw[max(0, i - 3):i] + raw[j:j + 3]
    if any(w in ELEMENT_SYMBOLS and w != m.surface for w in near):
        return True, "symbol_with_other_symbols"
    if fold(nxt) in UNIT_TOKENS or re.fullmatch(r"\d+(?:\.\d+)?", nxt) or re.match(r"^\s*[\(\[]?(?:II|III|IV|V|VI|\d\+)", text[m.end:m.end + 6]):
        return True, "symbol_with_value_or_unit"
    window = raw[max(0, i - 4):j + 4]
    if sum(bool(re.fullmatch(r"\d+(?:[.,]\d+)?", w)) for w in window) >= 3:
        return True, "symbol_in_numeric_row"
    return False, "symbol_no_analytical_context"


def _cas_name_conflicts(text: str, ms: list[Mention], d: Dictionary) -> None:
    names = [m for m in ms if m.accepted and m.rule != "cas"]
    for c in (m for m in ms if m.rule == "cas" and m.accepted):
        near = [n for n in names if 0 <= c.start - n.end <= 80 or 0 <= n.start - c.end <= 20]
        if not near:
            continue
        n = min(near, key=lambda n: min(abs(c.start - n.end), abs(n.start - c.end)))
        if not d.related(n.substance_id, c.substance_id):
            note = f"name '{n.surface}' -> {n.substance_id} but CAS {c.surface} -> {c.substance_id}"
            for x in (n, c):
                x.ambiguity_flag = True
                x.ambiguity_note = note


# ---------------------------------------------------------------------- resolution API (T4)

def resolve(d: Dictionary, name: str | None = None, cas: str | None = None) -> dict:
    """Resolve a raw chemical name and/or CAS to a canonical substance.

    Never guesses: a name/CAS conflict returns chemical_canonical = NR with ambiguity_flag."""
    out = {"substance_id": NR, "chemical_canonical": NR, "cas": NR, "family": NR,
           "ambiguity_flag": False, "ambiguity_note": NR}
    by_name: set[str] = set()
    if name and name != NR:
        als = d.index.get(tuple(norm_key(name).split()), [])
        raw = raw_tokens(name)
        by_name = {a.substance_id for a in als if a.rule in ("name", "context_metal") or a.raw == raw}
    by_cas = None
    if cas and cas != NR:
        by_cas = d.cas_to_sid.get(cas)
    notes = []
    if len(by_name) > 1:
        notes.append("name matches several substances: " + ", ".join(sorted(by_name)))
    if by_cas and by_name and not any(d.related(by_cas, s) for s in by_name):
        notes.append(f"name -> {', '.join(sorted(by_name))} but CAS {cas} -> {by_cas}")
    if cas and cas != NR and by_cas is None:
        notes.append(f"CAS {cas} not in dictionary")
    if notes and (len(by_name) > 1 or (by_cas and by_name)):
        out.update(ambiguity_flag=True, ambiguity_note="; ".join(notes))
        return out
    sid = by_cas or (next(iter(by_name)) if len(by_name) == 1 else None)
    if sid is None:
        if notes:
            out.update(ambiguity_flag=True, ambiguity_note="; ".join(notes))
        return out
    s = d.subs.loc[sid]
    out.update(substance_id=sid, chemical_canonical=s["canonical_name"], cas=s["cas"], family=s["family"])
    if notes:
        out.update(ambiguity_flag=True, ambiguity_note="; ".join(notes))
    return out
