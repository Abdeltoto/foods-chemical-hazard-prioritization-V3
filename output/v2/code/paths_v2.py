"""Filesystem layout of the pipeline.

Defaults are exactly those of the original study (baseline commit 07cf2aa): every path is derived
from the location of this file, so an existing checkout behaves identically.

Optional environment variables redirect the *inputs and outputs* without touching the code, which is
what lets a demonstration run write to its own directory instead of overwriting research outputs:

  FCHP_CORPUS   folder holding the PDF corpus            (default: <repo>/revue de litirature 2 classés)
  FCHP_DATA     folder for parquet/csv/jsonl outputs     (default: <repo>/output/v2/data)
  FCHP_CACHE    folder for the T1 parsing cache          (default: <repo>/output/v2/cache/t1)
  FCHP_REPORTS  folder for reports and run logs          (default: <repo>/output/v2/reports)
  FCHP_ROOT     base for `rel_path` of documents and for the external inputs under `trie/`
                (default: <repo>)

No scientific parameter is read from the environment.
"""
import os
from pathlib import Path


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


CODE = Path(__file__).resolve().parent
V2 = CODE.parent
OUT = V2.parent
ROOT = _env_path("FCHP_ROOT", OUT.parent)
CORPUS = _env_path("FCHP_CORPUS", ROOT / "revue de litirature 2 classés")
DATA = _env_path("FCHP_DATA", V2 / "data")
CACHE = _env_path("FCHP_CACHE", V2 / "cache" / "t1")
REPORTS = _env_path("FCHP_REPORTS", V2 / "reports")
for p in (DATA, CACHE, REPORTS):
    p.mkdir(parents=True, exist_ok=True)
