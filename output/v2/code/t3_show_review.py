"""Print review rows with the mention marked [[...]] (helper for reading t3_review_sample*.csv)."""
from __future__ import annotations

import sys

import pandas as pd

from paths_v2 import REPORTS

CTX = 90


def marked(context: str, surface: str) -> str:
    best, pos = None, context.find(surface)
    while pos != -1:
        if best is None or abs(pos - CTX) < abs(best - CTX):
            best = pos
        pos = context.find(surface, pos + 1)
    if best is None:
        return context
    return context[:best] + "[[" + surface + "]]" + context[best + len(surface):]


def main() -> None:
    path = REPORTS / (sys.argv[1] if len(sys.argv) > 1 else "t3_review_sample.csv")
    samples = sys.argv[2].split(",") if len(sys.argv) > 2 else None
    s = pd.read_csv(path, encoding="utf-8-sig", keep_default_na=False)
    if samples:
        s = s[s["sample"].isin(samples)]
    for r in s.itertuples():
        print(f"{r.review_id} {r.sample} {r.doc_id} p{r.page} {r.canonical_name} {r.reason} | {marked(r.context, r.surface)}")


if __name__ == "__main__":
    main()
