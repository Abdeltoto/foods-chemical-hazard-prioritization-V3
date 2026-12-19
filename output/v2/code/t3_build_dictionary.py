"""T3 — Build the substance dictionary (seed list + Chemi + PubChem).

Outputs (output/v2/data/):
  substances.csv         one row per substance: id, canonical name, kind, family, parent, CAS, CID, sources, ambiguity
  substance_aliases.csv  one row per matching string: alias, matching rule, source
Reports (output/v2/reports/):
  t3_dictionary_report.json, t3_seed_resolution.csv (seed name -> PubChem title, for review)

PubChem responses are cached in output/v2/cache/pubchem/ so the build is reproducible offline.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pandas as pd
import requests

from paths_v2 import DATA, REPORTS, ROOT, V2
from substances_seed import SEED
from units import norm_text

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
PC_CACHE = V2 / "cache" / "pubchem"
PC_CACHE.mkdir(parents=True, exist_ok=True)
CHEMI = ROOT / "trie" / "data" / "chemi_effects_24aug.csv"
PC_SUMMARY = ROOT / "trie" / "data" / "pubchem_toxicity_summary.csv"

CAS_RE = re.compile(r"^\d{2,7}-\d{2}-\d$")
LEVEL3_FAMILY = {
    "Pesticides": "pesticide", "Drug Residues": "veterinary_drug", "Hydrocarbons": "process_contaminant",
    "Metals and Elements": "metal_element", "Mycotoxins": "mycotoxin", "Organic phosphates": "pesticide",
    "Processing-Induced/Packaging": "process_contaminant", "Volatile Organic Compounds (VOCs)": "other",
}
CONTEXT_METAL_ALIASES = {"lead", "tin"}
CHEM_SUFFIX_RE = re.compile(
    r"(ine|ines|ol|ols|ate|ates|ide|ides|one|ones|ene|enes|ane|anes|yl|ic|al|phos|fos|zole|azole|azine|mycin|"
    r"cillin|thrin|carb|uron|fen|xin|ium|amide|imide|ether|ester|oate|ite|ites|ase|in|on|il|an|id|ur)$"
)
REGISTRY_RE = re.compile(
    r"^(unii|chebi|chembl|dtxsid|dtxcid|nsc|schembl|akos|mfcd|brn|hsdb|ccris|rtecs|einecs|epa|caswell|wln|ai3|"
    r"bidd|zinc|ncgc|cas|ec|ksc|ls|sbi|tox21|bspbio|spectrum|prestwick|lopac|smr|mls|hms|nci|dsstox|bdbm|"
    r"q\d|j\d|s\d|d\d)", re.I,
)


def cas_ok(cas: str) -> bool:
    if not isinstance(cas, str) or not CAS_RE.match(cas):
        return False
    digits = cas.replace("-", "")
    body, check = digits[:-1], int(digits[-1])
    return sum((i + 1) * int(d) for i, d in enumerate(reversed(body))) % 10 == check


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm_text(s).lower()).strip("-")


def norm_alias(s: str) -> str:
    """Normalized key: casefolded alphanumeric tokens joined by one space (same as the matcher)."""
    from substance_matcher import norm_key
    return norm_key(s)


# --------------------------------------------------------------------------- PubChem (cached)

_session = requests.Session()
_session.headers.update({"User-Agent": "T3-substance-dictionary (academic review)"})


def _get(url: str, cache_name: str):
    path = PC_CACHE / cache_name
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    for attempt in range(6):
        r = _session.get(url, timeout=40)
        if r.status_code == 404:
            data = None
            break
        if r.status_code == 200:
            data = r.json()
            break
        time.sleep(2 + 3 * attempt)
    else:
        raise RuntimeError(f"PubChem failed: {url}")
    path.write_text(json.dumps(data), encoding="utf-8")
    time.sleep(0.25)
    return data


def pubchem_cid(name: str) -> int | None:
    data = _get(f"{PUBCHEM}/compound/name/{requests.utils.quote(name)}/cids/JSON", f"name_{slug(name)}.json")
    ids = (data or {}).get("IdentifierList", {}).get("CID", [])
    return int(ids[0]) if ids else None


def pubchem_synonyms(cids: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    todo = [c for c in cids if not (PC_CACHE / f"syn_{c}.json").exists()]
    for i in range(0, len(todo), 100):
        chunk = todo[i:i + 100]
        url = f"{PUBCHEM}/compound/cid/{','.join(map(str, chunk))}/synonyms/JSON"
        r = _session.get(url, timeout=60)
        r.raise_for_status()
        for info in r.json()["InformationList"]["Information"]:
            (PC_CACHE / f"syn_{info['CID']}.json").write_text(json.dumps(info.get("Synonym", [])), encoding="utf-8")
        time.sleep(0.3)
    for c in cids:
        p = PC_CACHE / f"syn_{c}.json"
        out[c] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    return out


def pubchem_titles(cids: list[int]) -> dict[int, str]:
    path = PC_CACHE / "titles.json"
    have = {int(k): v for k, v in json.loads(path.read_text(encoding="utf-8")).items()} if path.exists() else {}
    todo = [c for c in cids if c not in have]
    for i in range(0, len(todo), 150):
        chunk = todo[i:i + 150]
        r = _session.get(f"{PUBCHEM}/compound/cid/{','.join(map(str, chunk))}/property/Title/JSON", timeout=60)
        r.raise_for_status()
        for p in r.json()["PropertyTable"]["Properties"]:
            have[int(p["CID"])] = p.get("Title", "")
        time.sleep(0.3)
    path.write_text(json.dumps(have), encoding="utf-8")
    return {c: have.get(c, "") for c in cids}


def primary_cas(synonyms: list[str]) -> str | None:
    """PubChem lists the primary CAS RN as the first CAS-shaped synonym."""
    for s in synonyms:
        if cas_ok(s):
            return s
    return None


CHEM_MORPH_RE = re.compile(
    r"chlor|brom|fluor|iod|methyl|ethyl|propyl|butyl|pentyl|hexyl|octyl|nonyl|decyl|phenyl|benz|phen|naphth|"
    r"phosph|thio|sulf|sulph|amino|amido|amide|amine|anilin|oxy|hydrox|carb|acid|ester|nitro|cyano|nitril|"
    r"triazin|pyrid|pyrimid|imidaz|azol|furan|pyran|dioxin|glyc|acet|ylidene|cyclo|dien|quinol|indol|urea|"
    r"phthal|chromen|steroid|androst|pregn|estr|mercur|plumb|stann|arsen|cadm|ate\b|ite\b|ide\b|ol\b|one\b|ine\b"
)
LOCANT_RE = re.compile(r"\d,\d|\d-[A-Za-z]|\b[NOSP],|\b[NOSP]-|\(\d|\d\)|[α-ω]-|\b(?:alpha|beta|gamma|delta|cis|trans|ortho|para|meta|tert|sec|iso)\b", re.I)
TAG_RE = re.compile(r"\s*[\[(](?:ISO|INN|MI|TN|USAN|USP|BAN|JAN|DCF|WHO-DD|VANDF|MART\.?|HSDB|EP MONOGRAPH|II|USP/INN|USAN:INN|INN:BAN)[^\])]*[\])]\s*$", re.I)
JUNK_RE = re.compile(r"special order|\bsize\b|ig/ml|µg/ml|ug/ml|mg/ml|\bin (?:isooctane|cyclohexane|methanol|acetonitrile|hexane|toluene|acetone)\b|"
                     r"\bsolution\b|\bstandard\b|\bgrade\b|\bpestanal\b|\bvetranal\b|\btechnical\b|\banalytical\b|\bmixture\b|%|®|™", re.I)


def keep_pubchem_synonym(s: str, base_keys: set[str]) -> str | None:
    """Return a cleaned synonym usable as a matching string, or None.

    Kept: extensions of a known name of the same substance ('metallic lead'), or systematic names
    (two nomenclature morphemes, or a locant plus one morpheme). Trade names, codes, formulas,
    homeopathic labels and catalogue entries are dropped."""
    t = TAG_RE.sub("", norm_text(s)).strip()
    if not (6 <= len(t) <= 80) or cas_ok(t) or REGISTRY_RE.match(t) or JUNK_RE.search(t):
        return None
    if re.fullmatch(r"(?:[A-Z][a-z]?\d*)+(?:[+-]\d*)?", t.replace(" ", "")):
        return None
    if re.search(r"\b[A-Z]{2,}[- ]?\d|\b\d{3,}\b", t) or (not re.search(r"[a-z]", t) and " " not in t and not LOCANT_RE.search(t)):
        return None
    key = norm_alias(t)
    if any(k and (key.startswith(k + " ") or key.endswith(" " + k)) for k in base_keys) and len(key.split()) <= 4:
        return t
    morphs = {m.group(0) for m in CHEM_MORPH_RE.finditer(t.lower())}
    if len(morphs) >= 2 or (morphs and LOCANT_RE.search(t)):
        return t
    return None


# --------------------------------------------------------------------------- Chemi

def chemi_name_aliases(raw: str) -> tuple[list[str], bool]:
    """Clean a Chemi name; returns (aliases, is_aggregate)."""
    s = norm_text(raw).strip()
    if "+" in s or "/" in s or re.search(r"\btotal\b|\bsum\b", s, re.I) and not re.search(r"\(total\)", s, re.I):
        return [], True
    s = re.sub(r"\s*\((?:total|e\+z|i ii iii iv)\)\s*", " ", s, flags=re.I).strip()
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", s)
    parts = [m.group(1), m.group(2)] if m else [s]
    out = [p.strip(" -") for p in parts if len(p.strip(" -")) >= 4]
    return out, False


# --------------------------------------------------------------------------- build

def build() -> None:
    seed_rows, alias_rows, review = [], [], []
    seed_cid: dict[str, int | None] = {}
    for canon, kind, fam, parent, names, abbrs, symbol in SEED:
        cid = pubchem_cid(names[0]) if kind == "compound" else None
        seed_cid[canon] = cid
    chemi = pd.read_csv(CHEMI, encoding="utf-8-sig")
    pcs = pd.read_csv(PC_SUMMARY, encoding="utf-8-sig")[["query_name", "cid", "cas_from_pubchem"]]
    chemi = chemi.merge(pcs, left_on="chemical", right_on="query_name", how="left")
    all_cids = sorted({c for c in seed_cid.values() if c} | {int(c) for c in chemi["cid"].dropna()})
    syn = pubchem_synonyms(all_cids)
    titles = pubchem_titles(all_cids)

    subs: dict[str, dict] = {}
    by_cas: dict[str, str] = {}

    def add_alias(sid: str, alias: str, rule: str, source: str) -> None:
        key = norm_alias(alias)
        if not key:
            return
        letters = re.sub(r"[^A-Za-z]", "", alias)
        if key in CONTEXT_METAL_ALIASES:
            rule = "context_metal"
        elif rule == "name" and (len(letters) <= 3 or (not re.search(r"[a-z]", alias) and len(letters) <= 6)):
            rule = "abbrev_strict" if len(letters.rstrip("s")) <= 3 and not re.search(r"\d", alias) else "abbrev"
        alias_rows.append({"substance_id": sid, "alias": alias, "alias_key": key, "rule": rule, "source": source})

    chemi_by_key: dict[str, tuple[str, int | None]] = {}
    chemi_by_cid: dict[int, str] = {}
    for r in chemi.itertuples(index=False):
        if isinstance(r.cas_from_chemi, str) and cas_ok(r.cas_from_chemi):
            cid = int(r.cid) if pd.notna(r.cid) else None
            for a in chemi_name_aliases(r.chemical)[0]:
                chemi_by_key.setdefault(norm_alias(a), (r.cas_from_chemi, cid))
            if cid:
                chemi_by_cid.setdefault(cid, r.cas_from_chemi)

    for canon, kind, fam, parent, names, abbrs, symbol in SEED:
        cid = seed_cid[canon]
        cas = primary_cas(syn.get(cid, [])) if cid else None
        if kind == "compound":
            chemi_hit = next((chemi_by_key[norm_alias(n)] for n in (canon,) + names if norm_alias(n) in chemi_by_key), None)
            if chemi_hit:
                cas, cid = chemi_hit[0], chemi_hit[1] or cid
            elif cid in chemi_by_cid:
                cas = chemi_by_cid[cid]
            elif cid:
                syn_set = set(syn.get(cid, []))
                alt = next((c for c in chemi["cas_from_chemi"].dropna() if c in syn_set and cas_ok(c)), None)
                cas = alt or cas
        sid = f"CAS:{cas}" if cas else f"GRP:{slug(canon)}"
        if kind == "compound" and not cas:
            sid = f"CID:{cid}" if cid else f"NAME:{slug(canon)}"
        review.append({"seed_name": canon, "kind": kind, "query": names[0], "pubchem_cid": cid,
                       "pubchem_title": titles.get(cid, "") if cid else "", "cas": cas or "NR"})
        subs[sid] = {"substance_id": sid, "canonical_name": canon, "kind": kind, "family": fam,
                     "parent_name": parent or "NR", "cas": cas or "NR", "pubchem_cid": cid or "NR",
                     "pubchem_title": titles.get(cid, "NR") if cid else "NR", "in_seed": True, "in_chemi": False,
                     "chemi_name": "NR", "ambiguity_flag": False, "ambiguity_note": "NR"}
        if cas:
            by_cas[cas] = sid
        for n in names:
            add_alias(sid, n, "context_metal" if n in CONTEXT_METAL_ALIASES else "name", "seed")
        for a in abbrs:
            letters = re.sub(r"[^A-Za-z]", "", a)
            strict = len(letters.rstrip("s")) <= 3 and not re.search(r"\d", a)
            add_alias(sid, a, "abbrev_strict" if strict else "abbrev", "seed")
        if symbol:
            add_alias(sid, symbol, "symbol", "seed")

    for r in chemi.itertuples(index=False):
        cas = r.cas_from_chemi if isinstance(r.cas_from_chemi, str) else None
        cid = int(r.cid) if pd.notna(r.cid) else None
        aliases, aggregate = chemi_name_aliases(r.chemical)
        notes = []
        if cas and not cas_ok(cas):
            notes.append(f"Chemi CAS {cas} fails checksum")
            cas = None
        pc_cas = set(syn.get(cid, [])) if cid else set()
        if cas and cid and cas not in pc_cas:
            notes.append(f"Chemi CAS {cas} not among PubChem CID {cid} synonyms")
        sid = by_cas.get(cas) if cas else None
        if sid is None:
            sid = f"CAS:{cas}" if cas else (f"CID:{cid}" if cid else f"NAME:{slug(r.chemical)}")
        fam = LEVEL3_FAMILY.get(r.level3, "NR") if isinstance(r.level3, str) else "NR"
        if sid in subs:
            s = subs[sid]
            if s["in_chemi"]:
                notes.append(f"CAS shared by Chemi entries '{s['chemi_name']}' and '{r.chemical}'")
            s["in_chemi"] = True
            s["chemi_name"] = r.chemical if s["chemi_name"] == "NR" else f"{s['chemi_name']} | {r.chemical}"
            if s["family"] == "NR":
                s["family"] = fam
        else:
            title = titles.get(cid, "") if cid else ""
            systematic = len(title) > 30 or ", " in title
            canon = (aliases[0] if aliases else r.chemical) if (systematic or not title) else title
            subs[sid] = {"substance_id": sid, "canonical_name": canon,
                         "kind": "aggregate" if aggregate else "compound", "family": fam, "parent_name": "NR",
                         "cas": cas or "NR", "pubchem_cid": cid or "NR", "pubchem_title": title or "NR",
                         "in_seed": False, "in_chemi": True, "chemi_name": r.chemical,
                         "ambiguity_flag": False, "ambiguity_note": "NR"}
            if cas:
                by_cas[cas] = sid
        if notes:
            s = subs[sid]
            s["ambiguity_flag"] = True
            s["ambiguity_note"] = "; ".join(([] if s["ambiguity_note"] == "NR" else [s["ambiguity_note"]]) + notes)
        for a in aliases:
            add_alias(sid, a, "name", "chemi")
        title = titles.get(cid, "") if cid else ""
        if title and not aggregate:
            add_alias(sid, title, "name", "pubchem_title")

    base_keys_by_sid: dict[str, set[str]] = {}
    for r in alias_rows:
        if r["rule"] in ("name", "context_metal"):
            base_keys_by_sid.setdefault(r["substance_id"], set()).add(r["alias_key"])
    for sid, s in subs.items():
        cid = s["pubchem_cid"]
        if cid == "NR" or s["kind"] != "compound":
            continue
        for sy in syn.get(int(cid), [])[:60]:
            kept = keep_pubchem_synonym(sy, base_keys_by_sid.get(sid, set()))
            if kept:
                add_alias(sid, kept, "name", "pubchem_synonym")
    alias_rows[:] = [r for r in alias_rows if not (r["source"] == "pubchem_synonym" and r["rule"] != "name")]

    secondary: dict[str, set[str]] = {}
    for sid, s in subs.items():
        if s["pubchem_cid"] != "NR" and s["kind"] == "compound":
            for c in syn.get(int(s["pubchem_cid"]), []):
                if cas_ok(c) and c != s["cas"]:
                    secondary.setdefault(c, set()).add(sid)
    primary = {s["cas"] for s in subs.values() if s["cas"] != "NR"}
    for s in subs.values():
        s["cas_secondary"] = "NR"
    for c, sids in secondary.items():
        if len(sids) == 1 and c not in primary:
            s = subs[next(iter(sids))]
            s["cas_secondary"] = c if s["cas_secondary"] == "NR" else s["cas_secondary"] + "|" + c

    names = {s["canonical_name"]: sid for sid, s in subs.items()}
    for s in subs.values():
        p = s["parent_name"]
        s["parent_id"] = names.get(p, "NR") if p != "NR" else "NR"

    pri = {"seed": 0, "chemi": 1, "pubchem_title": 2, "pubchem_synonym": 3}
    al = pd.DataFrame(alias_rows)
    al["_p"] = al["source"].map(pri)
    al = al.sort_values(["_p", "substance_id", "alias"]).drop_duplicates(["substance_id", "alias_key", "rule"])
    curated_keys = set(al.loc[al["source"] != "pubchem_synonym", "alias_key"])
    al = al[~((al["source"] == "pubchem_synonym") & al["alias_key"].isin(curated_keys))]
    # case-insensitive keys claimed by several substances: the highest-priority source keeps the key
    ci = al["rule"].isin(["name", "context_metal"])
    best = al[ci].groupby("alias_key")["_p"].transform("min")
    al = al[~ci | (al["_p"] <= best.reindex(al.index).fillna(9))]
    ci = al["rule"].isin(["name", "context_metal"])
    owners = al[ci].groupby("alias_key")["substance_id"].nunique()
    still = owners[owners > 1]
    al["shared_key"] = ci & al["alias_key"].isin(set(still.index))
    al = al.drop(columns="_p")
    for key in still.index:
        sids = sorted(al.loc[al["shared_key"] & (al["alias_key"] == key), "substance_id"].unique())
        for sid in sids:
            s = subs[sid]
            s["ambiguity_flag"] = True
            note = f"alias '{key}' also names {', '.join(x for x in sids if x != sid)}"
            s["ambiguity_note"] = note if s["ambiguity_note"] == "NR" else s["ambiguity_note"] + "; " + note

    sub_df = pd.DataFrame(subs.values())
    sub_df["n_aliases"] = sub_df["substance_id"].map(al.groupby("substance_id").size()).fillna(0).astype(int)
    sub_df = sub_df.sort_values(["in_seed", "family", "canonical_name"], ascending=[False, True, True])
    sub_df.to_csv(DATA / "substances.csv", index=False, encoding="utf-8-sig")
    al.sort_values(["substance_id", "rule", "alias"]).to_csv(DATA / "substance_aliases.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(review).to_csv(REPORTS / "t3_seed_resolution.csv", index=False, encoding="utf-8-sig")
    rep = {
        "n_substances": int(len(sub_df)),
        "by_source": {"seed_only": int((sub_df.in_seed & ~sub_df.in_chemi).sum()),
                      "chemi_only": int((~sub_df.in_seed & sub_df.in_chemi).sum()),
                      "seed_and_chemi": int((sub_df.in_seed & sub_df.in_chemi).sum())},
        "by_kind": sub_df["kind"].value_counts().to_dict(),
        "with_cas": int((sub_df["cas"] != "NR").sum()),
        "family_NR": int((sub_df["family"] == "NR").sum()),
        "ambiguity_flag": int(sub_df["ambiguity_flag"].sum()),
        "n_aliases": int(len(al)),
        "aliases_by_rule": al["rule"].value_counts().to_dict(),
        "aliases_by_source": al["source"].value_counts().to_dict(),
        "shared_keys_unresolved": int((still > 1).sum()),
    }
    (REPORTS / "t3_dictionary_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    build()
