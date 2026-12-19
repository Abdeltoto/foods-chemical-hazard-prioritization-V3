"""T4 — Merge validated table records and LLM text records into data/evidence_records.parquet.

Only real extractions are merged (the mock LLM output is excluded). Each source must have been
checked by validate_records.py first; the validation status and errors are kept with every record.
A record without page or source passage is dropped (§16: information non traçable ⇒ information non validée).
"""
from __future__ import annotations

import json

import pandas as pd

from paths_v2 import DATA, REPORTS

SOURCES = ["t4_table_records_validated.parquet", "t4_llm_records_validated.parquet"]


def main() -> None:
    parts = []
    for name in SOURCES:
        p = DATA / name
        if p.exists():
            df = pd.read_parquet(p)
            df = df[~df["extractor"].str.startswith("mock")]
            parts.append(df)
            print(f"{name}: {len(df)} records")
    ev = pd.concat(parts, ignore_index=True)
    page = pd.to_numeric(ev["page"], errors="coerce")
    passage = ev["source_passage"].fillna("").astype(str).str.strip()
    traceable = page.notna() & (page >= 1) & ~passage.isin(["", "NR"])
    n_untraceable = int((~traceable).sum())
    ev = ev[traceable]
    ev.to_parquet(DATA / "evidence_records.parquet", index=False)
    ev.to_csv(DATA / "evidence_records.csv", index=False, encoding="utf-8-sig")
    v = ev[ev["validation_status"] == "valid"]
    rep = {
        "n_records": len(ev), "n_valid": len(v), "excluded_no_page_or_passage": n_untraceable,
        "by_method": ev.groupby("extraction_method")["validation_status"].value_counts().unstack(fill_value=0).to_dict("index"),
        "valid_by_variable": v["variable"].value_counts().to_dict(),
        "valid_documents": int(v["doc_id"].nunique()), "valid_substances": int(v["chemical_canonical"].nunique()),
    }
    (REPORTS / "evidence_records_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
