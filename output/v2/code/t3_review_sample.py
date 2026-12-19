"""T3 — Draw the review samples (fixed seed).

  python t3_review_sample.py 13   t3_review_sample.csv      development round (rules tuned on it)
  python t3_review_sample.py 2026 t3_acceptance_sample.csv  acceptance round (drawn after the last rule change)

Writes the CSV in output/v2/reports/ with an empty `judgement` column:
  lead_doc        50 documents tagged Lead; up to 3 accepted main-text mentions each
  lead_rejected   40 rejected 'lead' candidates in main text (what the rules miss)
  ambiguous       10 accepted mentions for each other ambiguous alias (tin, DON, TeA, PAs, AGEs, Pb)
  random          50 random accepted main-text mentions, all substances
Judgement codes: correct / wrong / unclear.
"""
from __future__ import annotations

import sys

import pandas as pd

from paths_v2 import DATA, REPORTS

LEAD = "CAS:7439-92-1"
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 13
OUT_NAME = sys.argv[2] if len(sys.argv) > 2 else "t3_review_sample.csv"


def main() -> None:
    m = pd.read_parquet(DATA / "substance_mentions.parquet")
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name"]]
    main_acc = m[m["accepted"] & (m["zone"] == "main")]
    parts = []

    lead = main_acc[main_acc["substance_id"] == LEAD]
    lead_docs = pd.Series(sorted(lead["doc_id"].unique())).sample(50, random_state=SEED)
    for d in lead_docs:
        g = lead[lead["doc_id"] == d]
        parts.append(g.sample(min(3, len(g)), random_state=SEED).assign(sample="lead_doc"))

    rej = m[(m["substance_id"] == LEAD) & ~m["accepted"] & (m["zone"] == "main") & (m["rule"] == "context_metal")]
    parts.append(rej.sample(min(40, len(rej)), random_state=SEED).assign(sample="lead_rejected"))

    amb = {"tin": "context_metal", "DON": None, "TeA": None, "PAs": None, "AGEs": None, "Pb": "symbol"}
    for surface, rule in amb.items():
        g = main_acc[main_acc["surface"].str.lower() == surface.lower()] if rule == "context_metal" else main_acc[main_acc["surface"] == surface]
        if rule:
            g = g[g["rule"] == rule]
        if len(g):
            parts.append(g.sample(min(10, len(g)), random_state=SEED).assign(sample=f"ambiguous_{surface}"))

    parts.append(main_acc.sample(50, random_state=SEED).assign(sample="random"))

    s = pd.concat(parts, ignore_index=True).merge(docs, on="doc_id", how="left")
    s.insert(0, "review_id", [f"R{i:03d}" for i in range(1, len(s) + 1)])
    s["judgement"] = ""
    s["note"] = ""
    cols = ["review_id", "sample", "doc_id", "pdf_name", "page", "zone", "surface", "canonical_name", "rule", "reason",
            "accepted", "context", "judgement", "note"]
    s[cols].to_csv(REPORTS / OUT_NAME, index=False, encoding="utf-8-sig")
    print(s["sample"].value_counts().to_string())


if __name__ == "__main__":
    main()
