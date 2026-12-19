"""Acceptance sample of the table extraction, rule-set 1.1 (food of limits, 9 Oct. 2026).

The sample of rule-set 1.0 (reports/t4_table_acceptance_final_judged.csv, human review of 8 Oct.) became a development
round: its 2 errors on MRLs without food led to rule-set 1.1. This script draws, after the last rule change:
  A. 50 valid table records at random (seed 20261009), excluding the 50 records of the previous sample;
  B. 20 valid MRL/ML records whose food was set by the new rules (changed from rule-set 1.0), not in A.
The reviewer's sheet is blind: no AI judgment. Outputs:
  reports/t4_table_acceptance_v11.csv (both samples, with the rule that set the food, for the analysis)
  validation/Validation_T4_tableaux_v1.1_<date>.xlsx
"""
from __future__ import annotations

from datetime import date

import pandas as pd
from openpyxl import Workbook

from build_validation_workbook import add_sheet
from paths_v2 import DATA, REPORTS, V2

SEED = 20261009
COLS = ["record_id", "doc_id", "pdf_name", "page", "source_type", "chemical_raw", "chemical_canonical", "food_raw",
        "food_category", "population_raw", "variable", "statistic", "value_raw", "unit_raw", "value_harmonized",
        "unit_harmonized", "source_passage", "context_passage"]
TODO = {"human_check": ["VRAI", "FAUX"], "validated_by": None, "validated_at": None, "commentaire": None}
README = [
    "Validation humaine — extraction des tableaux T4, version 1.1 des règles (9 oct. 2026)",
    "",
    "Pourquoi : la relecture du 8 oct. a montré que l’aliment manquait pour la moitié des LMR et teneurs maximales.",
    "Les règles ont été corrigées (code produit de l’annexe I du règlement 396/2005, libellé de ligne, cellule fusionnée).",
    "La précision doit être mesurée de nouveau sur un échantillon tiré après cette correction.",
    "",
    "Relecture à l’aveugle : le jugement de l’IA n’est pas affiché. Il sera produit séparément pour mesurer l’accord.",
    "",
    "Feuille A_aleatoire_50 : 50 enregistrements tirés au hasard parmi tous les enregistrements valides des tableaux.",
    "   C’est la mesure de précision qui sera publiée.",
    "Feuille B_aliments_LMR_20 : 20 LMR / teneurs maximales dont l’aliment vient des nouvelles règles (contrôle ciblé).",
    "",
    "Pour chaque ligne, ouvrir le PDF à la page indiquée et noter human_check :",
    "   VRAI = substance, aliment, variable, statistique, valeur et unité sont tous justes ;",
    "   FAUX = au moins un champ est faux ou manquant alors que le tableau le donne. Préciser lequel dans commentaire.",
    "Une valeur de référence toxicologique (DJA, ARfD, NOAEL…) n’a pas d’aliment : NR y est correct.",
    "Renseigner validated_by et validated_at sur chaque ligne.",
]


def main() -> None:
    n = pd.read_csv(DATA / "t4_table_records_validated.csv", encoding="utf-8-sig", keep_default_na=False, low_memory=False)
    o = pd.read_csv(DATA / "t4_table_records_validated_v1.0.csv", encoding="utf-8-sig", keep_default_na=False, low_memory=False)
    prev = set(pd.read_csv(REPORTS / "t4_table_acceptance_final_judged.csv", encoding="utf-8-sig")["record_id"])
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")[["doc_id", "pdf_name"]]
    v = n[n["validation_status"] == "valid"].merge(docs, on="doc_id", how="left")

    a = v[~v["record_id"].isin(prev)].sample(50, random_state=SEED).assign(sample="A_random")
    old_food = dict(zip(o["record_id"], o["food_raw"]))
    changed = v["variable"].isin(["MRL", "ML"]) & (v["food_raw"] != "NR") & \
        (v["record_id"].map(old_food).fillna("absent") != v["food_raw"])
    b = v[changed & ~v["record_id"].isin(set(a["record_id"]) | prev)].sample(20, random_state=SEED).assign(sample="B_limit_food")
    both = pd.concat([a, b])
    both["food_rule"] = both["ambiguity_note"].where(both["ambiguity_note"].str.contains("commodity"), "")
    both[["sample", "food_rule", "ambiguity_note"] + COLS].to_csv(REPORTS / "t4_table_acceptance_v11.csv", index=False,
                                                                  encoding="utf-8-sig")
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for line in README:
        ws.append([line])
    ws.column_dimensions["A"].width = 150
    big = {"source_passage": 55, "context_passage": 40, "pdf_name": 35, "food_raw": 28}
    add_sheet(wb, "A_aleatoire_50", a[COLS], TODO, big)
    add_sheet(wb, "B_aliments_LMR_20", b[COLS], TODO, big)
    out = V2 / "validation" / f"Validation_T4_tableaux_v1.1_{date.today().isoformat()}.xlsx"
    wb.save(out)
    print(out.name, "| A by variable:", a["variable"].value_counts().to_dict(), "| B by variable:",
          b["variable"].value_counts().to_dict(), "| eligible B:", int((changed & ~v["record_id"].isin(prev)).sum()))


if __name__ == "__main__":
    main()
