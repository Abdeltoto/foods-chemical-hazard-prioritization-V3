#!/usr/bin/env python3
"""Detect unintended methodological change between the original release and this revision.

Two independent checks:
  1. SOURCE: every file under output/v2/code that differs from the baseline commit is listed. The only
     expected difference is paths_v2.py (FCHP_* overrides, defaults unchanged).
  2. BEHAVIOUR: a generated synthetic PDF is processed by the baseline code (extracted with `git archive`)
     and by the current code (T1, T1b, T3 tagging, T4 tables); the outputs are compared cell by cell.

    python scripts/compare_with_baseline.py [--baseline 7a05b90] [--report reports/baseline_comparison.json]

Exit code 0 = identical scientific code paths and identical outputs; 1 = a difference to be explained.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from conftest import make_synthetic_pdf  # noqa: E402

CORPUS_NAME = "revue de litirature 2 classés"
EXPECTED_SOURCE_DIFF = {"output/v2/code/paths_v2.py"}
STAGES = [("t1_preprocess.py", ["--workers", "1"]), ("t1b_caption_tables.py", []),
          ("t3_tag_corpus.py", []), ("t4_tables.py", [])]
VOLATILE = {"seconds_extract", "extracted_at", "processed_at", "created_at", "run_at", "seconds", "t1_seconds", "elapsed_s"}


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, check=True).stdout


def source_diff(base: str) -> list[str]:
    out = git("diff", "--name-status", base, "HEAD", "--", "output/v2/code", "output/v2/schema")
    changed = []
    for ln in out.splitlines():
        status, _, name = ln.partition("\t")
        changed.append(f"{status} {name}")
    return changed


def run(code: Path, env_extra: dict, stage: str, args: list[str], tolerate: bool = False) -> bool:
    env = {**os.environ, "PYTHONWARNINGS": "ignore", **env_extra}
    p = subprocess.run([sys.executable, stage, *args], cwd=code, env=env, capture_output=True, text=True)
    if p.returncode != 0 and not tolerate:
        raise RuntimeError(f"{stage} failed:\n{p.stderr[-800:]}")
    return p.returncode == 0


def fix_empty_t1b(data: Path) -> None:
    """Same neutral step as run_pipeline (pipeline_runner/compat.py), applied to both sides of the comparison."""
    sys.path.insert(0, str(REPO))
    from pipeline_runner.compat import ensure_t1b_schema
    ensure_t1b_schema(data)


def load(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    elif path.suffix == ".jsonl":
        df = pd.read_json(path, lines=True, dtype=False)
    else:
        df = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    df = df.drop(columns=[c for c in df.columns if c in VOLATILE or "path" in c.lower()], errors="ignore")
    cols = sorted(df.columns)
    df = df[cols].astype(str)
    return df.sort_values(cols).reset_index(drop=True)


def compare(base_data: Path, new_data: Path) -> dict:
    res = {}
    for name in ["documents.csv", "blocks.parquet", "pages.parquet", "tables.parquet", "table_regions.parquet",
                 "doc_substances.csv", "substance_mentions.parquet", "t4_table_records.jsonl"]:
        a, b = base_data / name, new_data / name
        if not a.exists() or not b.exists():
            res[name] = {"identical": a.exists() == b.exists(), "note": "absent in one or both"}
            continue
        da, db = load(a), load(b)
        same = da.shape == db.shape and da.equals(db)
        res[name] = {"identical": bool(same), "rows_baseline": len(da), "rows_revised": len(db)}
        if not same and da.shape == db.shape:
            res[name]["differing_columns"] = [c for c in da.columns if not da[c].equals(db[c])]
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default="7a05b90")
    ap.add_argument("--report", default=None)
    a = ap.parse_args()
    report: dict = {"baseline": a.baseline, "head": git("rev-parse", "HEAD").strip()}

    changed = source_diff(a.baseline)
    unexpected = [c for c in changed if c.split(" ", 1)[1] not in EXPECTED_SOURCE_DIFF]
    report["source_changes"] = changed
    report["unexpected_source_changes"] = unexpected

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        base = td / "base"
        base.mkdir()
        tar = subprocess.run(["git", "-C", str(REPO), "archive", a.baseline, "output/v2/code"], capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(base)], input=tar, check=True)
        pdf_dir = base / CORPUS_NAME
        make_synthetic_pdf(pdf_dir / "synthetic.pdf")
        bdata = base / "output" / "v2" / "data"
        bdata.mkdir(parents=True, exist_ok=True)
        for f in ("substances.csv", "substance_aliases.csv"):
            shutil.copy2(REPO / "demo" / "dictionary" / f, bdata / f)
        bcode = base / "output" / "v2" / "code"
        for st, args in STAGES:
            run(bcode, {}, st, args, tolerate=(st == "t3_tag_corpus.py"))   # v1 comparison file absent: crashes after writing
            if st == "t1b_caption_tables.py":
                fix_empty_t1b(bdata)

        rev = td / "rev"
        (rev / "data").mkdir(parents=True)
        shutil.copytree(pdf_dir, rev / CORPUS_NAME)
        for f in ("substances.csv", "substance_aliases.csv"):
            shutil.copy2(REPO / "demo" / "dictionary" / f, rev / "data" / f)
        env = {"FCHP_ROOT": str(rev), "FCHP_CORPUS": str(rev / CORPUS_NAME), "FCHP_DATA": str(rev / "data"),
               "FCHP_CACHE": str(rev / "cache"), "FCHP_REPORTS": str(rev / "reports")}
        rcode = REPO / "output" / "v2" / "code"
        for st, args in STAGES:
            if st == "t3_tag_corpus.py":
                run(REPO, env, "pipeline_runner/shims/t3_tag_corpus_no_v1.py", [])
            else:
                run(rcode, env, st, args)
                if st == "t1b_caption_tables.py":
                    fix_empty_t1b(rev / "data")
        report["outputs"] = compare(bdata, rev / "data")

    report["identical"] = (not unexpected) and all(v["identical"] for v in report["outputs"].values())
    txt = json.dumps(report, indent=2, ensure_ascii=False)
    if a.report:
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
