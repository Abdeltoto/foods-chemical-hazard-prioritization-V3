"""T8 — Rule-based proposal of Reliability, Relevance and Consistency (§11), for human validation.

§11 makes the three dimensions expert judgments. This script only proposes a level for each classified
substance, from what the pipeline knows, with the reason written out; the proposal never reaches the final
confidence until a human accepts or corrects it (validation/Validation_confiance_T8_<date>.xlsx, read back by
read_validation_workbook.py into data/confidence_assessment.csv).

Rules, fixed before looking at the results:
  Reliability = the weaker of the two bases of the priority class
    severity basis   High      category published by Anses (P1) or a rule of the decision tree fired on traceable
                               evidence (Chemi, T4 records)
                     Moderate  no rule fired: the category rests on the validator's judgment (X0, N1)
                     Low       no traceable evidence for the category
    exposure basis   High      Canadian master file (monitoring data, documented Monte Carlo), analyte validated
                               as the substance itself
                     Moderate  Canadian line kept with a reservation (sum, group, mapping still to confirm), or US
                               NHANES × FDA TDS (lower bound, single 24-h recall, secondary source)
  Relevance
    High       Canadian general population, dietary route, analyte specific to the substance
    Moderate   US population, or Canadian line that is a sum, a group or a mapping still to confirm
  Consistency, between independent exposure estimates (Canada, US, P95 published in the corpus)
    High       at least two estimates, levels A′–G′ at most one level apart
    Moderate   two or three levels apart, or four and more when one estimate is G′ only because the substance was
               never detected in that survey (divergence explained by non-detection)
    Low        four levels and more, both estimates positive (contradiction without explanation)
    Indeterminate  a single estimate
Final level: ordinal_grid.confidence (non-compensatory rule of §11).

`propose()` is called by t8_priority.py, which writes data/confidence_proposed.csv; run this script after it to
build the workbook validation/Validation_confiance_T8_<date>.xlsx.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from build_validation_workbook import add_sheet
from ordinal_grid import EXPOSURE, confidence, exposure_level
from paths_v2 import DATA, V2

LEVELS = ["Low", "Moderate", "High", "Indeterminate"]
RANK = {"Low": 0, "Moderate": 1, "High": 2}
FIRED = {"P1", "A1", "A2", "B1", "C1", "D1", "E1", "F1", "G1"}
CA = "canada_master_file"
RULES_VERSION = "t8_confidence.py v1.0 (9 oct. 2026)"


def weaker(*levels: str) -> str:
    return min(levels, key=RANK.get)


def severity_basis(r) -> tuple[str, str]:
    if not r.evidence_source:
        return "Low", "aucune preuve traçable pour la catégorie"
    if r.rule_id == "P1":
        return "High", f"catégorie publiée par l’Anses ({r.evidence_source.split(';')[0]})"
    if r.rule_id in FIRED:
        return "High", f"règle Anses {r.rule_id} déclenchée sur preuve traçable ({r.evidence_source.split(';')[0]})"
    return "Moderate", f"aucune règle déclenchée ({r.rule_id}) : catégorie fixée par jugement d’expert"


def ca_reservation(r) -> str:
    if r.ca_aggregate in ("True", "true", "1"):
        return "ligne canadienne agrégée (somme ou groupe)"
    if r.ca_mapping_validation == "precision":
        return "ligne canadienne gardée avec précision (somme de formes)"
    if r.ca_mapping_validation == "a_confirmer":
        return "correspondance par nom anglais à confirmer"
    return ""


def exposure_basis(r) -> tuple[str, str]:
    if r.exposure_source == CA:
        res = ca_reservation(r)
        return ("Moderate", f"fichier maître canadien, {res}") if res else \
            ("High", "fichier maître canadien (surveillance, Monte Carlo documenté), analyte validé")
    return "Moderate", "source US secondaire (borne basse, un seul rappel de 24 h)"


def relevance(r) -> tuple[str, str]:
    if r.exposure_source != CA:
        return "Moderate", "population américaine (NHANES), voie alimentaire"
    res = ca_reservation(r)
    return ("Moderate", f"population canadienne, voie alimentaire, mais {res}") if res else \
        ("High", "population générale canadienne, voie alimentaire, analyte propre à la substance")


def consistency(levels: dict[str, str]) -> tuple[str, str]:
    lv = {k: v for k, v in levels.items() if v in EXPOSURE}
    if len(lv) < 2:
        return "Indeterminate", "une seule estimation d’exposition" if lv else "aucune estimation"
    idx = {k: EXPOSURE.index(v) for k, v in lv.items()}
    gap = max(idx.values()) - min(idx.values())
    txt = ", ".join(f"{k} {v}" for k, v in lv.items()) + f" (écart {gap})"
    if gap <= 1:
        return "High", txt
    if gap <= 3:
        return "Moderate", txt
    if "G′" in lv.values():
        return "Moderate", txt + " ; écart expliqué par la non-détection dans une des enquêtes"
    return "Low", txt + " ; contradiction sans explication"


def propose(p: pd.DataFrame) -> pd.DataFrame:
    """p: classified substances (columns of priority_final.csv). Returns one proposal per substance."""
    p = p.astype(str).replace("nan", "")
    sev = pd.read_csv(DATA / "severity.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    exp = pd.read_csv(DATA / "exposure_final.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    pub = pd.read_csv(DATA / "exposure_p95_published.csv", encoding="utf-8-sig")
    pub_max = pub.groupby("chemical_canonical")["value_harmonized"].max()
    df = p.merge(sev[["substance_id", "rule_id", "evidence_source"]], on="substance_id", how="left") \
          .merge(exp[["substance_id", "ca_aggregate"]], on="substance_id", how="left").fillna("")
    rows = []
    for r in df.itertuples():
        sb, sb_why = severity_basis(r)
        eb, eb_why = exposure_basis(r)
        rel = weaker(sb, eb)
        rlv, rlv_why = relevance(r)
        levels = {"Canada": exposure_level(pd.to_numeric(r.p95_canada, errors="coerce")),
                  "US": exposure_level(pd.to_numeric(r.p95_us_lb, errors="coerce"))}
        if r.canonical_name in pub_max:
            levels["publié"] = exposure_level(float(pub_max[r.canonical_name]))
        con, con_why = consistency(levels)
        rows.append({"substance_id": r.substance_id, "reliability": rel,
                     "reliability_reason": f"sévérité : {sb_why} ; exposition : {eb_why}",
                     "relevance": rlv, "relevance_reason": rlv_why, "consistency": con, "consistency_reason": con_why,
                     "confidence": confidence(rel, rlv, con),
                     "rules": RULES_VERSION})
    return pd.DataFrame(rows)


def main() -> None:
    df = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    df = df[df["priority_class"] != "non priorisable"]
    out = pd.read_csv(DATA / "confidence_proposed.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    sheet = df[["substance_id", "canonical_name", "family", "severity_category", "exposure_level", "priority_class",
                "exposure_source", "p95_canada", "p95_us_lb", "ca_mapping_validation"]].merge(
        out.drop(columns=["rules"]), on="substance_id")
    sheet = sheet.rename(columns={c: f"{c}_proposé" for c in ["reliability", "relevance", "consistency", "confidence"]})
    todo = {"decision": ["accepté", "corrigé"], "reliability": LEVELS, "relevance": LEVELS, "consistency": LEVELS,
            "assessed_by": None, "assessed_at": None, "comment": None}
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    readme = [
        ("Validation humaine — confiance qualitative (§11), 179 substances classées", True),
        ("", False),
        ("La méthodologie fait de Reliability, Relevance et Consistency des jugements d’expert. Les niveaux affichés", False),
        ("sont une PROPOSITION calculée par des règles fixées à l’avance (colonnes *_proposé et *_reason).", False),
        ("Aucune proposition n’entre dans la priorisation finale tant qu’elle n’est pas acceptée ou corrigée ici.", False),
        ("", False),
        ("Règles de la proposition :", True),
        ("Reliability = la plus faible des deux bases : sévérité (catégorie publiée par l’Anses ou règle de l’arbre déclenchée sur preuve traçable = High ;", False),
        ("   jugement d’expert sans règle = Moderate ; aucune preuve = Low) et exposition (fichier maître canadien,", False),
        ("   analyte validé = High ; ligne canadienne avec réserve ou source US = Moderate).", False),
        ("Relevance : population canadienne, voie alimentaire, analyte propre = High ; population US ou ligne avec réserve = Moderate.", False),
        ("Consistency : écart entre les estimations d’exposition indépendantes (Canada, US, P95 publié) ; ≤ 1 niveau = High ;", False),
        ("   2–3 niveaux = Moderate (4 et plus aussi si l’une est G′ par non-détection) ; ≥ 4 sans explication = Low ;", False),
        ("   une seule estimation = Indeterminate.", False),
        ("Confiance finale = règle non compensatoire du §11 (calculée par le pipeline, ne pas la saisir).", False),
        ("", False),
        ("Ce que les règles ne voient pas, et que l’expert peut corriger : qualité analytique des études, données sur les", True),
        ("populations vulnérables, concordance des lignes de preuve toxicologiques.", True),
        ("", False),
        ("À remplir (colonnes vertes) :", True),
        ("decision : accepté (les trois niveaux proposés sont repris) ou corrigé (saisir les trois niveaux retenus).", False),
        ("reliability / relevance / consistency : Low, Moderate, High ou Indeterminate (obligatoire si corrigé).", False),
        ("assessed_by, assessed_at, comment : sur chaque ligne traitée. Une ligne vide reste Indeterminate.", False),
    ]
    for text, bold in readme:
        ws.append([text])
        ws.cell(ws.max_row, 1).font = Font(bold=bold)
    ws.column_dimensions["A"].width = 150
    add_sheet(wb, "Confiance_T8", sheet, todo, {"reliability_reason": 60, "relevance_reason": 40, "consistency_reason": 40,
                                                 "canonical_name": 24})
    f = V2 / "validation" / f"Validation_confiance_T8_{date.today().isoformat()}.xlsx"
    wb.save(f)
    print(f.name, len(out))
    for c in ["reliability", "relevance", "consistency", "confidence"]:
        print(c, out[c].value_counts().to_dict())


if __name__ == "__main__":
    main()
