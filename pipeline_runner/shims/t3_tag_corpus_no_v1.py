"""Run output/v2/code/t3_tag_corpus.py unchanged, except for its optional 'v1 vs v2' comparison.

That comparison reads `output/data/chemical_mentions.csv`, an output of an earlier version of the
study that is not distributed. Everything the script writes for later steps (substance_mentions.parquet,
doc_substances.csv, t3_tagging_report.json) is produced before the comparison and is unaffected.
When the v1 file exists, the original behaviour is kept.
"""
import os
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[2] / "output" / "v2" / "code"
sys.path.insert(0, str(CODE))
import pandas as pd  # noqa: E402

import t3_tag_corpus as t3  # noqa: E402

if __name__ == "__main__":
    if not (t3.OUT / "data" / "chemical_mentions.csv").exists():
        print("note: v1 comparison skipped (output/data/chemical_mentions.csv is not distributed)", flush=True)
        t3.compare_v1 = lambda ds: pd.DataFrame(columns=["chemical", "v1_docs", "v2_docs", "both", "v1_only", "v2_only"])
    t3.main()
