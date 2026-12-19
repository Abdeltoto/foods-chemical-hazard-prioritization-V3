"""Workbook for the 27 Canadian master-file mappings still marked "to confirm" at submission (R1-C4)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "output" / "v2" / "code"))
from build_validation_workbook import add_sheet  # noqa: E402

SUPP = ROOT / "Article1" / "_txt" / "supp"
OUT = Path(__file__).resolve().parent / "validation" / "Validation_correspondances_a_confirmer_27.xlsx"
COLS = ["dans_classement", "original_analyte_name_retained", "dictionary_substance_name", "cas_registry_number",
        "substance_family", "aggregate", "scope", "chronic_edi_p95_ug_kg_bw_d", "exposure_level_aprime_to_gprime",
        "top_food", "expert_identity_note"]
README = [
    "Correspondances analyte canadien → dictionnaire restées « à confirmer » (révision Foods-4763513, R1-C4)",
    "",
    "L’identité chimique de ces 27 analytes a déjà été confirmée le 7 oct. 2026. Il reste à décider si l’analyte du fichier maître",
    "peut représenter la substance du dictionnaire (ex. : « diméthoate + ométhoate » pour le diméthoate ; base libre / sel ; métabolite).",
    "decision : OUI = correspondance acceptée ; NON = rejetée (la substance sera classée avec l’estimation US ou déclarée non priorisable).",
    "dans_classement = OUI signale les 10 substances qui figurent dans le classement final (à traiter en priorité).",
    "Renseigner validated_by et validated_at sur chaque ligne.",
]


def main() -> None:
    s6 = pd.read_excel(SUPP / "Table_S6_canada_exposure_dictionary_matching.xlsx", "S6_all_analytes")
    s7 = pd.read_excel(SUPP / "Table_S7_chemical_hazard_prioritization.xlsx", "S7_classified")
    p = s6[s6.matching_status == "pending_confirmation"].copy()
    p["dans_classement"] = p.substance_id.isin(s7.substance_id).map({True: "OUI", False: "non"})
    p = p.sort_values(["dans_classement", "dictionary_substance_name"], ascending=[False, True])
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for line in README:
        ws.append([line])
    ws.cell(1, 1).font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 150
    add_sheet(wb, "Correspondances_27", p[COLS],
              {"decision": ["OUI", "NON"], "validated_by": None, "validated_at": None, "commentaire": None},
              {"original_analyte_name_retained": 35, "dictionary_substance_name": 30, "expert_identity_note": 40})
    wb.save(OUT)
    print(OUT.name, len(p), p.dans_classement.value_counts().to_dict())


if __name__ == "__main__":
    main()
