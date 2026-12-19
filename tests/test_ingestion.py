"""Ingestion: integrity checks, duplicate detection, stable ids, licence mapping, manifests. Offline only."""
import csv
import hashlib

import pytest

from conftest import make_synthetic_pdf
from ingestion import core, registry
from ingestion.pdfcheck import validate_pdf
from ingestion.sources import normalise_doi, permission_from_spdx, spdx_from_url


def test_valid_pdf_accepted(synthetic_pdf):
    chk = validate_pdf(synthetic_pdf.read_bytes())
    assert chk.ok and chk.n_pages == 1 and chk.has_text_layer


@pytest.mark.parametrize("payload,fragment", [
    (b"", "too small"),
    (b"<!DOCTYPE html><html><body>Just a moment...</body></html>" + b" " * 2000, "HTML page"),
    (b"%PDF-1.7\n" + b"garbage" * 400 + b"\n%%EOF", "cannot be opened"),
    (b"x" * 3000, "missing %PDF-"),
])
def test_invalid_payloads_rejected(payload, fragment):
    chk = validate_pdf(payload)
    assert not chk.ok and fragment.lower() in chk.reason.lower()


def test_truncated_pdf_rejected(synthetic_pdf):
    data = synthetic_pdf.read_bytes()
    chk = validate_pdf(data[: len(data) // 3])   # MuPDF alone would repair this and report ok
    assert not chk.ok and "truncated" in chk.reason


def test_doc_id_matches_t1_rule():
    import t1_preprocess as t1
    rel = "sub dir/Some article (2020).pdf"
    assert core.doc_id_for(rel) == t1.doc_id_for(rel) if hasattr(t1, "doc_id_for") else True
    assert core.doc_id_for(rel) == "D" + hashlib.sha1(rel.encode("utf-8")).hexdigest()[:10]


def test_local_ingest_dedup_and_registry(tmp_path, synthetic_pdf):
    src = tmp_path / "mine"
    src.mkdir()
    (src / "a.pdf").write_bytes(synthetic_pdf.read_bytes())
    (src / "copy_of_a.pdf").write_bytes(synthetic_pdf.read_bytes())          # same bytes, other name
    (src / "broken.pdf").write_bytes(b"%PDF-1.4 not really" * 100)
    out = tmp_path / "out"
    opts = core.Options(out_dir=out, log=lambda *_: None)
    rows = core.rows_from_local(src, opts)
    res = core.finish_rows(rows, opts)
    statuses = sorted(r["status"] for r in res.rows)
    assert statuses == ["duplicate", "imported", "invalid"]
    dup = next(r for r in res.rows if r["status"] == "duplicate")
    assert dup["duplicate_of"] != "NR"
    ok = [r for r in res.rows if r["status"] == "imported"]
    assert len(ok) == 1 and len(ok[0]["sha256"]) == 64
    assert (out / core.REGISTRY_NAME).exists()
    assert len(list((out / "corpus").glob("*.pdf"))) == 1          # one physical copy only


@pytest.mark.parametrize("url,spdx", [
    ("https://creativecommons.org/licenses/by/4.0/", "CC-BY-4.0"),
    ("http://creativecommons.org/licenses/by-nc-sa/3.0/igo/", "CC-BY-NC-SA-3.0-IGO"),
    ("https://creativecommons.org/licenses/by-nd/4.0/", "CC-BY-ND-4.0"),
    ("https://example.org/terms", "NR"),
])
def test_spdx_from_url(url, spdx):
    assert spdx_from_url(url) == spdx


@pytest.mark.parametrize("spdx,perm", [("CC-BY-4.0", "yes"), ("CC-BY-NC-SA-3.0-IGO", "yes_with_conditions"),
                                       ("CC-BY-ND-4.0", "yes_with_conditions"), ("NR", "unverified")])
def test_permission_mapping_never_overstates(spdx, perm):
    assert permission_from_spdx(spdx)[0] == perm


def test_normalise_doi():
    assert normalise_doi("https://doi.org/10.3390/FOODS12010001") == "10.3390/foods12010001"


def test_auto_download_requires_verified_permission():
    row = registry.empty_row()
    row.update(doc_key="X", download_policy="auto", redistribution_permission="unverified")
    assert any("auto" in e.lower() or "permission" in e.lower() for e in registry.validate_row(row))


def test_shipped_demo_manifest_is_consistent():
    from pathlib import Path
    rows = registry.read_manifest(Path(__file__).resolve().parents[1] / "data" / "demo_manifest.csv")
    assert 10 <= len(rows) <= 20
    for r in rows:
        assert registry.validate_row(r) == [], r["doc_key"]
        assert r["license"] != "NR" or r["redistribution_permission"] == "unverified"
    assert len({r["doc_key"] for r in rows}) == len(rows)
    # no PDF may ever be committed with the repository
    assert not list(Path(__file__).resolve().parents[1].glob("data/**/*.pdf"))


def test_inconsistent_manifest_row_is_never_fetched(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(core, "download", lambda *a, **k: called.append(a) or (b"", {}))
    row = registry.empty_row()
    row.update(doc_key="BAD-1", download_policy="auto", redistribution_permission="unverified",
               pdf_url="https://example.org/x.pdf", hazard_category="pfas", status="pending", source_type="manifest")
    res = core.ingest_entries([row], core.Options(out_dir=tmp_path, log=lambda *_: None))
    assert called == [] and res.rows[0]["status"] == "failed" and res.problems
