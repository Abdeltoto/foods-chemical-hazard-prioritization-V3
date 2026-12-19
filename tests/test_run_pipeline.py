"""run_pipeline.py: argument rules, evidence-class labelling, skipped stages, no API key needed."""
import json
import shutil
import subprocess
import sys

import pytest

from conftest import REPO, make_synthetic_pdf

RUN = [sys.executable, str(REPO / "run_pipeline.py")]


def test_research_mode_requires_explicit_provider(tmp_path):
    p = subprocess.run([*RUN, "--mode", "research", "--corpus", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode != 0 and "requires --provider" in p.stderr


def test_real_provider_without_key_fails_before_any_work(tmp_path, monkeypatch):
    make_synthetic_pdf(tmp_path / "corpus" / "s.pdf")
    (tmp_path / "work" / "data").mkdir(parents=True)
    for f in ("substances.csv", "substance_aliases.csv"):
        shutil.copy2(REPO / "demo" / "dictionary" / f, tmp_path / "work" / "data" / f)
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
    p = subprocess.run([*RUN, "--mode", "research", "--corpus", str(tmp_path / "corpus"), "--workdir", str(tmp_path / "work"),
                        "--provider", "openai"], capture_output=True, text=True, env=env)
    assert p.returncode == 1 and "OPENAI_API_KEY is not set" in p.stdout


def test_mock_run_is_labelled_and_skips_external_stages(tmp_path):
    make_synthetic_pdf(tmp_path / "proj" / "corpus" / "synthetic.pdf")
    work = tmp_path / "work"
    (work / "data").mkdir(parents=True)
    for f in ("substances.csv", "substance_aliases.csv"):
        shutil.copy2(REPO / "demo" / "dictionary" / f, work / "data" / f)
    p = subprocess.run([*RUN, "--mode", "research", "--corpus", str(tmp_path / "proj" / "corpus"), "--root", str(tmp_path / "proj"),
                        "--workdir", str(work), "--provider", "mock"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-500:]
    prov = json.loads((work / "RUN_PROVENANCE.json").read_text(encoding="utf-8"))
    assert prov["evidence_class"] == "synthetic_mock"
    assert "MUST NOT be interpreted as scientific evidence" in prov["interpretation"]
    assert prov["prompt_file_sha256"] == "fbc721d0e1081c70ac8f50339bb47d0658086f7c690d84a195ca3d658eecc21b"
    skipped = {s["stage"] for s in prov["stages"] if s["status"] == "SKIPPED"}
    assert {"t7_exposure", "human_validation", "t8_priority"} <= skipped
    assert (work / "RUN_BANNER.txt").read_text(encoding="utf-8").startswith("EVIDENCE CLASS: synthetic_mock")
    # mock records never reach the merged evidence file
    merged = work / "data" / "evidence_records.parquet"
    if merged.exists():
        import pandas as pd
        assert not pd.read_parquet(merged)["extractor"].astype(str).str.contains("mock").any()
