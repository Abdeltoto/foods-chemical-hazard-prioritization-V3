"""Multi-model benchmark: claim identity, agreement, reference scoring and the report.

Synthetic records only: no API key, no network, no corpus.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("benchmark_models", REPO / "scripts" / "benchmark_models.py")
bench = importlib.util.module_from_spec(spec)
sys.modules["benchmark_models"] = bench
spec.loader.exec_module(bench)


def record(**over) -> dict:
    base = {
        "record_id": "T4L-D1-p1b1-0", "doc_id": "D1", "page": 1, "chemical_canonical": "aflatoxin B1",
        "food_category": "cereals", "variable": "concentration", "statistic": "mean",
        "value_raw": "2.5", "value_numeric": 2.5, "value_harmonized": 2.5,
        "unit_raw": "ug/kg", "unit_harmonized": "ug/kg", "extraction_method": "llm",
    }
    base.update(over)
    return base


def write_jsonl(path: Path, records: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    return path


# ---------------------------------------------------------------- claim identity

def test_claim_key_ignores_record_id_and_formatting():
    """Two models that read the same value make the same claim, however they wrote it."""
    a = record(record_id="T4L-D1-p1b1-0", value_raw="2.5", unit_raw="ug/kg")
    b = record(record_id="T4L-D1-p1b1-7", value_raw="2,5", unit_raw=" UG/KG ")
    assert bench.claim_key(a) == bench.claim_key(b)


def test_claim_key_separates_different_values_and_substances():
    assert bench.claim_key(record()) != bench.claim_key(record(value_harmonized=25.0, value_numeric=25.0))
    assert bench.claim_key(record()) != bench.claim_key(record(chemical_canonical="lead"))
    assert bench.claim_key(record()) != bench.claim_key(record(page=2))


def test_claim_key_falls_back_to_raw_value_when_not_harmonized():
    a = record(value_harmonized="NR", value_numeric="NR", value_raw="Group 2B", unit_harmonized="NR", unit_raw="NR")
    b = record(value_harmonized="NR", value_numeric="NR", value_raw="group 2b", unit_harmonized="NR", unit_raw="NR")
    assert bench.claim_key(a) == bench.claim_key(b)


def test_load_records_rejects_a_malformed_line(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(record()) + "\n{not json}\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        bench.load_records(path)


# ---------------------------------------------------------------- agreement

def test_jaccard_and_pairwise_counts():
    claims = {"a": {1, 2, 3}, "b": {2, 3, 4}}
    assert bench.jaccard(claims["a"], claims["b"]) == 0.5
    row = bench.pairwise_table(claims)[0]
    assert (row["shared"], row["only_a"], row["only_b"]) == (2, 1, 1)


def test_consensus_counts_models_per_claim(tmp_path):
    shared = record()
    only_b = record(chemical_canonical="lead", value_harmonized=0.08, value_numeric=0.08, unit_harmonized="mg/kg")
    files = {"a": write_jsonl(tmp_path / "a.jsonl", [shared]),
             "b": write_jsonl(tmp_path / "b.jsonl", [shared, only_b])}
    rows = bench.consensus_table(bench.claim_sets(files))
    assert sorted(r["n_models"] for r in rows) == [1, 2]
    assert [r["models"] for r in rows if r["n_models"] == 1] == ["b"]


# ---------------------------------------------------------------- reference set

def test_reference_scores():
    scores = bench.reference_scores({1, 2, 3}, {2, 3, 4})
    assert scores["ref_true_positive"] == 2
    assert scores["ref_false_positive"] == 1
    assert scores["ref_false_negative"] == 1
    assert scores["ref_precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert scores["ref_recall"] == pytest.approx(2 / 3, abs=1e-4)


def test_reference_scores_on_empty_sets_are_zero_not_an_error():
    assert bench.reference_scores(set(), set())["ref_f1"] == 0.0


# ---------------------------------------------------------------- cost

def test_usd_is_empty_when_no_price_is_known():
    assert bench.usd(1_000_000, 1_000_000, None) == ""
    assert bench.usd(1_000_000, 1_000_000, (0.15, 0.60)) == 0.75


# ---------------------------------------------------------------- CLI

def test_models_spec_is_validated():
    assert bench.parse_models("openai:gpt-4o-mini,anthropic:claude-sonnet-4-0") == [
        ("openai", "gpt-4o-mini"), ("anthropic", "claude-sonnet-4-0")]
    with pytest.raises(SystemExit):
        bench.parse_models("gpt-4o-mini")
    with pytest.raises(SystemExit):
        bench.parse_models("acme:model-1")


def test_compare_two_record_files_end_to_end(tmp_path, monkeypatch):
    """--records compares files without touching a provider, and writes every output."""
    shared = record()
    a_only = record(chemical_canonical="lead", value_harmonized=0.08, value_numeric=0.08,
                    unit_harmonized="mg/kg", unit_raw="mg/kg", value_raw="0.08")
    b_only = record(variable="MRL", statistic="NR", value_harmonized=10.0, value_numeric=10.0)
    files = {"model-a": write_jsonl(tmp_path / "a.jsonl", [shared, a_only]),
             "model-b": write_jsonl(tmp_path / "b.jsonl", [shared, b_only])}
    reference = write_jsonl(tmp_path / "ref.jsonl", [shared, a_only])
    out = tmp_path / "out"
    monkeypatch.setenv("FCHP_REPORTS", str(tmp_path / "reports"))

    assert bench.main(["--records", ",".join(f"{n}={p}" for n, p in files.items()),
                       "--reference", str(reference), "--out", str(out)]) == 0

    rows = list(csv.DictReader((out / "benchmark_models.csv").open(encoding="utf-8-sig")))
    by_model = {r["model"]: r for r in rows}
    assert by_model["model-a"]["claims_unique"] == "2"
    # model-a found both reference claims; model-b found one of them and one that is not in it.
    assert by_model["model-a"]["ref_recall"] == "1.0"
    assert by_model["model-b"]["ref_precision"] == "0.5"
    pairs = list(csv.DictReader((out / "benchmark_pairwise.csv").open(encoding="utf-8-sig")))
    assert pairs[0]["shared"] == "1" and pairs[0]["jaccard"] == "0.3333"
    claims = list(csv.DictReader((out / "benchmark_claims.csv").open(encoding="utf-8-sig")))
    assert len(claims) == 3
    report = (out / "benchmark_report.md").read_text(encoding="utf-8")
    assert "Agreement between models is not accuracy" in report
    assert "model-a" in report
    assert json.loads((out / "benchmark_runs.json").read_text(encoding="utf-8"))["estimate_only"] is False


def test_cli_requires_models_or_records():
    with pytest.raises(SystemExit):
        bench.main([])


# ---------------------------------------------------------------- integration, no API key

@pytest.fixture(scope="module")
def mock_run_dir(tmp_path_factory):
    """A generated PDF taken through T1 -> T1b -> T3, so that the LLM stage has passages to send."""
    import shutil

    from conftest import CODE, REPO as CONF_REPO, make_synthetic_pdf, run_stage
    root = tmp_path_factory.mktemp("bench_run")
    make_synthetic_pdf(root / "corpus" / "synthetic.pdf")
    (root / "data").mkdir()
    for name in ("substances.csv", "substance_aliases.csv"):
        shutil.copy2(CONF_REPO / "demo" / "dictionary" / name, root / "data" / name)
    for stage, args, cwd in [("t1_preprocess.py", ["--workers", "1"], CODE),
                             ("t1b_caption_tables.py", [], CODE),
                             (str(CONF_REPO / "pipeline_runner" / "shims" / "t3_tag_corpus_no_v1.py"), [], CONF_REPO)]:
        done = run_stage(stage, root, *args, cwd=cwd)
        assert done.returncode == 0, done.stderr[-1500:]
    return root


def test_benchmark_runs_two_mock_models_without_a_key(mock_run_dir, tmp_path, monkeypatch):
    """The whole path: run the extractor per model, read its run log, compare the records."""
    for module in ("paths_v2", "t4_llm_extract"):
        sys.modules.pop(module, None)
    for var, value in (("FCHP_ROOT", mock_run_dir), ("FCHP_CORPUS", mock_run_dir / "corpus"),
                       ("FCHP_DATA", mock_run_dir / "data"), ("FCHP_CACHE", mock_run_dir / "cache"),
                       ("FCHP_REPORTS", mock_run_dir / "reports")):
        monkeypatch.setenv(var, str(value))
    out = tmp_path / "bench_out"

    assert bench.main(["--models", "mock:alpha,mock:beta", "--docs", "1", "--out", str(out)]) == 0

    runs = json.loads((out / "benchmark_runs.json").read_text(encoding="utf-8"))["runs"]
    assert set(runs) == {"mock:alpha", "mock:beta"}
    assert all(r["passages"] > 0 for r in runs.values()), "the synthetic document must yield passages"
    rows = {r["model"]: r for r in csv.DictReader((out / "benchmark_models.csv").open(encoding="utf-8-sig"))}
    assert rows["mock:alpha"]["provider"] == "mock"
    # The mock extractor is deterministic, so its two runs behave identically, down to the guards:
    # on the synthetic document it proposes concentration records with no food, which the
    # `occurrence_without_food` guard drops. That is the rejection accounting the benchmark reports.
    assert rows["mock:alpha"]["dropped_occurrence_without_food"] == rows["mock:beta"]["dropped_occurrence_without_food"]
    assert int(rows["mock:alpha"]["dropped_total"]) > 0
    assert rows["mock:alpha"]["records_kept"] == rows["mock:beta"]["records_kept"]
    assert len(list(csv.DictReader((out / "benchmark_pairwise.csv").open(encoding="utf-8-sig")))) == 1
    assert "synthetic_mock" in (out / "benchmark_report.md").read_text(encoding="utf-8")


def test_estimate_makes_no_api_call(mock_run_dir, tmp_path, monkeypatch):
    for module in ("paths_v2", "t4_llm_extract"):
        sys.modules.pop(module, None)
    for var, value in (("FCHP_ROOT", mock_run_dir), ("FCHP_CORPUS", mock_run_dir / "corpus"),
                       ("FCHP_DATA", mock_run_dir / "data"), ("FCHP_CACHE", mock_run_dir / "cache"),
                       ("FCHP_REPORTS", mock_run_dir / "reports")):
        monkeypatch.setenv(var, str(value))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    out = tmp_path / "estimate_out"

    assert bench.main(["--estimate", "--models", "openai:gpt-4o-mini", "--docs", "1", "--out", str(out)]) == 0

    row = list(csv.DictReader((out / "benchmark_estimate.csv").open(encoding="utf-8-sig")))[0]
    assert row["model"] == "openai:gpt-4o-mini" and float(row["estimated_usd"]) >= 0
    assert not (out / "benchmark_models.csv").exists()
