"""T8 — Priority class (7 × 7 matrix, §10) and qualitative confidence (§11). No numeric score.

priority = MATRIX[severity A–G][exposure A′–G′], classes TE, E, ME, M, MF, F, TF (ordinal_grid.py).
A substance is classified only if T5 retained it, its severity was validated by a human (T6) and an exposure
level exists (T7). Otherwise it is "non priorisable", with the reason (rule D3: never a low priority by default).

Confidence: Reliability, Relevance and Consistency are expert judgments on the grids of §11; they are read from
data/confidence_assessment.csv when present (columns substance_id, reliability, relevance, consistency,
assessed_by, assessed_at, comment), otherwise left Indeterminate and the final confidence is Indeterminate.
Two indicators help the assessment and are never converted into a level: exposure source, and the gap in
exposure level between the Canadian and the US estimates when both exist.

Outputs: data/priority_final.csv, reports/t8_priority_report.json
"""
from __future__ import annotations

import json

import pandas as pd

from ordinal_grid import EXPOSURE, PRIORITY, PRIORITY_ABBR, SEVERITY, confidence, exposure_level, priority
from paths_v2 import DATA, REPORTS, V2
from schema_def import NR
from t8_confidence import propose

F_CONF = DATA / "confidence_assessment.csv"
DIMS = ["reliability", "relevance", "consistency"]


def interpretation(priority_class: str, conf: str, reason: str) -> str:
    """§12–13: confidence qualifies the class and never lowers it; high priority + low confidence = research priority."""
    if priority_class == "non priorisable":
        return f"Non priorisable : {reason}"
    base = f"Priorité {priority_class.lower()}"
    if conf == "Low":
        return base + (" – priorité de recherche, données à renforcer" if priority_class in PRIORITY[:3]
                       else " – données à renforcer")
    if conf == "Indeterminate":
        return base + " – confiance non établie"
    return base


def main() -> None:
    sev = pd.read_csv(DATA / "severity.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    exp = pd.read_csv(DATA / "exposure_final.csv", encoding="utf-8-sig", keep_default_na=False)
    df = sev[["substance_id", "canonical_name", "family", "t5_status", "severity_category", "severity_status",
              "proposed_category", "decision", "validator_comment"]].merge(
        exp[["substance_id", "exposure_source", "edi_p95_ug_kg_bw_d", "exposure_level", "p95_canada", "p95_us_lb",
             "ca_analyte", "ca_mapping_validation", "top_food"]], on="substance_id", how="left")
    df["exposure_level"] = df["exposure_level"].replace("", NR).fillna(NR)

    def reason(r) -> str:
        if r.t5_status != "retained":
            return f"non retenu en T5 ({r.t5_status})"
        if r.severity_status != "validated":
            return f"sévérité non validée ({r.severity_status})"
        if r.exposure_level not in EXPOSURE:
            return "pas d’estimation d’exposition"
        return ""

    df["not_prioritizable_reason"] = df.apply(reason, axis=1)
    ok = df["not_prioritizable_reason"] == ""
    df["priority_class"] = [priority(s, e) if o else "non priorisable"
                            for s, e, o in zip(df["severity_category"], df["exposure_level"], ok)]
    df["priority_abbr"] = df["priority_class"].map(PRIORITY_ABBR).fillna("NP")

    def gap(a, b) -> str:
        la, lb = exposure_level(pd.to_numeric(a, errors="coerce")), exposure_level(pd.to_numeric(b, errors="coerce"))
        return str(abs(EXPOSURE.index(la) - EXPOSURE.index(lb))) if la in EXPOSURE and lb in EXPOSURE else NR
    df["exposure_level_gap_canada_us"] = [gap(a, b) for a, b in zip(df["p95_canada"], df["p95_us_lb"])]

    for c in DIMS + ["assessed_by", "assessed_at", "confidence_comment"]:
        df[c] = ""
    if F_CONF.exists():
        ca = pd.read_csv(F_CONF, encoding="utf-8-sig", keep_default_na=False, dtype=str).set_index("substance_id")
        hit = df["substance_id"].isin(ca.index)
        for c in DIMS + ["assessed_by", "assessed_at"]:
            df.loc[hit, c] = df.loc[hit, "substance_id"].map(ca[c])
        df.loc[hit, "confidence_comment"] = df.loc[hit, "substance_id"].map(ca["comment"])
    for c in DIMS:
        df[c] = df[c].replace("", "Indeterminate")
    df["confidence"] = [confidence(a, b, c) if o else NR
                        for a, b, c, o in zip(df["reliability"], df["relevance"], df["consistency"], ok)]
    df["confidence_status"] = ["validée" if a else "à valider" if o else NR for a, o in zip(df["assessed_by"], ok)]

    prop = propose(df[ok & (df["t5_status"] == "retained")])
    prop.to_csv(DATA / "confidence_proposed.csv", index=False, encoding="utf-8-sig")
    prop = prop.set_index("substance_id")
    for c in DIMS + ["confidence"]:
        df[f"{c}_proposed"] = df["substance_id"].map(prop[c]).fillna(NR)
    df["interpretation"] = [interpretation(p, c, r) for p, c, r in
                            zip(df["priority_class"], df["confidence"], df["not_prioritizable_reason"])]
    df["interpretation_if_proposal_accepted"] = [interpretation(p, c, r) for p, c, r in
                                                 zip(df["priority_class"], df["confidence_proposed"], df["not_prioritizable_reason"])]

    order = {p: i for i, p in enumerate(PRIORITY)}
    df["_o"] = df["priority_class"].map(order).fillna(99)
    df["_s"] = df["severity_category"].map({s: i for i, s in enumerate(SEVERITY)}).fillna(99)
    df = df.sort_values(["_o", "_s", "canonical_name"]).drop(columns=["_o", "_s"])
    ret = df[df["t5_status"] == "retained"]
    ret.to_csv(DATA / "priority_final.csv", index=False, encoding="utf-8-sig")

    cls = ret[ret["priority_class"] != "non priorisable"]
    rep = {
        "retained_t5": len(ret), "classified": len(cls),
        "priority_class": {p: int((cls["priority_class"] == p).sum()) for p in PRIORITY},
        "non_prioritizable": ret.loc[ret["priority_class"] == "non priorisable", "not_prioritizable_reason"].value_counts().to_dict(),
        "non_prioritizable_substances": ret.loc[ret["priority_class"] == "non priorisable", ["canonical_name", "not_prioritizable_reason"]]
            .apply(lambda r: f"{r.canonical_name}: {r.not_prioritizable_reason}", axis=1).tolist(),
        "very_high_and_high": cls.loc[cls["priority_class"].isin(PRIORITY[:2]),
                                      ["canonical_name", "severity_category", "exposure_level", "exposure_source"]]
            .apply(lambda r: f"{r.canonical_name} ({r.severity_category} × {r.exposure_level}, {r.exposure_source})", axis=1).tolist(),
        "crosstab_severity_x_exposure": pd.crosstab(cls["severity_category"], cls["exposure_level"]).to_dict(orient="index"),
        "exposure_source_classified": cls["exposure_source"].value_counts().to_dict(),
        "confidence": cls["confidence"].value_counts().to_dict(),
        "confidence_validated": int((cls["confidence_status"] == "validée").sum()),
        "confidence_assessment_file": F_CONF.name if F_CONF.exists() else "absent: Reliability/Relevance/Consistency à évaluer (§11)",
        "confidence_proposed": {c: cls[f"{c}_proposed"].value_counts().to_dict() for c in DIMS + ["confidence"]},
        "research_priority_if_proposal_accepted": cls.loc[cls["interpretation_if_proposal_accepted"].str.contains("recherche"),
                                                          "canonical_name"].tolist(),
        "exposure_level_gap_canada_us": cls["exposure_level_gap_canada_us"].value_counts().sort_index().to_dict(),
    }
    (REPORTS / "t8_priority_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    write_final_table(ret)
    print(json.dumps(rep, indent=2, ensure_ascii=False))


FINAL_COLS = {
    "canonical_name": "Substance", "family": "Famille", "severity_category": "Sévérité ANSES",
    "edi_p95_ug_kg_bw_d": "P95 EDI (µg/kg pc/j)", "exposure_level": "Exposition", "exposure_source": "Source d’exposition",
    "priority_class": "Priorité 7×7", "reliability": "Reliability", "relevance": "Relevance", "consistency": "Consistency",
    "confidence": "Confiance", "confidence_status": "Statut de la confiance", "interpretation": "Interprétation finale",
    "confidence_proposed": "Confiance proposée (règles, à valider)",
    "interpretation_if_proposal_accepted": "Interprétation si la proposition est acceptée", "substance_id": "Identifiant",
}


def write_final_table(ret: pd.DataFrame) -> None:
    """final_prioritization.xlsx: the output table of §13, the 7 × 7 matrix with counts, and a read-me."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from ordinal_grid import MATRIX

    t = ret[list(FINAL_COLS)].rename(columns=FINAL_COLS).copy()
    t["Source d’exposition"] = t["Source d’exposition"].replace(
        {"canada_master_file": "Canada (fichier maître)", "us_nhanes_x_fda_tds_lb": "US (NHANES × TDS, borne basse)",
         "none": "aucune"})
    t["P95 EDI (µg/kg pc/j)"] = pd.to_numeric(t["P95 EDI (µg/kg pc/j)"], errors="coerce")
    colors = dict(zip(["TE", "E", "ME", "M", "MF", "F", "TF"],
                      ["C00000", "FF0000", "FF8C00", "FFD966", "C6E0B4", "A9D08E", "70AD47"]))
    wb = Workbook()
    ws = wb.active
    ws.title = "Lisez-moi"
    for line in [
        "Priorisation finale — format du tableau de sortie du §13 de la méthodologie intégrée v2",
        "",
        "Priorité 7×7 = croisement de la sévérité ANSES (A–G, validée en T6) et du niveau d’exposition A′–G′ (T7).",
        "Confiance = règle non compensatoire du §11 sur Reliability, Relevance et Consistency validées par un expert.",
        "Tant qu’une substance n’a pas de confiance validée, elle vaut Indeterminate (statut « à valider »).",
        "La colonne « Confiance proposée » vient des règles de t8_confidence.py ; elle n’est pas une évaluation d’expert.",
        "La confiance ne modifie jamais la classe de priorité : priorité élevée + confiance faible = priorité de recherche.",
        "Non priorisable : non retenu en T5, sévérité non validée ou sans exposition ; jamais classé faible par défaut.",
        "Les seuils d’exposition sont relatifs au fichier maître canadien et ne sont pas des valeurs sanitaires.",
    ]:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 120

    ws = wb.create_sheet("Priorisation_finale")
    ws.append(list(t.columns))
    for row in t.itertuples(index=False):
        ws.append(["" if isinstance(v, float) and pd.isna(v) else v for v in row])
    pcol = list(t.columns).index("Priorité 7×7") + 1
    for j in range(1, len(t.columns) + 1):
        c = ws.cell(1, j)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E78")
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(j)].width = {1: 30, 13: 50, 15: 50}.get(j, 15)
    for i in range(2, len(t) + 2):
        abbr = PRIORITY_ABBR.get(ws.cell(i, pcol).value)
        if abbr:
            ws.cell(i, pcol).fill = PatternFill("solid", fgColor=colors[abbr])
        ws.cell(i, 4).number_format = "0.000E+00"
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    ws = wb.create_sheet("Matrice_7x7")
    cls = ret[ret["priority_class"] != "non priorisable"]
    n = pd.crosstab(cls["severity_category"], cls["exposure_level"])
    ws.append(["Sévérité / Exposition"] + EXPOSURE)
    for i, s in enumerate(SEVERITY):
        ws.append([s] + [f"{MATRIX[i][j]} ({int(n.at[s, e]) if s in n.index and e in n.columns else 0})"
                         for j, e in enumerate(EXPOSURE)])
        for j in range(7):
            ws.cell(i + 2, j + 2).fill = PatternFill("solid", fgColor=colors[MATRIX[i][j]])
    ws.append([])
    ws.append(["Classe (nombre de substances classées dans la case). " + "; ".join(f"{a} = {p}" for p, a in PRIORITY_ABBR.items())])
    for j in range(1, 9):
        ws.column_dimensions[get_column_letter(j)].width = 14
    wb.save(V2 / "final_prioritization.xlsx")


if __name__ == "__main__":
    main()
