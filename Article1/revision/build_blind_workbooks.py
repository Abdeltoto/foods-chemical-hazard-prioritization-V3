"""Blinded validation workbooks for the revision of Foods-4763513 (round 1).

  1. Validation_aveugle_LLM_evaluateur{1,2}.xlsx  50 valid LLM records never judged before, identical for both
     reviewers, no AI judgment shown (R1-C2/C3, R2-1, R3-1). Inter-rater kappa is computed from the two files.
  2. Validation_aveugle_tableaux_v1.1_complement_regions.xlsx  16 caption-anchored table records, so that
     precision can be reported per extraction mode with >= 30 records each (R1-C11).
  3. Validation_rappel_recall.xlsx  30 tables (ruled + caption-anchored) and 30 LLM-eligible text passages drawn
     at random from the units the pipeline scanned; the reviewer lists every eligible evidence item without seeing
     the pipeline output (R3-2). Recall is scored afterwards against all extracted records, valid or rejected.
  4. Verification_portes_LLM.xlsx  not blinded, not part of any estimate: the LLM records that alone open a gate
     for a retained substance (R1-C2).

Outputs: Article1/revision/validation/. Manifests with the sampled ids: Article1/revision/validation/manifests/.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "output" / "v2" / "code"))
from build_validation_workbook import add_sheet  # noqa: E402
from paths_v2 import DATA, REPORTS  # noqa: E402
from schema_def import VOCAB  # noqa: E402
from t4_llm_extract import NUM_UNIT_RE, first_docs, select_passages  # noqa: E402

SEED = 20261211
OUT = Path(__file__).resolve().parent / "validation"
MAN = OUT / "manifests"
JUDGED_FILES = ["t4_llm_review_sample_round1.csv", "t4_llm_review_sample_round2.csv", "t4_table_review_sample.csv",
                "t4_table_acceptance_sample.csv", "t4_table_acceptance_final.csv", "t4_table_acceptance_v11.csv"]
RECORD_COLS = ["record_id", "pdf_name", "page", "chemical_raw", "food_raw", "population_raw", "variable", "statistic",
               "value_raw", "unit_raw", "effect_raw", "source_passage", "context_passage"]
TABLE_COLS = ["record_id", "pdf_name", "page", "source_type", "chemical_raw", "food_raw", "population_raw", "variable",
              "statistic", "value_raw", "unit_raw", "source_passage", "context_passage"]
VERDICT = {"human_check": ["VRAI", "FAUX"], "champ_errone": ["substance", "aliment", "population", "variable",
                                                             "statistique", "valeur", "unité", "effet", "plusieurs"],
           "validated_by": None, "validated_at": None, "commentaire": None}
WIDE = {"source_passage": 60, "context_passage": 40, "pdf_name": 35, "effect_raw": 30, "texte": 90}


def readme(wb: Workbook, lines: list[str]) -> None:
    ws = wb.active
    ws.title = "Lisez-moi"
    for i, line in enumerate(lines):
        ws.append([line])
        if i == 0:
            ws.cell(1, 1).font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 150


def judged_ids() -> set[str]:
    ids: set[str] = set()
    for f in JUDGED_FILES:
        ids |= set(pd.read_csv(REPORTS / f, encoding="utf-8-sig")["record_id"])
    return ids


def records() -> pd.DataFrame:
    e = pd.read_parquet(DATA / "evidence_records.parquet")
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name"]]
    return e.merge(docs, on="doc_id", how="left")


LLM_README = [
    "Validation à l’aveugle — extraction de texte par LLM (révision Foods-4763513, R1-C2/C3, R2-1, R3-1)",
    "",
    "Ce classeur est identique pour les deux évaluateurs. Le remplir SEUL, sans consulter l’autre évaluateur ni aucun jugement IA.",
    "Les 50 enregistrements ont été tirés au hasard (graine 20261211) parmi les enregistrements LLM valides jamais jugés auparavant.",
    "",
    "Pour chaque ligne, lire source_passage (et au besoin ouvrir le PDF à la page indiquée), puis noter human_check :",
    "   VRAI = la substance, l’aliment, la population, la variable, la statistique, la valeur, l’unité et l’effet sont tous justes",
    "          ET ont le sens que leur donne le passage (ex. : une estimation d’apport n’est pas une DJA ; une LMR n’est pas une DJT) ;",
    "   FAUX = au moins un champ est faux, ou manquant alors que le passage le donne. Indiquer le champ dans champ_errone.",
    "NR est correct quand le passage ne donne pas l’information (ex. : pas d’aliment pour une DJA).",
    "Renseigner validated_by et validated_at sur chaque ligne.",
]
TABLE_README = [
    "Validation à l’aveugle — complément « tableaux par région de légende » (règles v1.1 ; révision Foods-4763513, R1-C11)",
    "",
    "Complète le classeur Validation_T4_tableaux_v1.1 (14 enregistrements « table_region » seulement dans la feuille A).",
    "16 enregistrements valides de type table_region tirés au hasard (graine 20261211), jamais jugés auparavant.",
    "Mêmes consignes que le classeur v1.1 : ouvrir le PDF à la page indiquée ; VRAI si tous les champs sont justes,",
    "FAUX sinon (indiquer le champ dans champ_errone). Une valeur de référence toxicologique n’a pas d’aliment : NR y est correct.",
]
RECALL_README = [
    "Mesure du rappel (recall) — ce que le pipeline a manqué (révision Foods-4763513, R3-2)",
    "",
    "Le pipeline N’EST PAS montré : ne pas consulter les enregistrements extraits avant d’avoir fini.",
    "Feuille Tableaux_30 : 30 tableaux tirés au hasard (graine 20261211) parmi ceux que l’extracteur a parcourus et qui contiennent une unité.",
    "Feuille Passages_30 : 30 passages tirés au hasard parmi les 470 passages envoyés au LLM (50 documents).",
    "",
    "Pour chaque unité (tableau ou passage) :",
    "   1. Ouvrir le PDF à la page indiquée (le texte affiché aide à repérer l’unité ; il peut être mal découpé).",
    "   2. Lister dans la feuille Elements CHAQUE élément de preuve éligible : une substance chimique + une variable du schéma",
    "      (concentration, LMR, DJA, NOAEL, EDI, effet critique…) + sa valeur et son unité (ou l’effet pour une variable qualitative).",
    "      Une ligne par valeur. Reprendre l’unit_id de l’unité. Pour un grand tableau, lister au maximum 15 éléments",
    "      et indiquer le nombre total estimé dans n_elements_total.",
    "   3. Dans la feuille de l’unité, renseigner n_elements_total (0 si l’unité ne contient aucun élément éligible).",
    "Ne pas lister : valeurs de méthode (LOD, LOQ, taux de récupération), données non alimentaires (sang, sol, eau), études in vitro.",
]
GATE_README = [
    "Vérification ciblée (NON aveugle, hors estimation de précision) — enregistrements LLM qui ouvrent seuls une porte (R1-C2)",
    "",
    "Sans ces enregistrements, la substance perdrait une porte d’identification et ne serait plus classée.",
    "Pour chaque ligne : VRAI si l’enregistrement est juste et a bien le sens indiqué par la variable ; FAUX sinon.",
    "Attention aux erreurs de sens : une estimation d’apport (EDI) étiquetée ADI est FAUX.",
]


def build_llm(e: pd.DataFrame, judged: set[str]) -> pd.DataFrame:
    pool = e[(e.source_type == "text") & (e.validation_status == "valid") & ~e.record_id.isin(judged)]
    s = pool.sample(50, random_state=SEED).sort_values(["pdf_name", "page"])
    for k in (1, 2):
        wb = Workbook()
        readme(wb, LLM_README + ["", f"Évaluateur {k}."])
        add_sheet(wb, "LLM_aveugle_50", s[RECORD_COLS], VERDICT, WIDE)
        wb.save(OUT / f"Validation_aveugle_LLM_evaluateur{k}.xlsx")
    s[["record_id", "doc_id", "page", "variable"]].to_csv(MAN / "llm_blind_sample.csv", index=False, encoding="utf-8-sig")
    return s


def build_regions(e: pd.DataFrame, judged: set[str]) -> pd.DataFrame:
    pool = e[(e.source_type == "table_region") & (e.validation_status == "valid") & ~e.record_id.isin(judged)]
    s = pool.sample(16, random_state=SEED).sort_values(["pdf_name", "page"])
    wb = Workbook()
    readme(wb, TABLE_README)
    add_sheet(wb, "Regions_16", s[TABLE_COLS], VERDICT, WIDE)
    wb.save(OUT / "Validation_aveugle_tableaux_v1.1_complement_regions.xlsx")
    s[["record_id", "doc_id", "page", "variable"]].to_csv(MAN / "table_region_complement.csv", index=False,
                                                          encoding="utf-8-sig")
    return s


def table_texts() -> pd.DataFrame:
    t = pd.read_parquet(DATA / "tables.parquet", columns=["table_id", "doc_id", "page", "row", "col", "text_raw",
                                                           "caption", "table_quality"])
    t = t[t.table_quality == "ok"].sort_values(["table_id", "row", "col"])
    t["text_raw"] = t["text_raw"].fillna("").astype(str).str.replace("\n", " ")
    rows = t.groupby(["table_id", "row"], sort=False).agg(doc_id=("doc_id", "first"), page=("page", "first"),
                                                          caption=("caption", "first"),
                                                          line=("text_raw", " | ".join)).reset_index()
    ruled = rows.groupby("table_id", sort=False).agg(doc_id=("doc_id", "first"), page=("page", "first"),
                                                     caption=("caption", "first"),
                                                     texte=("line", "\n".join)).reset_index()
    ruled = ruled.rename(columns={"table_id": "unit_ref"}).assign(type_unite="table_ruled")
    r = pd.read_parquet(DATA / "table_regions.parquet", columns=["region_id", "doc_id", "page", "caption",
                                                                 "region_text_raw"])
    reg = r.rename(columns={"region_id": "unit_ref", "region_text_raw": "texte"}).assign(type_unite="table_region")
    allt = pd.concat([ruled, reg], ignore_index=True)
    allt["texte"] = allt["texte"].fillna("").astype(str)
    return allt[allt["texte"].map(lambda x: bool(NUM_UNIT_RE.search(x)))]


def build_recall() -> tuple[pd.DataFrame, pd.DataFrame]:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name"]]
    tt = table_texts()
    tab = pd.concat([tt[tt.type_unite == "table_ruled"].sample(20, random_state=SEED),
                     tt[tt.type_unite == "table_region"].sample(10, random_state=SEED)])
    tab = tab.merge(docs, on="doc_id", how="left").reset_index(drop=True)
    tab.insert(0, "unit_id", [f"T{i + 1:02d}" for i in range(len(tab))])
    tab["texte"] = tab["texte"].str.slice(0, 3000)

    p = select_passages(first_docs(50)).merge(docs, on="doc_id", how="left")
    pas = p.sample(30, random_state=SEED).reset_index(drop=True)
    pas.insert(0, "unit_id", [f"P{i + 1:02d}" for i in range(len(pas))])
    pas = pas.rename(columns={"text_raw": "texte"})

    unit_todo = {"n_elements_total": None, "validated_by": None, "validated_at": None, "commentaire": None}
    wb = Workbook()
    readme(wb, RECALL_README)
    add_sheet(wb, "Tableaux_30", tab[["unit_id", "type_unite", "pdf_name", "page", "caption", "texte"]], unit_todo,
              {**WIDE, "caption": 40})
    add_sheet(wb, "Passages_30", pas[["unit_id", "pdf_name", "page", "section", "texte"]], unit_todo, WIDE)
    items = pd.DataFrame(columns=["unit_id", "substance", "variable", "statistique", "valeur", "unite", "aliment",
                                  "population", "effet", "commentaire"])
    add_sheet(wb, "Elements", items, {}, {"commentaire": 40, "effet": 30, "aliment": 25})
    ws = wb["Elements"]
    from openpyxl.worksheet.datavalidation import DataValidation
    dv = DataValidation(type="list", formula1='"' + ",".join(VOCAB["variable"]) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add("C2:C1000")
    wb.save(OUT / "Validation_rappel_recall.xlsx")
    tab[["unit_id", "type_unite", "unit_ref", "doc_id", "page"]].to_csv(MAN / "recall_tables.csv", index=False,
                                                                       encoding="utf-8-sig")
    pas[["unit_id", "doc_id", "page", "block_no"]].to_csv(MAN / "recall_passages.csv", index=False,
                                                          encoding="utf-8-sig")
    return tab, pas


def build_gate_check(e: pd.DataFrame) -> pd.DataFrame:
    h = pd.read_csv(DATA / "hazard_identification.csv")
    ret = h[h.status == "retained"]
    ids: list[tuple[str, str]] = []
    for gate, sc, ic in (("valeur de danger (porte 3)", "hazard_value_sources", "hazard_value_record_ids"),
                         ("valeur d’exposition (porte 3)", "exposure_value_sources", "exposure_value_record_ids"),
                         ("effet adverse (porte 2)", "adverse_effect_sources", "adverse_effect_record_ids"),
                         ("lien alimentaire (porte 1)", "food_link_sources", "food_link_record_ids")):
        for src, rid in zip(ret[sc], ret[ic]):
            parts = [x.strip() for x in str(src).split(";") if x.strip() and x != "nan"]
            rec = [x for x in str(rid).split("|") if x and x != "nan"]
            if parts and all("records:" in x for x in parts) and rec and all(x.startswith("T4L-") for x in rec):
                ids += [(x, gate) for x in rec]
    g = pd.DataFrame(ids, columns=["record_id", "porte"])
    s = g.merge(e, on="record_id", how="left").sort_values(["chemical_canonical", "porte"])
    wb = Workbook()
    readme(wb, GATE_README)
    add_sheet(wb, "Portes_LLM", s[["porte", "chemical_canonical"] + RECORD_COLS], VERDICT, WIDE)
    wb.save(OUT / "Verification_portes_LLM.xlsx")
    return s


def main() -> None:
    MAN.mkdir(parents=True, exist_ok=True)
    e = records()
    judged = judged_ids()
    llm = build_llm(e, judged)
    reg = build_regions(e, judged)
    tab, pas = build_recall()
    gate = build_gate_check(e)
    print("LLM blind:", len(llm), llm.variable.value_counts().to_dict())
    print("Region complement:", len(reg))
    print("Recall tables:", tab.type_unite.value_counts().to_dict(), "| passages:", len(pas))
    print("Gate check:", len(gate), gate.groupby(["chemical_canonical", "porte"]).size().to_dict())
    print("Written to", OUT, date.today().isoformat())


if __name__ == "__main__":
    main()
