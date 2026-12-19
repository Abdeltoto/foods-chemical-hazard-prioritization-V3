"""End to end on a generated PDF: T1 -> T1b -> T3 -> T4 tables -> validation. No copyrighted file, no API key."""
import json
import shutil

import pandas as pd
import pytest

from conftest import CODE, REPO, make_synthetic_pdf, run_stage


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("run")
    make_synthetic_pdf(root / "corpus" / "synthetic.pdf")
    (root / "data").mkdir()
    for f in ("substances.csv", "substance_aliases.csv"):
        shutil.copy2(REPO / "demo" / "dictionary" / f, root / "data" / f)
    for stage, args, cwd in [("t1_preprocess.py", ["--workers", "1"], CODE), ("t1b_caption_tables.py", [], CODE),
                             (str(REPO / "pipeline_runner" / "shims" / "t3_tag_corpus_no_v1.py"), [], REPO)]:
        p = run_stage(stage, root, *args, cwd=cwd)
        assert p.returncode == 0, p.stderr[-1500:]
    from pipeline_runner.compat import ensure_t1b_schema
    ensure_t1b_schema(root / "data")
    p = run_stage("t4_tables.py", root)
    assert p.returncode == 0, p.stderr[-1500:]
    return root


def test_document_and_text_extracted(run_dir):
    docs = pd.read_csv(run_dir / "data" / "documents.csv", encoding="utf-8-sig")
    assert len(docs) == 1 and docs["doc_id"].iloc[0].startswith("D")
    blocks = pd.read_parquet(run_dir / "data" / "blocks.parquet")
    assert blocks["text_raw"].str.contains("aflatoxin B1", case=False).any()


def test_substances_tagged(run_dir):
    tags = pd.read_csv(run_dir / "data" / "doc_substances.csv", encoding="utf-8-sig")
    names = set(tags.loc[tags["tagged"], "canonical_name"].str.lower())
    assert any("aflatoxin b1" in n for n in names)


def test_table_records_are_traceable_and_valid(run_dir):
    recs = [json.loads(ln) for ln in (run_dir / "data" / "t4_table_records.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert recs, "the ruled synthetic table must give records"
    for r in recs:
        assert r["page"] == 1 and r["source_passage"] not in (None, "", "NR")      # every record points to its source
        assert r["extraction_method"] == "rule"
    p = run_stage("validate_records.py", run_dir, str(run_dir / "data" / "t4_table_records.jsonl"))
    assert p.returncode == 0, p.stderr[-1500:]
    rep = json.loads((run_dir / "data" / "t4_table_records_validation_report.json").read_text(encoding="utf-8"))
    assert rep["n_invalid"] == 0 and rep["n_valid"] == len(recs)
