"""T10 — Time (§15) and human oversight (§16).

  python t10_supervision.py                                    timing log + verification workbook
  python t10_supervision.py --gold <T9 gold returned.xlsx> --verif <verification returned.xlsx>   time reduction

1. data/timing_log.csv, one row per document of data/validation_sample.csv:
     t1_preprocess_s  T1 text and table extraction (documents.csv, measured during T1)
     t4_tables_s      table extractor, timed here document by document (same code, nothing written)
     t4_llm_s         LLM extractor, from reports/timing_llm_t9.csv (API calls only; cache hits are not a cost)
2. verification_queue.xlsx
     File_verification     every record of the evidence dataset, one per line, status prefilled from the human
                           reviews already returned (validé / rejeté), otherwise "à vérifier"
     T10_chronometre       the 10 documents of the timing set: start, end and minutes of the verification
     T10_enregistrements   the AI records of those documents, to verify against the PDF (validé / rejeté / corrigé)
3. With the returned files: T_manual (T9 gold, minutes per document) against T_AI-assisted = AI extraction +
   human verification (T10 set, minutes per document); time reduction = (T_manual − T_AI-assisted) / T_manual × 100.
   The two sets are different documents drawn from the same strata, so minutes per page are reported as well.
Output of 3: reports/t10_time_report.json
"""
from __future__ import annotations

import argparse
import json
import time

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from build_validation_workbook import add_sheet
from paths_v2 import DATA, REPORTS, V2

STATUS = ["validé", "rejeté", "corrigé", "à vérifier"]
REC_COLS = ["record_id", "doc_id", "page", "source_type", "chemical_raw", "chemical_canonical", "food_raw", "food_category",
            "population_raw", "variable", "statistic", "value_raw", "unit_raw", "value_harmonized", "unit_harmonized",
            "source_passage", "extractor", "validation_status"]
TRUE, FALSE = {"vrai", "true", "1", "oui", "correct"}, {"faux", "false", "0", "non", "wrong"}


def time_tables(doc_ids: set[str]) -> dict[str, float]:
    import t4_tables
    jobs = [j for j in t4_tables.load_inputs() if j[0] in doc_ids]
    t4_tables._init()
    out = {}
    for j in jobs:
        t0 = time.perf_counter()
        t4_tables.extract_doc(j)
        out[j[0]] = round(time.perf_counter() - t0, 3)
    return out


def timing_log(sample: pd.DataFrame) -> pd.DataFrame:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig").set_index("doc_id")
    tab = time_tables(set(sample["doc_id"]))
    t = sample[["set", "doc_id", "n_pages", "n_tables"]].copy()
    t["t1_preprocess_s"] = t["doc_id"].map(docs["seconds_extract"])
    t["t4_tables_s"] = t["doc_id"].map(tab).fillna(0.0)
    f = REPORTS / "timing_llm_t9.csv"
    if f.exists():
        llm = pd.read_csv(f, encoding="utf-8-sig").set_index("doc_id")
        t["t4_llm_s"] = t["doc_id"].map(llm["seconds"]).fillna(0.0)
        t["t4_llm_api_calls"] = t["doc_id"].map(llm["api_calls"]).fillna(0).astype(int)
        t["t4_llm_status"] = "measured"
    else:
        t["t4_llm_s"], t["t4_llm_api_calls"], t["t4_llm_status"] = pd.NA, pd.NA, "not run yet (t4_llm_extract.py --tag t9)"
    t["t_ai_total_s"] = t[["t1_preprocess_s", "t4_tables_s", "t4_llm_s"]].sum(axis=1, min_count=3)
    t.to_csv(DATA / "timing_log.csv", index=False, encoding="utf-8-sig")
    return t


def prior_status() -> dict[str, tuple[str, str]]:
    st = {}
    for name in ("human_checks_Extraction_tableaux_T4.csv", "human_checks_Extraction_texte_LLM_T4.csv",
                 "human_checks_T4_tables_v11_A.csv", "human_checks_T4_tables_v11_B.csv"):
        f = REPORTS / name
        if not f.exists():
            continue
        h = pd.read_csv(f, encoding="utf-8-sig", keep_default_na=False, dtype=str)
        for r in h.itertuples():
            v = str(r.human_check).strip().lower()
            if v in TRUE | FALSE:
                st[r.record_id] = ("validé" if v in TRUE else "rejeté", f"{r.validated_by} {r.validated_at}".strip())
    return st


def ai_records(doc_ids: set[str]) -> tuple[pd.DataFrame, list[str]]:
    parts, missing = [], []
    for name in ("t4_table_records_validated.parquet", "t4_llm_records_t9_validated.parquet"):
        f = DATA / name
        if f.exists():
            x = pd.read_parquet(f)
            parts.append(x[x["doc_id"].isin(doc_ids) & (x["validation_status"] == "valid")])
        else:
            missing.append(name)
    return pd.concat(parts, ignore_index=True)[REC_COLS], missing


def queue(sample: pd.DataFrame) -> dict:
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    st = prior_status()
    q = ev[REC_COLS].copy()
    q["status"] = q["record_id"].map(lambda r: st.get(r, ("à vérifier", ""))[0])
    q["verifier"] = q["record_id"].map(lambda r: st.get(r, ("", ""))[1])
    timing = sample[sample["set"] == "T10_timing"]
    recs, missing = ai_records(set(timing["doc_id"]))
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig").set_index("doc_id")
    chrono = timing[["doc_id", "pdf_name", "n_pages", "n_tables", "family_group", "doc_type_group"]].copy()
    chrono["pdf_path"] = chrono["doc_id"].map(docs["rel_path"])
    chrono["n_ai_records"] = chrono["doc_id"].map(recs["doc_id"].value_counts()).fillna(0).astype(int)

    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for text, bold in [
        ("File de vérification humaine (§16) et chronométrage de la vérification (§15)", True),
        ("", False),
        ("File_verification : tous les enregistrements du jeu de preuves, un par ligne. Le statut est pré-rempli quand une", False),
        ("relecture humaine l’a déjà jugé (validé / rejeté) ; sinon « à vérifier ». Seuls les enregistrements validés ou", False),
        ("corrigés entrent dans le jeu final validé. Un enregistrement sans page ni passage est exclu par le code.", False),
        ("", False),
        ("T10 : mesurer le temps de vérification des sorties IA sur 10 documents jamais vus (pas ceux du jeu T9) :", True),
        ("1. Dans T10_chronometre, noter l’heure de début, ouvrir le PDF.", False),
        ("2. Dans T10_enregistrements, juger chaque enregistrement de ce document : validé, rejeté ou corrigé", False),
        ("   (corrigé : écrire la bonne valeur dans commentaire). Ajouter en commentaire les valeurs manquantes repérées.", False),
        ("3. Noter l’heure de fin et le temps total en minutes (T_verification_min), y compris si le document n’a aucun enregistrement.", False),
        ("Le temps manuel de référence vient de l’annotation T9 (T_manual_min) ; la réduction de temps est calculée par t10_supervision.py.", False),
    ]:
        ws.append([text])
        ws.cell(ws.max_row, 1).font = Font(bold=bold)
    ws.column_dimensions["A"].width = 140
    big = {"source_passage": 60, "food_raw": 25}
    add_sheet(wb, "File_verification", q, {"status": STATUS, "verifier": None, "verified_at": None, "comment": None}, big)
    add_sheet(wb, "T10_chronometre", chrono, {"verifier": None, "started_at": None, "finished_at": None,
                                              "T_verification_min": None, "comment": None}, {"pdf_name": 45, "pdf_path": 50})
    add_sheet(wb, "T10_enregistrements", recs, {"status": STATUS[:3], "verifier": None, "verified_at": None, "comment": None}, big)
    wb.save(V2 / "verification_queue.xlsx")
    return {"queue_records": len(q), "queue_status": q["status"].value_counts().to_dict(),
            "timing_documents": len(chrono), "timing_ai_records": len(recs), "ai_sources_missing": missing}


def time_report(gold_path, verif_path, log: pd.DataFrame) -> dict:
    g = pd.read_excel(gold_path, sheet_name="Documents", dtype=str, keep_default_na=False)
    v = pd.read_excel(verif_path, sheet_name="T10_chronometre", dtype=str, keep_default_na=False)
    g["min"] = pd.to_numeric(g["T_manual_min"].str.replace(",", "."), errors="coerce")
    v["min"] = pd.to_numeric(v["T_verification_min"].str.replace(",", "."), errors="coerce")
    g, v = g.dropna(subset=["min"]), v.dropna(subset=["min"])
    pages = log.set_index("doc_id")["n_pages"]
    ai_min = log.set_index("doc_id")["t_ai_total_s"] / 60
    v["ai_min"] = v["doc_id"].map(ai_min)
    v["assisted"] = v["min"] + v["ai_min"]
    t_man, t_ass = g["min"].mean(), v["assisted"].mean()
    pm = (g["min"] / g["doc_id"].map(pages)).mean()
    pa = (v["assisted"] / v["doc_id"].map(pages)).mean()
    rd = lambda x: None if pd.isna(x) else round(float(x), 2)
    return {"n_manual_documents": len(g), "n_verified_documents": len(v),
            "T_manual_min_per_document": rd(t_man), "T_ai_extraction_min_per_document": rd(v["ai_min"].mean()),
            "T_human_verification_min_per_document": rd(v["min"].mean()), "T_ai_assisted_min_per_document": rd(t_ass),
            "time_reduction_percent_per_document": rd((t_man - t_ass) / t_man * 100) if t_man else None,
            "T_manual_min_per_page": rd(pm), "T_ai_assisted_min_per_page": rd(pa),
            "time_reduction_percent_per_page": rd((pm - pa) / pm * 100) if pm else None,
            "note": "different documents from the same strata (verification must not follow a manual reading)"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold")
    ap.add_argument("--verif")
    args = ap.parse_args()
    sample = pd.read_csv(DATA / "validation_sample.csv", encoding="utf-8-sig")
    log = timing_log(sample)
    rep = {"timing_log": {"documents": len(log), "t1_preprocess_s_median": float(log["t1_preprocess_s"].median()),
                          "t4_tables_s_median": float(log["t4_tables_s"].median()),
                          "t4_llm": log["t4_llm_status"].iloc[0]}}
    rep["verification_queue"] = queue(sample)
    if args.gold and args.verif:
        rep["time"] = time_report(args.gold, args.verif, log)
    (REPORTS / "t10_time_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
