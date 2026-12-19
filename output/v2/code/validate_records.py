"""T2 — Validate evidence records against the schema and the T1 corpus.

A record is `valid` only if it has no error. Warnings do not block.

Usage:
  python validate_records.py records.jsonl [--out DIR]
  (also accepts .csv and .parquet)

Outputs:
  <stem>_validated.parquet / .csv   records + validation_status, errors, warnings
  <stem>_validation_report.json     counts per code
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from jsonschema import Draft202012Validator

from paths_v2 import DATA
from schema_def import (
    FIELD_NAMES, FIELDS, NR, NUMERIC_VARIABLES, QUALITATIVE_VARIABLES, TRV_VARIABLES,
    LIMIT_VARIABLES, json_schema,
)
from units import close, harmonize, norm_text, parse_value, squash, value_in_passage

MIN_PASSAGE = 15
CONTEXT_SEP = " ¦ "
CAS_RE = re.compile(r"^(\d{2,7})-(\d{2})-(\d)$")

ERROR_CODES = {
    "E_SCHEMA": "Field type, vocabulary or required field violates the JSON Schema",
    "E_EMPTY_FIELD": "Empty string or null instead of NR",
    "E_RECORD_ID_DUPLICATE": "record_id used twice",
    "E_DOC_UNKNOWN": "doc_id not in T1 documents.csv",
    "E_DOC_NOT_CANONICAL": "doc_id is a duplicate; cite canonical_doc_id",
    "E_PAGE_OUT_OF_RANGE": "page beyond the document's page count",
    "E_PASSAGE_TOO_SHORT": f"source_passage shorter than {MIN_PASSAGE} characters",
    "E_PASSAGE_NOT_ON_PAGE": "source_passage not found verbatim on the cited page",
    "E_CONTEXT_NOT_ON_PAGE": "context_passage not found on the cited page (or the caption page)",
    "E_TABLE_ID_MISSING": "table source without table_id",
    "E_TABLE_OTHER_DOC": "table_id belongs to another document",
    "E_TABLE_UNKNOWN": "table_id not in T1 tables or T1b regions",
    "E_TABLE_PAGE_MISMATCH": "table_id is on another page",
    "E_CHEMICAL_NOT_IN_SOURCE": "chemical_raw absent from passage, context and section",
    "E_VALUE_MISSING": "numeric variable without value_raw",
    "E_VALUE_NOT_IN_PASSAGE": "value_raw not written in source_passage",
    "E_VALUE_UNPARSABLE": "value_raw is not a number, a non-detect, or a qualified number",
    "E_VALUE_RANGE_NOT_SPLIT": "range must be split into min and max records",
    "E_VALUE_NUMERIC_MISMATCH": "value_numeric differs from the parsed value_raw",
    "E_QUALIFIER_MISMATCH": "value_qualifier differs from the qualifier written in value_raw",
    "E_ND_WITH_NUMBER": "non-detect carries a numeric or harmonized value",
    "E_EFFECT_MISSING": "qualitative variable without effect_raw",
    "E_EFFECT_NOT_IN_SOURCE": "effect_raw not found in passage or context",
    "E_UNIT_MISSING": "numeric variable needs unit_raw",
    "E_UNIT_UNKNOWN": "unit_raw cannot be parsed",
    "E_UNIT_VARIABLE_MISMATCH": "unit dimension incompatible with the variable",
    "E_UNIT_NOT_IN_SOURCE": "unit_raw not written in passage or context",
    "E_HARMONIZED_MISMATCH": "value_harmonized differs from the recomputed conversion",
    "E_HARMONIZED_UNIT_WRONG": "unit_harmonized differs from the canonical unit",
    "E_HARMONIZED_WITHOUT_SOURCE": "harmonized value given while value_raw/unit_raw is NR",
    "E_CAS_FORMAT": "CAS not in NNNNNNN-NN-N form",
    "E_CAS_CHECKSUM": "CAS check digit is wrong",
    "E_N_POSITIVE_GT_N": "n_positive greater than n_samples",
    "E_AMBIGUITY_NOTE_MISSING": "ambiguity_flag true without ambiguity_note",
    "E_VERIFIER_MISSING": "verified/corrected status without verified_by and verified_at",
}
WARNING_CODES = {
    "W_FOOD_NOT_IN_SOURCE": "food_raw absent from passage, context and section",
    "W_POPULATION_NOT_IN_SOURCE": "population_raw absent from passage, context and section",
    "W_DATA_TYPE_UNUSUAL": "data_type unusual for the variable",
    "W_EDI_MODEL_NR": "EDI without deterministic/probabilistic model",
    "W_YEAR_MISMATCH": "year differs from T1",
    "W_DUPLICATE_CONTENT": "same doc/page/chemical/food/population/variable/statistic/value as another record",
    "W_VALUE_NOTE": "value parsing note (± ignored, thousands separator, …)",
    "W_STATUS_NOT_VERIFIED": "record not yet verified by a human (§16)",
    "W_UNIT_GLYPH_FIX": "unit_raw 'lg' read as 'µg' (font encoding); check the PDF",
}


def cas_checksum_ok(cas: str) -> bool:
    m = CAS_RE.match(cas)
    if not m:
        return False
    digits = (m.group(1) + m.group(2))[::-1]
    return sum((i + 1) * int(d) for i, d in enumerate(digits)) % 10 == int(m.group(3))


class CorpusIndex:
    """Loads T1/T1b texts only for the documents cited by the records."""

    def __init__(self, doc_ids: set[str]):
        self.docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig").set_index("doc_id")
        ids = sorted(d for d in doc_ids if d in self.docs.index)
        flt = [("doc_id", "in", ids)] if ids else [("doc_id", "in", ["__none__"])]
        pages = pq.read_table(DATA / "pages.parquet", columns=["doc_id", "page", "clean_text"], filters=flt).to_pandas()
        blocks = pq.read_table(DATA / "blocks.parquet", columns=["doc_id", "page", "text_raw"], filters=flt).to_pandas()
        self.texts: dict[tuple[str, int], list[str]] = defaultdict(list)
        for r in pages.itertuples(index=False):
            self.texts[(r.doc_id, int(r.page))].append(squash(r.clean_text))
        for (d, p), g in blocks.groupby(["doc_id", "page"]):
            self.texts[(d, int(p))].append(squash(" ".join(g["text_raw"])))
        self.table_pages: dict[str, tuple[int, int]] = {}
        for name, idcol in (("tables.parquet", "table_id"), ("tables_caption_anchored.parquet", "table_id")):
            path = DATA / name
            if not path.exists():
                continue
            t = pq.read_table(path, columns=["table_id", "doc_id", "page", "row", "col", "text_raw"], filters=flt).to_pandas()
            for tid, g in t.groupby(idcol):
                pg = int(g["page"].iloc[0])
                self.table_pages.setdefault(tid, (pg, pg))
                rows = g.sort_values(["row", "col"]).groupby("row")["text_raw"].apply(lambda s: " ".join(x or "" for x in s))
                self.texts[(g["doc_id"].iloc[0], pg)].append(squash(" ".join(rows)))
        rp = DATA / "table_regions.parquet"
        if rp.exists():
            r = pq.read_table(rp, columns=["region_id", "doc_id", "page", "caption_page", "caption", "region_text_raw"], filters=flt).to_pandas()
            for x in r.itertuples(index=False):
                cap_page = int(x.caption_page) if pd.notna(x.caption_page) else int(x.page)
                self.table_pages[x.region_id] = (int(x.page), cap_page)
                self.texts[(x.doc_id, int(x.page))].append(squash(x.region_text_raw))
                self.texts[(x.doc_id, cap_page)].append(squash(x.caption or ""))

    def on_page(self, doc_id: str, page: int, passage: str) -> bool:
        s = squash(passage)
        return bool(s) and any(s in t for t in self.texts.get((doc_id, int(page)), []))


def context_segments(context: str) -> list[str]:
    """context_passage may join several verbatim excerpts (caption, column header…) with ' ¦ '."""
    return [s for s in (x.strip() for x in context.split(CONTEXT_SEP.strip())) if s]


def _is_nr(v) -> bool:
    return v == NR


def _field_present(rec: dict, key: str) -> bool:
    return key in rec and rec[key] not in (None, "") and not (isinstance(rec[key], float) and pd.isna(rec[key]))


def validate_record(rec: dict, idx: CorpusIndex, schema_validator: Draft202012Validator) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    for name in FIELD_NAMES:
        if not _field_present(rec, name):
            errors.append(f"E_EMPTY_FIELD:{name}")
    for e in schema_validator.iter_errors({k: rec.get(k) for k in rec}):
        loc = ".".join(str(p) for p in e.path) or "record"
        errors.append(f"E_SCHEMA:{loc}")
    if errors:
        return sorted(set(errors)), warnings

    doc_id = rec["doc_id"]
    if doc_id not in idx.docs.index:
        errors.append("E_DOC_UNKNOWN")
        return errors, warnings
    drow = idx.docs.loc[doc_id]
    if bool(drow.get("is_duplicate", False)):
        errors.append("E_DOC_NOT_CANONICAL")
    page = int(rec["page"])
    if page > int(drow.get("n_pages", 0) or 0):
        errors.append("E_PAGE_OUT_OF_RANGE")
    if not _is_nr(rec["year"]) and str(drow.get("year", "")) not in ("", "nan", "<NA>") and str(rec["year"]) != str(drow.get("year")):
        warnings.append("W_YEAR_MISMATCH")

    passage, context, section = rec["source_passage"], rec["context_passage"], rec["section"]
    if len(norm_text(passage)) < MIN_PASSAGE:
        errors.append("E_PASSAGE_TOO_SHORT")
    elif not idx.on_page(doc_id, page, passage):
        errors.append("E_PASSAGE_NOT_ON_PAGE")
    if not _is_nr(context) and not all(idx.on_page(doc_id, page, seg) or idx.on_page(doc_id, page - 1, seg)
                                       for seg in context_segments(context)):
        errors.append("E_CONTEXT_NOT_ON_PAGE")

    if rec["source_type"] in ("table_ruled", "table_region"):
        if _is_nr(rec["table_id"]):
            errors.append("E_TABLE_ID_MISSING")
        elif not rec["table_id"].startswith(doc_id + "_"):
            errors.append("E_TABLE_OTHER_DOC")
        elif rec["table_id"] not in idx.table_pages:
            errors.append("E_TABLE_UNKNOWN")
        elif page not in idx.table_pages[rec["table_id"]]:
            errors.append("E_TABLE_PAGE_MISMATCH")

    source_blob = " ".join(x for x in (passage, context, section) if not _is_nr(x))
    src_sq = squash(source_blob)
    if squash(rec["chemical_raw"]) not in src_sq:
        errors.append("E_CHEMICAL_NOT_IN_SOURCE")
    if not _is_nr(rec["food_raw"]) and squash(rec["food_raw"]) not in src_sq:
        warnings.append("W_FOOD_NOT_IN_SOURCE")
    if not _is_nr(rec["population_raw"]) and squash(rec["population_raw"]) not in src_sq:
        warnings.append("W_POPULATION_NOT_IN_SOURCE")

    var = rec["variable"]
    if var in NUMERIC_VARIABLES:
        _check_numeric(rec, var, passage, src_sq, errors, warnings)
    elif var in QUALITATIVE_VARIABLES:
        if _is_nr(rec["effect_raw"]):
            errors.append("E_EFFECT_MISSING")
        elif squash(rec["effect_raw"]) not in src_sq:
            errors.append("E_EFFECT_NOT_IN_SOURCE")

    if not _is_nr(rec["cas"]):
        if not CAS_RE.match(rec["cas"]):
            errors.append("E_CAS_FORMAT")
        elif not cas_checksum_ok(rec["cas"]):
            errors.append("E_CAS_CHECKSUM")

    if isinstance(rec["n_samples"], int) and isinstance(rec["n_positive"], int) and rec["n_positive"] > rec["n_samples"]:
        errors.append("E_N_POSITIVE_GT_N")

    dt = rec["data_type"]
    if (var in TRV_VARIABLES | LIMIT_VARIABLES and dt != "regulatory") or (var == "concentration" and dt == "regulatory"):
        warnings.append("W_DATA_TYPE_UNUSUAL")
    if var == "EDI" and _is_nr(rec["model"]):
        warnings.append("W_EDI_MODEL_NR")

    if rec["ambiguity_flag"] is True and _is_nr(rec["ambiguity_note"]):
        errors.append("E_AMBIGUITY_NOTE_MISSING")
    if rec["status"] in ("verified", "corrected") and (_is_nr(rec["verified_by"]) or _is_nr(rec["verified_at"])):
        errors.append("E_VERIFIER_MISSING")
    if rec["status"] == "extracted":
        warnings.append("W_STATUS_NOT_VERIFIED")
    return errors, warnings


def _check_numeric(rec, var, passage, src_sq, errors, warnings) -> None:
    vraw, uraw = rec["value_raw"], rec["unit_raw"]
    if _is_nr(vraw):
        errors.append("E_VALUE_MISSING")
        if not _is_nr(rec["value_harmonized"]) or not _is_nr(rec["value_numeric"]):
            errors.append("E_HARMONIZED_WITHOUT_SOURCE")
        return
    if not value_in_passage(vraw, passage):
        errors.append("E_VALUE_NOT_IN_PASSAGE")
    pv = parse_value(vraw)
    if pv.note and pv.kind == "numeric":
        warnings.append("W_VALUE_NOTE")
    if pv.kind == "range":
        errors.append("E_VALUE_RANGE_NOT_SPLIT")
        return
    if pv.kind == "text":
        errors.append("E_VALUE_UNPARSABLE")
        return
    if pv.kind == "nd":
        if not _is_nr(rec["value_numeric"]) or not _is_nr(rec["value_harmonized"]):
            errors.append("E_ND_WITH_NUMBER")
        return
    if pv.qualifier != rec["value_qualifier"] and not (pv.qualifier == "=" and _is_nr(rec["value_qualifier"])):
        errors.append("E_QUALIFIER_MISMATCH")
    vn = rec["value_numeric"]
    if _is_nr(vn) or not close(float(vn), pv.number):
        errors.append("E_VALUE_NUMERIC_MISMATCH")

    if not _is_nr(uraw) and squash(uraw) not in src_sq:
        errors.append("E_UNIT_NOT_IN_SOURCE")
    h = harmonize(var, pv.number, uraw)
    if h.error:
        errors.append(h.error)
        if not _is_nr(rec["value_harmonized"]):
            errors.append("E_HARMONIZED_WITHOUT_SOURCE" if h.error == "E_UNIT_MISSING" else "E_HARMONIZED_MISMATCH")
        return
    if "PDF font maps" in h.note:
        warnings.append("W_UNIT_GLYPH_FIX")
    vh, uh = rec["value_harmonized"], rec["unit_harmonized"]
    if _is_nr(vh) or h.value is None or not close(float(vh), h.value):
        errors.append("E_HARMONIZED_MISMATCH")
    if uh != h.unit:
        errors.append("E_HARMONIZED_UNIT_WRONG")


def fill_derived(rec: dict) -> dict:
    """Compute value_numeric, qualifier and harmonized fields from the raw fields.

    Used by extractors (T4) so that harmonized values are never typed by hand."""
    out = dict(rec)
    if out.get("variable") not in NUMERIC_VARIABLES or out.get("value_raw") in (None, NR):
        return out
    pv = parse_value(out["value_raw"])
    if pv.kind != "numeric":
        out["value_numeric"] = NR
        out["value_harmonized"] = NR
        out["unit_harmonized"] = NR
        out["harmonization_note"] = pv.note or NR
        if pv.kind == "nd":
            out["value_qualifier"] = pv.qualifier
        return out
    out["value_numeric"] = pv.number
    out["value_qualifier"] = pv.qualifier
    h = harmonize(out["variable"], pv.number, out.get("unit_raw", NR))
    out["value_harmonized"] = h.value if h.value is not None and not h.error else NR
    out["unit_harmonized"] = h.unit if not h.error else NR
    note = "; ".join(x for x in (pv.note, h.note) if x)
    out["harmonization_note"] = note or (h.error or NR)
    return out


def _coerce(rec: dict) -> dict:
    out = {}
    types = {f[0]: f[1] for f in FIELDS}
    for k, v in rec.items():
        if isinstance(v, float) and pd.isna(v):
            v = None
        t = types.get(k)
        if v is not None and v != NR:
            try:
                if t == "integer" or t == "integer_or_NR":
                    if isinstance(v, str) and re.fullmatch(r"\d+", v):
                        v = int(v)
                    elif isinstance(v, float) and v.is_integer():
                        v = int(v)
                elif t == "number_or_NR" and isinstance(v, str):
                    v = float(v)
                elif t == "boolean" and isinstance(v, str):
                    v = {"true": True, "false": False}.get(v.lower(), v)
                elif t == "string" and not isinstance(v, str):
                    v = str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
            except ValueError:
                pass
        out[k] = v
    return out


def load_records(path: Path) -> list[dict]:
    if path.suffix == ".jsonl":
        return [json.loads(ln) for ln in path.read_text(encoding="utf-8").split("\n") if ln.strip()]
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else [data]
    if path.suffix == ".csv":
        return [_coerce(r) for r in pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False).to_dict("records")]
    if path.suffix == ".parquet":
        return [_coerce(r) for r in pd.read_parquet(path).to_dict("records")]
    raise ValueError(f"unsupported format: {path.suffix}")


def validate(records: list[dict]) -> pd.DataFrame:
    sv = Draft202012Validator(json_schema())
    idx = CorpusIndex({r.get("doc_id") for r in records if isinstance(r.get("doc_id"), str)})
    ids = Counter(r.get("record_id") for r in records)
    content_keys = Counter(
        tuple(str(r.get(k)) for k in ("doc_id", "page", "chemical_raw", "food_raw", "population_raw", "variable", "statistic", "value_raw"))
        for r in records
    )
    rows = []
    for r in records:
        errs, warns = validate_record(r, idx, sv)
        if ids[r.get("record_id")] > 1:
            errs.append("E_RECORD_ID_DUPLICATE")
        key = tuple(str(r.get(k)) for k in ("doc_id", "page", "chemical_raw", "food_raw", "population_raw", "variable", "statistic", "value_raw"))
        if content_keys[key] > 1:
            warns.append("W_DUPLICATE_CONTENT")
        rows.append({
            **{k: r.get(k) for k in FIELD_NAMES},
            "validation_status": "invalid" if errs else "valid",
            "errors": "|".join(sorted(set(errs))),
            "warnings": "|".join(sorted(set(warns))),
        })
    return pd.DataFrame(rows)


def report(df: pd.DataFrame) -> dict:
    def counts(col: str) -> dict:
        c = Counter()
        for s in df[col]:
            for code in filter(None, s.split("|")):
                c[code.split(":")[0]] += 1
        return dict(c.most_common())
    return {
        "n_records": int(len(df)),
        "n_valid": int((df["validation_status"] == "valid").sum()),
        "n_invalid": int((df["validation_status"] == "invalid").sum()),
        "errors": counts("errors"),
        "warnings": counts("warnings"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    path = Path(args.records)
    out = Path(args.out) if args.out else path.parent
    out.mkdir(parents=True, exist_ok=True)
    df = validate(load_records(path))
    df.astype({c: str for c in ("value_numeric", "value_harmonized", "n_samples", "n_positive")}).to_parquet(out / f"{path.stem}_validated.parquet", index=False)
    df.to_csv(out / f"{path.stem}_validated.csv", index=False, encoding="utf-8-sig")
    rep = report(df)
    (out / f"{path.stem}_validation_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
