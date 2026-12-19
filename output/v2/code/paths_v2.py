from pathlib import Path

CODE = Path(__file__).resolve().parent
V2 = CODE.parent
OUT = V2.parent
ROOT = OUT.parent
CORPUS = ROOT / "revue de litirature 2 classés"
DATA = V2 / "data"
CACHE = V2 / "cache" / "t1"
REPORTS = V2 / "reports"
for p in (DATA, CACHE, REPORTS):
    p.mkdir(parents=True, exist_ok=True)
