"""T3 — Tag substance mentions in the full text of every canonical document.

Input : output/v2/data/blocks.parquet (T1), substances.csv + substance_aliases.csv (t3_build_dictionary.py)
Output: output/v2/data/substance_mentions.parquet  every candidate, accepted or rejected, with page and reason
        output/v2/data/doc_substances.csv          one row per (document, substance)
        output/v2/reports/t3_tagging_report.json, t3_v1_vs_v2.csv

A document is tagged with a substance when at least one accepted mention lies in the main text
(not in the reference list nor in acknowledgements / funding / declarations).
Line-end hyphenation ('cad-\\nmium') is joined before matching; offsets refer to that joined text.
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ProcessPoolExecutor

import pandas as pd
import pyarrow.parquet as pq

from paths_v2 import DATA, OUT, REPORTS
from substance_matcher import Dictionary, adjudicate, tokenize

REF_RE = re.compile(r"^\W*(?:[\divxlc]+\.?\s*)?(?:references?|bibliography|literature cited|works cited|reference list|"
                    r"cited literature|références|bibliographie|referencias|literatur)\W*$", re.I)
BACK_RE = re.compile(r"^\W*(?:[\divx]+\.?\s*)?(?:acknowledge?ments?|funding|financial support|author contributions?|"
                     r"conflicts? of interests?|declaration of (?:competing|conflicting) interests?|competing interests?|"
                     r"credit authorship|data availability|ethics statement|disclosure)\b", re.I)
HYPHEN_BREAK_RE = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
SOFT_HYPHEN_RE = re.compile(r"\u00ad\s*")
CTX = 90

_D: Dictionary | None = None


def _init() -> None:
    global _D
    _D = Dictionary.load(DATA)


def zone_of(section: str) -> str:
    s = (section or "").strip()
    if REF_RE.match(s):
        return "references"
    if BACK_RE.match(s):
        return "back_matter"
    return "main"


def tag_doc(args) -> list[dict]:
    doc_id, blocks = args
    d = _D
    units, meta = [], []
    for page, block_no, kind, section, text in blocks:
        text = HYPHEN_BREAK_RE.sub("", SOFT_HYPHEN_RE.sub("", text or ""))
        toks = tokenize(text)
        ms = d.candidates(text, toks)
        units.append((text, toks, ms))
        meta.append((page, block_no, kind, zone_of(section)))
    if not any(ms for _, _, ms in units):
        return []
    adjudicate(units, d, "\n".join(u[0] for u in units))
    rows = []
    for (text, _toks, ms), (page, block_no, kind, zone) in zip(units, meta):
        for m in ms:
            rows.append({
                "doc_id": doc_id, "page": page, "block_no": block_no, "block_kind": kind, "zone": zone,
                "start": m.start, "end": m.end, "surface": m.surface, "substance_id": m.substance_id,
                "canonical_name": d.name.get(m.substance_id, "NR"), "family": d.family.get(m.substance_id, "NR"),
                "rule": m.rule, "accepted": m.accepted, "reason": m.reason,
                "ambiguity_flag": m.ambiguity_flag, "ambiguity_note": m.ambiguity_note or "NR",
                "context": text[max(0, m.start - CTX):m.end + CTX].replace("\n", " "),
            })
    return rows


def load_blocks() -> dict[str, list]:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    keep = set(docs.loc[~docs["is_duplicate"].astype(bool), "doc_id"])
    b = pq.read_table(DATA / "blocks.parquet", columns=["doc_id", "page", "block_no", "kind", "section", "text_raw"]).to_pandas()
    b = b[(b["kind"] != "header_footer") & b["doc_id"].isin(keep)].sort_values(["doc_id", "page", "block_no"])
    out: dict[str, list] = {}
    for doc_id, g in b.groupby("doc_id", sort=False):
        out[doc_id] = list(zip(g["page"].astype(int), g["block_no"].astype(int), g["kind"], g["section"].fillna(""), g["text_raw"]))
    return out


def summarize(m: pd.DataFrame) -> pd.DataFrame:
    acc = m[m["accepted"]]
    g = acc.groupby(["doc_id", "substance_id"])
    out = pd.DataFrame({
        "canonical_name": g["canonical_name"].first(),
        "family": g["family"].first(),
        "n_main": g["zone"].apply(lambda z: int((z == "main").sum())),
        "n_references": g["zone"].apply(lambda z: int((z == "references").sum())),
        "n_back_matter": g["zone"].apply(lambda z: int((z == "back_matter").sum())),
        "n_pages_main": acc[acc["zone"] == "main"].groupby(["doc_id", "substance_id"])["page"].nunique(),
        "first_page_main": acc[acc["zone"] == "main"].groupby(["doc_id", "substance_id"])["page"].min(),
        "rules": g["reason"].apply(lambda r: "|".join(sorted(set(r)))),
        "ambiguity_flag": g["ambiguity_flag"].any(),
    }).reset_index()
    out["n_pages_main"] = out["n_pages_main"].fillna(0).astype(int)
    out["first_page_main"] = out["first_page_main"].fillna(-1).astype(int)
    out["tagged"] = out["n_main"] >= 1
    return out


def compare_v1(ds: pd.DataFrame) -> pd.DataFrame:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name", "is_duplicate"]]
    v1 = pd.read_csv(OUT / "data" / "chemical_mentions.csv", encoding="utf-8-sig").merge(docs, on="pdf_name")
    v1 = v1[~v1["is_duplicate"].astype(bool)]
    v2 = ds[ds["tagged"]]
    rows = []
    for chem, g in v1.groupby("chemical"):
        a = set(g["doc_id"])
        b = set(v2.loc[v2["canonical_name"] == chem, "doc_id"])
        rows.append({"chemical": chem, "v1_docs": len(a), "v2_docs": len(b), "both": len(a & b),
                     "v1_only": len(a - b), "v2_only": len(b - a)})
    return pd.DataFrame(rows).sort_values("v1_docs", ascending=False)


def main() -> None:
    t0 = time.time()
    blocks = load_blocks()
    print(f"docs {len(blocks)} loaded in {time.time() - t0:.0f}s", flush=True)
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=6, initializer=_init) as ex:
        for i, r in enumerate(ex.map(tag_doc, blocks.items(), chunksize=8), 1):
            rows.extend(r)
            if i % 300 == 0:
                print(f"tagged {i}/{len(blocks)}  mentions {len(rows)}  {time.time() - t0:.0f}s", flush=True)
    m = pd.DataFrame(rows)
    m.to_parquet(DATA / "substance_mentions.parquet", index=False)
    ds = summarize(m)
    ds.to_csv(DATA / "doc_substances.csv", index=False, encoding="utf-8-sig")
    cmp = compare_v1(ds)
    cmp.to_csv(REPORTS / "t3_v1_vs_v2.csv", index=False, encoding="utf-8-sig")
    rep = {
        "n_docs": len(blocks),
        "n_candidates": int(len(m)),
        "n_accepted": int(m["accepted"].sum()),
        "accepted_by_zone": m[m["accepted"]]["zone"].value_counts().to_dict(),
        "reasons": m["reason"].value_counts().to_dict(),
        "n_doc_substance_tags": int(ds["tagged"].sum()),
        "n_docs_with_any_tag": int(ds.loc[ds["tagged"], "doc_id"].nunique()),
        "n_substances_tagged": int(ds.loc[ds["tagged"], "substance_id"].nunique()),
        "mentions_ambiguity_flag": int(m["ambiguity_flag"].sum()),
        "seconds": round(time.time() - t0),
    }
    (REPORTS / "t3_tagging_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    print(cmp.head(25).to_string())


if __name__ == "__main__":
    main()
