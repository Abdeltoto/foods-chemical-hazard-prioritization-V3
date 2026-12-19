"""T9 — Stratified validation sample (§14) and blind gold-standard template; T10 timing set (§15).

Eligible documents: canonical (no duplicate), text layer present, English, 3–25 pages, at most 800 table cells (a
manual extraction stays feasible), at least 3 main-text mentions of one family, at least one table or one passage the
LLM would receive, and never seen before: not among the 50 development documents of the LLM extractor and not in any
earlier review sample (reports/*sample*.csv, t4_table_acceptance*.csv).

Strata: family (metal, pesticide, mycotoxin, process contaminant, other families; dominant family of the main text)
× document type (article, review, agency/government, other) × structure (tables or text only; ≤ 12 or > 12 pages).
Draw (seed 20261009): 5 documents per family; within a family, each pick goes to the type × structure stratum least
represented so far in the whole sample (ties broken at random). Then 2 more documents per family, drawn the same way
from what is left, form the T10 timing set: the AI output on those is verified with a stopwatch by someone who has
not annotated them, so that verification time is not shortened by a previous manual reading.

Outputs:
  data/validation_sample.csv                          35 documents, set = T9_gold | T10_timing
  validation/T9_gold_template_<date>.xlsx             blind: no AI record is shown
"""
from __future__ import annotations

import glob
from datetime import date

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from paths_v2 import CORPUS, DATA, REPORTS, V2
from schema_def import VOCAB
from t4_llm_extract import first_docs, select_passages

SEED = 20261009
N_GOLD, N_TIMING = 5, 2
FAMILIES = {"metal_element": "metal", "pesticide": "pesticide", "mycotoxin": "mycotoxin",
            "process_contaminant": "process_contaminant"}
TYPES = {"scientific_article": "article", "scientific_review": "review", "efsa_scientific_output": "agency_government",
         "government_report": "agency_government", "toxicological_evaluation": "agency_government",
         "surveillance_data": "agency_government"}
GOLD_COLS = ["doc_id", "page", "table_or_text", "source_passage", "chemical_raw", "cas", "food_raw", "food_category",
             "country", "population_raw", "population_category", "variable", "statistic", "value_raw", "unit_raw",
             "n_samples", "lod_raw", "loq_raw", "effect_raw", "comment"]
LISTS = {"table_or_text": ["table", "text"], "food_category": VOCAB["food_category"],
         "population_category": VOCAB["population_category"], "variable": VOCAB["variable"],
         "statistic": VOCAB["statistic"]}
GOLD_ROWS = 1500
GREEN, HEAD = PatternFill("solid", fgColor="E2EFDA"), PatternFill("solid", fgColor="1F4E78")


def seen_documents(docs: pd.DataFrame) -> set[str]:
    seen = set(first_docs(50))
    for f in glob.glob(str(REPORTS / "*sample*.csv")) + glob.glob(str(REPORTS / "t4_table_acceptance*.csv")):
        x = pd.read_csv(f, encoding="utf-8-sig", low_memory=False)
        if "doc_id" in x:
            seen |= set(x["doc_id"])
        elif "pdf_name" in x:
            seen |= set(docs.loc[docs["pdf_name"].isin(x["pdf_name"]), "doc_id"])
    return seen


def eligible() -> pd.DataFrame:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    d = docs[~docs["is_duplicate"].astype(bool) & ~docs["ocr_needed"].astype(bool) & (docs["language"] == "en")
             & docs["n_pages"].between(3, 25) & (docs["n_table_cells"] <= 800)]
    d = d[~d["doc_id"].isin(seen_documents(docs))]
    ds = pd.read_csv(DATA / "doc_substances.csv", encoding="utf-8-sig")
    ds = ds[ds["doc_id"].isin(d["doc_id"]) & (ds["family"] != "NR")]
    fam = ds.groupby(["doc_id", "family"])["n_main"].sum().reset_index().sort_values("n_main", ascending=False) \
            .drop_duplicates("doc_id").set_index("doc_id")
    d = d[d["doc_id"].isin(fam.index[fam["n_main"] >= 3])].copy()
    d["dominant_family"] = d["doc_id"].map(fam["family"])
    npass = select_passages(d["doc_id"].tolist()).groupby("doc_id").size()
    d["n_llm_passages"] = d["doc_id"].map(npass).fillna(0).astype(int)
    d = d[(d["n_tables"] > 0) | (d["n_llm_passages"] > 0)].copy()
    d["family_group"] = d["dominant_family"].map(FAMILIES).fillna("other_families")
    d["doc_type_group"] = d["doc_type"].map(TYPES).fillna("other")
    d["structure"] = np.where(d["n_tables"] > 0, "tables", "text_only") + np.where(d["n_pages"] <= 12, "_short", "_long")
    return d


def draw(pool: pd.DataFrame, per_family: int, rng: np.random.Generator, counts: dict) -> list[str]:
    picked = []
    for fg in sorted(pool["family_group"].unique()):
        cand = pool[pool["family_group"] == fg]
        for _ in range(min(per_family, len(cand))):
            strata = cand.groupby(["doc_type_group", "structure"]).size().index.tolist()
            low = min(counts.get(s, 0) for s in strata)
            target = [s for s in strata if counts.get(s, 0) == low]
            s = target[rng.integers(len(target))]
            sub = cand[(cand["doc_type_group"] == s[0]) & (cand["structure"] == s[1])]
            doc = sub["doc_id"].iloc[rng.integers(len(sub))]
            picked.append(doc)
            counts[s] = counts.get(s, 0) + 1
            cand = cand[cand["doc_id"] != doc]
    return picked


def style_header(ws, cols, todo=()):
    for j, c in enumerate(cols, 1):
        cell = ws.cell(1, j)
        cell.font, cell.alignment = Font(bold=True, color="FFFFFF"), Alignment(wrap_text=True, vertical="top")
        cell.fill = PatternFill("solid", fgColor="548235") if c in todo else HEAD


def workbook(gold: pd.DataFrame) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for text, bold in [
        ("T9 — Jeu de référence manuel (§14) : 25 documents, extraction à l’aveugle", True),
        ("", False),
        ("But : mesurer précision, rappel et F1 de l’extraction IA, champ par champ. L’IA a déjà traité ces documents ;", False),
        ("ses résultats ne sont PAS dans ce classeur et ne doivent pas être consultés avant la fin de l’annotation.", False),
        ("", False),
        ("Pour chaque document de la feuille Documents :", True),
        ("1. Noter l’heure de début, lire le PDF en entier (texte et tableaux).", False),
        ("2. Saisir dans Gold_records UNE LIGNE PAR VALEUR rapportée par le document, pour les variables de la liste :", False),
        ("   concentration, taux de détection, LMR/ML, valeurs toxicologiques (DJA, DJT, ARfD, NOAEL, BMDL…), EDI, HQ, MOE,", False),
        ("   effets qualitatifs (effet critique, organe cible, cancérogénicité, génotoxicité…).", False),
        ("   Ne pas saisir : valeurs citées d’une autre étude (sauf valeurs toxicologiques et limites réglementaires),", False),
        ("   valeurs dans l’urine, le sang, le sol ou l’eau non destinée à la boisson, essais in vitro ou de dopage.", False),
        ("3. Copier le passage source mot pour mot (phrase, ou ligne du tableau avec son en-tête) et la page du PDF.", False),
        ("4. Champs absents du document : NR (jamais vide, jamais 0). Valeur non détectée : écrire ce que dit le document (« <LOD », « nd »).", False),
        ("5. Noter l’heure de fin et le temps total en minutes (T_manual_min) dans Documents. Ce temps sert au §15.", False),
        ("   Si le document ne contient aucune valeur extractible, mettre « oui » dans aucune_donnee.", False),
        ("", False),
        ("Une extraction comptera comme juste seulement si valeur + unité + substance + aliment/population + contexte (page) sont justes.", True),
        ("Listes déroulantes : variable, statistic, food_category, population_category (définitions dans Vocabulaire).", False),
        ("Les colonnes vertes sont à remplir. Ne pas modifier doc_id, ni l’ordre des colonnes.", False),
    ]:
        ws.append([text])
        ws.cell(ws.max_row, 1).font = Font(bold=bold, size=13 if ws.max_row == 1 else 11)
    ws.column_dimensions["A"].width = 140

    ws = wb.create_sheet("Documents")
    dcols = ["doc_id", "pdf_name", "pdf_path", "year", "n_pages", "n_tables", "family_group", "doc_type_group", "structure"]
    todo = ["annotator", "started_at", "finished_at", "T_manual_min", "aucune_donnee", "comment"]
    ws.append(dcols + todo)
    for r in gold.itertuples():
        ws.append([r.doc_id, r.pdf_name, str(CORPUS / r.rel_path), r.year, r.n_pages, r.n_tables, r.family_group,
                   r.doc_type_group, r.structure] + [""] * len(todo))
    style_header(ws, dcols + todo, todo)
    for j, c in enumerate(dcols + todo, 1):
        ws.column_dimensions[get_column_letter(j)].width = {"pdf_name": 45, "pdf_path": 60, "comment": 40}.get(c, 14)
        if c in todo:
            for i in range(2, len(gold) + 2):
                ws.cell(i, j).fill = GREEN
    dv = DataValidation(type="list", formula1='"oui,non"', allow_blank=True)
    ws.add_data_validation(dv)
    col = get_column_letter((dcols + todo).index("aucune_donnee") + 1)
    dv.add(f"{col}2:{col}{len(gold) + 1}")
    ws.freeze_panes = "B2"

    ws = wb.create_sheet("Vocabulaire")
    ws.append(["champ", "valeurs admises"])
    for k, v in LISTS.items():
        ws.append([k, ", ".join(v)])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 22, 150
    vs = wb.create_sheet("_listes")
    for j, (k, v) in enumerate(LISTS.items(), 1):
        vs.cell(1, j, k)
        for i, x in enumerate(v, 2):
            vs.cell(i, j, x)
    j = len(LISTS) + 1
    vs.cell(1, j, "doc_id")
    for i, x in enumerate(gold["doc_id"], 2):
        vs.cell(i, j, x)
    vs.sheet_state = "hidden"

    ws = wb.create_sheet("Gold_records")
    ws.append(GOLD_COLS + ["annotator", "annotated_at"])
    style_header(ws, GOLD_COLS + ["annotator", "annotated_at"], set(GOLD_COLS + ["annotator", "annotated_at"]))
    for j, c in enumerate(GOLD_COLS + ["annotator", "annotated_at"], 1):
        letter = get_column_letter(j)
        ws.column_dimensions[letter].width = {"source_passage": 60, "food_raw": 25, "effect_raw": 30, "comment": 30}.get(c, 14)
        src = list(LISTS) + ["doc_id"]
        if c in src:
            k = src.index(c) + 1
            n = len(LISTS[c]) if c in LISTS else len(gold)
            dv = DataValidation(type="list", formula1=f"=_listes!${get_column_letter(k)}$2:${get_column_letter(k)}${n + 1}",
                                allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{letter}2:{letter}{GOLD_ROWS + 1}")
    ws.freeze_panes = "B2"
    return wb


def main() -> None:
    d = eligible()
    rng = np.random.default_rng(SEED)
    counts: dict = {}
    gold_ids = draw(d, N_GOLD, rng, counts)
    timing_ids = draw(d[~d["doc_id"].isin(gold_ids)], N_TIMING, rng, {})
    s = pd.concat([d[d["doc_id"].isin(gold_ids)].assign(set="T9_gold"),
                   d[d["doc_id"].isin(timing_ids)].assign(set="T10_timing")])
    cols = ["set", "doc_id", "pdf_name", "rel_path", "year", "doc_type", "n_pages", "n_tables", "n_table_cells",
            "n_llm_passages", "dominant_family", "family_group", "doc_type_group", "structure"]
    s = s[cols].sort_values(["set", "family_group", "doc_id"], ascending=[False, True, True])
    s.to_csv(DATA / "validation_sample.csv", index=False, encoding="utf-8-sig")
    gold = s[s["set"] == "T9_gold"]
    f = V2 / "validation" / f"T9_gold_template_{date.today().isoformat()}.xlsx"
    workbook(gold).save(f)
    print(f"eligible {len(d)} | {f.name}")
    for c in ["family_group", "doc_type_group", "structure"]:
        print(c, gold[c].value_counts().to_dict())
    print("pages", int(gold["n_pages"].sum()), "| timing set", s[s["set"] == "T10_timing"]["family_group"].value_counts().to_dict())


if __name__ == "__main__":
    main()
