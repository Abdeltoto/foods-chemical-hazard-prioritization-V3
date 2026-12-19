"""T7 — Canadian exposure from the master file and ordinal exposure level A′–G′ (methodology v2, §8–9).

Input: validation/retours/Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx, sheet `Priorisation_finale`
  (428 analytes, Canadian TDS x consumption, Monte Carlo, adults 19+, P95 EDI in µg/kg bw/day, maximum admissible
  P95 across sources/origins; same P95 as the 6 Oct. file, exposure now given as A′–G′).

Steps:
  1. Analyte names -> T3 substance_id with deterministic rules only: encoding repair, French->English table,
     French endings, and the English names of the analytes confirmed by N. Rabhi (master_names_en.yaml).
     Human decisions are applied on top: automatic mappings rejected in master_mapping_validation.csv, analytes
     declared out of scope in master_identity_validation.csv. No fuzzy matching.
  2. Check that the sextile thresholds of §9 are reproduced from the file and that the file levels follow.
  3. Final exposure per substance: Canadian P95 when available, otherwise the US NHANES x FDA TDS P95 (lower
     bound, t7_exposure.py), both classified A′–G′ with the §9 thresholds. Rows that collapse onto one substance
     keep a substance-specific row before an aggregate row (sum of parent + metabolites, co-eluting congeners),
     then the maximum P95 (rule of the master file).

Outputs: data/exposure_p95_canada.csv, data/master_unmapped_analytes.csv, data/exposure_final.csv,
         reports/t7_master_canada_report.json
"""
from __future__ import annotations

import json
import re
import unicodedata

import numpy as np
import pandas as pd
import yaml
from scipy.stats import spearmanr

from ordinal_grid import SEXTILES, exposure_level, sextiles
from paths_v2 import CODE, DATA, REPORTS, V2
from schema_def import NR
from substance_matcher import Dictionary, resolve

MASTER = V2 / "validation" / "retours" / "Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx"
NAMES = yaml.safe_load((CODE / "master_names_en.yaml").read_text(encoding="utf-8"))
FR_EN = {
    "fer": "iron", "bore": "boron", "cuivre": "copper", "titane": "titanium", "molybdene": "molybdenum",
    "chrome": "chromium", "etain": "tin", "plomb": "lead", "mercure": "mercury", "antimoine": "antimony",
    "argent": "silver", "baryum": "barium", "beryllium": "beryllium", "magnesium": "magnesium",
    "manganese": "manganese", "selenium": "selenium", "strontium": "strontium", "lithium": "lithium",
    "total arsenic": "arsenic", "arsenic total": "arsenic", "biphenyle": "biphenyl",
    "ethylene thiouree": "ethylenethiourea", "butoxyde de piperonyle": "piperonyl butoxide",
    "aflatoxine m1": "aflatoxin M1", "zearalenone(ppb)": "zearalenone", "zeaeralanone": "zearalanone",
    "dieldrine": "dieldrin", "endrine": "endrin", "lindane (gamma-bhc)": "lindane",
    "ddt et ses metabolites": "DDT", "endosulfane totale": "endosulfan", "permethrine (totale)": "permethrin",
    "carbendazime/thiophanate-methyl": "carbendazim", "carbendazim/thiophanate methyl": "carbendazim",
    "inorganic arsenic (iii)": "arsenic, inorganic", "inorganic arsenic (v)": "arsenic, inorganic",
    "pah total": "polycyclic aromatic hydrocarbons", "di-(2-ethylhexyl) phthalate (dehp)": "DEHP",
    "acide oxolinique": "oxolinic acid", "penicilline g": "penicillin G",
    **NAMES["names"],
}
AGGREGATES = NAMES["aggregates"]
MOJIBAKE = {"č": "è", "Č": "È", "ę": "ê", "’": "'"}
F_MAP_VAL = DATA / "master_mapping_validation.csv"
F_ID_VAL = DATA / "master_identity_validation.csv"


def ws(s: str) -> str:
    return " ".join(s.split())


def fold(s: str) -> str:
    s = "".join(MOJIBAKE.get(c, c) for c in s)
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).replace("\ufffd", "e")


def key(name: str) -> str:
    return ws(fold(str(name)).lower())


def candidates(name: str) -> list[str]:
    f = ws(fold(name).strip())
    low = f.lower()
    out = [name, f]
    for k in (low, low.replace("deendosulfane", "d'endosulfane")):
        if k in FR_EN:
            out.insert(0, FR_EN[k])
    base = re.sub(r"\s*\((?:ppb|totale?|cis|trans|[ivx, ]+)\)\s*$", "", f, flags=re.I).strip()
    out.append(base)
    m = re.match(r"(?i)phtalate de (di\s*-?\s*[\w-]+)", base)
    if m:
        out.append(m.group(1).replace(" ", "") + " phthalate")
    for b in (base, f):
        if re.search(r"(ine|ide|ane|ole|ate|one|ene|ile|ime|ze|be|phe|xe|que)$", b, re.I) and len(b) > 5:
            out.append(b[:-1])                                   # azoxystrobine -> azoxystrobin, captane -> captan
        out.append(re.sub(r"(?i)methyl$", "-methyl", b))
        out.append(re.sub(r"(?i)^(.*)e( \(.*\))$", r"\1\2", b))
    return list(dict.fromkeys(x for x in out if x))


def map_name(d: Dictionary, name: str) -> tuple[str, str]:
    for cand in candidates(name):
        r = resolve(d, cand)
        if r["substance_id"] != NR and not r["ambiguity_flag"]:
            return r["substance_id"], cand
    return NR, ""


def main() -> None:
    d = Dictionary.load(DATA)
    m = pd.read_excel(MASTER, sheet_name="Priorisation_finale")
    m = m.rename(columns={"Analyte standardisé": "analyte", "EDI P95": "p95", "Niveau Exposition A′–G′": "level_master",
                          "Source MC retenue": "mc_source", "Origine retenue": "origin",
                          "Contributeur #1 (TDS)": "top_food", "Contribution #1 (%)": "top_food_pct"})
    m = m[m["analyte"].notna()].copy()
    m["p95"] = pd.to_numeric(m["p95"], errors="coerce")
    sids = [map_name(d, a) for a in m["analyte"].astype(str)]
    m["substance_id"] = [s for s, _ in sids]
    m["matched_as"] = [c for _, c in sids]
    m["aggregate"] = [AGGREGATES.get(key(a).replace("deendosulfane", "d'endosulfane"), "") for a in m["analyte"]]

    # human decisions: identity / scope of the analytes (7 Oct.) and review of the automatic mappings (8 Oct.)
    m["scope"], m["identity_note"] = "in_scope", ""
    if F_ID_VAL.exists():
        idv = {key(r.analyte): r for r in pd.read_csv(F_ID_VAL, encoding="utf-8-sig", keep_default_na=False,
                                                      dtype=str).itertuples()}
        for i in m.index:
            r = idv.get(key(m.at[i, "analyte"]))
            if r is not None:
                m.at[i, "identity_note"] = f"{r.comment} ({r.validated_by} {r.validated_at})".strip()
                if r.out_of_scope == "oui":
                    m.at[i, "scope"] = "out_of_scope"
                    m.at[i, "substance_id"], m.at[i, "matched_as"] = NR, "out_of_scope_by_human"
    m["mapping_validation"], m["mapping_note"], m["mapping_validated_by"] = "non validé", "", ""
    n_val_unmatched = 0
    if F_MAP_VAL.exists():
        val = pd.read_csv(F_MAP_VAL, encoding="utf-8-sig", keep_default_na=False, dtype=str)
        vk = {(ws(a), s): r for a, s, r in zip(val["analyte"], val["substance_id"], val.itertuples())}
        n_val_unmatched = len(set(vk) - {(ws(str(a)), s) for a, s in zip(m["analyte"], m["substance_id"])})
        for i in m.index:
            r = vk.get((ws(str(m.at[i, "analyte"])), m.at[i, "substance_id"]))
            if r is None:
                continue
            m.at[i, "mapping_validation"], m.at[i, "mapping_note"] = r.decision, r.comment
            m.at[i, "mapping_validated_by"] = f"{r.validated_by} {r.validated_at}".strip()
            if r.decision in ("a_corriger", "non"):
                m.at[i, "matched_as"] = f"rejected_by_human (was {m.at[i, 'substance_id']})"
                m.at[i, "substance_id"] = NR
    new_map = (m["substance_id"] != NR) & (m["mapping_validation"] == "non validé") & (m["identity_note"] != "")
    m.loc[new_map, "mapping_validation"] = "a_confirmer"
    m.loc[new_map, "mapping_note"] = "identité de l’analyte confirmée (7 oct.), correspondance par nom anglais (master_names_en.yaml) à confirmer"
    m["canonical_name"] = [d.subs.loc[s, "canonical_name"] if s != NR else NR for s in m["substance_id"]]

    # 2. thresholds and levels of the file
    th_file = sextiles(m["p95"])
    m["level_recomputed"] = [exposure_level(p) for p in m["p95"]]
    agree = float((m["level_recomputed"] == m["level_master"]).mean())

    unm = m[m["substance_id"] == NR].copy()
    unm["reason"] = np.where(unm["scope"] == "out_of_scope", "hors périmètre (validation humaine)",
                     np.where(unm["matched_as"].astype(str).str.startswith("rejected_by_human"),
                              "correspondance rejetée (agrégat de deux substances)",
                              "absent du dictionnaire T3 (substance non nommée dans le corpus)"))
    unm[["analyte", "Analyte original retenu", "p95", "level_master", "mc_source", "origin", "reason",
         "identity_note"]].to_csv(DATA / "master_unmapped_analytes.csv", index=False, encoding="utf-8-sig")
    keep = ["analyte", "Analyte original retenu", "substance_id", "canonical_name", "matched_as", "aggregate", "scope",
            "identity_note", "mapping_validation", "mapping_note", "mapping_validated_by", "p95", "level_master",
            "level_recomputed", "mc_source", "origin", "top_food", "top_food_pct"]
    m[keep].to_csv(DATA / "exposure_p95_canada.csv", index=False, encoding="utf-8-sig")

    # 3. final exposure: Canada first (substance-specific row before aggregate, then max P95), US as second source
    ca = m[m["substance_id"] != NR].assign(_agg=lambda x: x["aggregate"] != "")
    ca = ca.sort_values(["_agg", "p95"], ascending=[True, False]).drop_duplicates("substance_id")
    n_collapsed = int((m["substance_id"] != NR).sum() - len(ca))
    us = pd.read_csv(DATA / "exposure_p95.csv", encoding="utf-8-sig")
    hz = pd.read_csv(DATA / "hazard_identification.csv", encoding="utf-8-sig")[["substance_id", "canonical_name", "status"]]
    fin = hz.merge(ca[["substance_id", "analyte", "aggregate", "mapping_validation", "mapping_note", "p95", "top_food"]].rename(
        columns={"analyte": "ca_analyte", "p95": "p95_canada", "aggregate": "ca_aggregate",
                 "mapping_validation": "ca_mapping_validation", "mapping_note": "ca_mapping_note"}),
        on="substance_id", how="left")
    fin = fin.merge(us[["substance_id", "edi_p95_ug_kg_bw_d", "essential_nutrient"]].rename(columns={"edi_p95_ug_kg_bw_d": "p95_us_lb"}),
                    on="substance_id", how="left")
    fin["exposure_source"] = np.where(fin["p95_canada"].notna(), "canada_master_file",
                                      np.where(fin["p95_us_lb"].notna(), "us_nhanes_x_fda_tds_lb", "none"))
    fin["edi_p95_ug_kg_bw_d"] = fin["p95_canada"].where(fin["p95_canada"].notna(), fin["p95_us_lb"])
    fin["exposure_level"] = [exposure_level(p) if s != "none" else NR for p, s in zip(fin["edi_p95_ug_kg_bw_d"], fin["exposure_source"])]
    fin = fin.rename(columns={"status": "t5_status"})
    fin.to_csv(DATA / "exposure_final.csv", index=False, encoding="utf-8-sig")

    both = fin.dropna(subset=["p95_canada", "p95_us_lb"])
    rho = spearmanr(both["p95_canada"], both["p95_us_lb"]).statistic if len(both) > 2 else None
    ret = fin[fin["t5_status"] == "retained"]
    rep = {
        "master_file": MASTER.name, "master_rows": len(m),
        "positive_p95": int((m["p95"] > 0).sum()), "zero_p95": int((m["p95"] == 0).sum()),
        "rows_mapped": int((m["substance_id"] != NR).sum()), "rows_unmapped": len(unm),
        "unmapped_by_reason": unm["reason"].value_counts().to_dict(),
        "distinct_substances_mapped": len(ca), "rows_collapsed_on_same_substance": n_collapsed,
        "aggregate_rows_used": ca.loc[ca["_agg"], "analyte"].tolist(),
        "mapping_validation": m["mapping_validation"].value_counts().to_dict(),
        "rows_rejected_by_human": m.loc[m["matched_as"].astype(str).str.startswith("rejected_by_human"), "analyte"].tolist(),
        "validation_rows_not_matched": n_val_unmatched,
        "sextiles_recomputed_from_file": th_file, "sextiles_document": SEXTILES,
        "file_levels_reproduced_with_document_thresholds": round(agree, 4),
        "substances_with_canada_and_us": len(both),
        "spearman_canada_vs_us_p95": None if rho is None else round(float(rho), 3),
        "retained_by_exposure_source": ret["exposure_source"].value_counts().to_dict(),
        "retained_exposure_level": ret["exposure_level"].value_counts().sort_index().to_dict(),
    }
    (REPORTS / "t7_master_canada_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
