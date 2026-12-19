#!/usr/bin/env python3
"""Build the seed-only substance dictionary used by the demonstration mode.

The research dictionary (T3) combines the curated seed list with the Chemi export and PubChem. The
Chemi export (`trie/data/chemi_effects_24aug.csv`) is not distributed, so the demonstration
dictionary is built from the seed list and PubChem only. The original script
`output/v2/code/t3_build_dictionary.py` is imported unchanged; only its two input paths are pointed at
empty tables, and its PubChem cache is redirected to the demonstration workspace.

  python demo/build_demo_dictionary.py --out demo/dictionary      # needs network (PubChem), ~5 min
The result is committed under demo/dictionary/ so that demonstration runs need no network access.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "demo" / "dictionary"))
    ap.add_argument("--pubchem-cache", default=str(REPO / "workspace" / "pubchem_cache"))
    args = ap.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="fchp_dict_"))
    os.environ["FCHP_DATA"] = str(out)
    os.environ["FCHP_REPORTS"] = str(scratch / "reports")
    os.environ["FCHP_CACHE"] = str(scratch / "t1")
    sys.path.insert(0, str(REPO / "output" / "v2" / "code"))
    import pandas as pd

    import t3_build_dictionary as t3

    empty_chemi = scratch / "chemi_empty.csv"
    empty_pc = scratch / "pubchem_empty.csv"
    pd.DataFrame(columns=["chemical", "cas_from_chemi", "level3"]).to_csv(empty_chemi, index=False)
    pd.DataFrame(columns=["query_name", "cid", "cas_from_pubchem"]).to_csv(empty_pc, index=False)
    t3.CHEMI, t3.PC_SUMMARY = empty_chemi, empty_pc
    t3.PC_CACHE = Path(args.pubchem_cache)
    t3.PC_CACHE.mkdir(parents=True, exist_ok=True)
    t3.build()
    (out / "PROVENANCE.json").write_text(json.dumps({
        "built_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "builder": "demo/build_demo_dictionary.py wrapping output/v2/code/t3_build_dictionary.py (unchanged)",
        "inputs": ["output/v2/code/substances_seed.py", "PubChem PUG REST (public data, NCBI)"],
        "not_used": ["trie/data/chemi_effects_24aug.csv", "trie/data/pubchem_toxicity_summary.csv"],
        "note": "Seed-only dictionary: coverage is narrower than the research dictionary. Not a research result.",
    }, indent=2), encoding="utf-8")
    print("dictionary written to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
