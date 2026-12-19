"""Read a returned human validation workbook (complete or partial) back into the pipeline files.

  python read_validation_workbook.py <Validation_*.xlsx>

Severite_T6 (any sheet whose name starts with "severite")
                           -> data/severity_validation_queue.csv (decision, validated_category, validator_source...)
Correspondance_analytes_T7 -> data/master_identity_validation.csv (identity confirmed, out of scope, comment)
Correspondances_auto_T7    -> data/master_mapping_validation.csv (decision on each automatic analyte -> substance mapping)
Confiance_T8               -> data/confidence_assessment.csv (Reliability, Relevance, Consistency validated)
T4 / T3 review sheets      -> reports/human_checks_<sheet>.csv (sheet names may carry a suffix, e.g. "_validé")
Then rerun t6_severity.py, t7_master_canada.py and t8_priority.py, or score_human_checks.py for the T3/T4 sheets.
"""
from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

import pandas as pd

from paths_v2 import DATA, REPORTS
from speciation import SPECIES_OF

SEV_DECISION = {"accepted": "accepted", "accepte": "accepted", "corrected": "corrected", "corrige": "corrected",
                "unresolved": "unresolved", "non resolu": "unresolved"}
SEV_COLS = ["decision", "validated_category", "validated_by", "validated_at", "validator_comment", "validator_source"]


def ascii_low(v: str) -> str:
    return " ".join(unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode().lower().split())


def mapping_decision(v: str) -> str:
    v = ascii_low(v)
    return "oui" if v == "oui" else "non" if v == "non" else "a_corriger" if v.startswith("a corriger") \
        else "precision" if v.startswith("preci") else v


def save_severity(sev: pd.DataFrame) -> dict:
    sev = sev.rename(columns={c: c.strip() for c in sev.columns}).rename(columns={"": "proposed_category", "Source": "validator_source"})
    sev = sev[sev["decision"].str.strip() != ""].copy()
    sev["decision"] = sev["decision"].map(lambda v: SEV_DECISION.get(ascii_low(v), ascii_low(v)))
    sev["validated_category"] = sev["validated_category"].str.strip().replace({"": "none"})
    sev["validated_at"] = sev["validated_at"].str[:10]
    sev.loc[sev["decision"] == "unresolved", "validated_category"] = "unresolved"
    for c in SEV_COLS:
        if c not in sev:
            sev[c] = ""
        sev[c] = sev[c].astype(str).str.strip()
    q = pd.read_csv(DATA / "severity_validation_queue.csv", encoding="utf-8-sig", keep_default_na=False, dtype=str)
    for c in SEV_COLS:
        if c not in q:
            q[c] = ""
    transferred = {}
    in_queue = set(q["substance_id"])
    for i in sev.index:
        sid = sev.at[i, "substance_id"]
        if sid not in in_queue and SPECIES_OF.get(sid) in in_queue:
            transferred[sid] = SPECIES_OF[sid]
            sev.at[i, "validator_comment"] += f" [décision transférée de {sev.at[i, 'canonical_name']} à l’espèce évaluée, règle de spéciation]"
            sev.at[i, "substance_id"] = SPECIES_OF[sid]
    upd = sev.drop_duplicates("substance_id", keep="last").set_index("substance_id")
    lost = sorted(set(upd.index) - in_queue)
    if lost:
        print("WARNING decisions on substances no longer in the queue:", dict(zip(lost, upd.loc[lost, "canonical_name"])))
    hit = q["substance_id"].isin(upd.index)
    for c in SEV_COLS:
        q.loc[hit, c] = q.loc[hit, "substance_id"].map(upd[c])
    q.to_csv(DATA / "severity_validation_queue.csv", index=False, encoding="utf-8-sig")
    return {"decisions": int(hit.sum()), "by_decision": upd["decision"].value_counts().to_dict(),
            "transferred_to_species": transferred, "not_in_queue": lost}


def save_identity(x: pd.DataFrame) -> dict:
    """Correspondance_analytes_T7: substance_validee read as 'identifiable substance' (oui/non) or as a name."""
    x = x[(x["substance_validee"].str.strip() != "") | (x["hors_perimetre"].str.strip() != "")]
    sv = x["substance_validee"].str.strip()
    out = pd.DataFrame({
        "analyte": x["analyte"],
        "identity_confirmed": sv.map(lambda v: ascii_low(v) if ascii_low(v) in ("oui", "non") else "oui"),
        "substance_name": sv.where(~sv.map(ascii_low).isin(["oui", "non"]), ""),
        "out_of_scope": x["hors_perimetre"].map(ascii_low),
        "comment": x["commentaire"].str.strip(), "validated_by": x["validated_by"].str.strip(),
        "validated_at": x["validated_at"].str[:10]})
    out.to_csv(DATA / "master_identity_validation.csv", index=False, encoding="utf-8-sig")
    return {"rows": len(out), "out_of_scope": int((out["out_of_scope"] == "oui").sum()),
            "names_given": int((out["substance_name"] != "").sum())}


def save_mapping_validation(x: pd.DataFrame) -> dict:
    x = x[x["correct"].str.strip() != ""]
    out = pd.DataFrame({
        "analyte": x["analyte"], "substance_id": x["substance_id"], "p95": x["p95"],
        "decision": x["correct"].map(mapping_decision), "decision_raw": x["correct"].str.strip(),
        "comment": x["commentaire"].str.strip(), "validated_by": x["validated_by"].str.strip(),
        "validated_at": x["validated_at"].str[:10]})
    f = DATA / "master_mapping_validation.csv"
    if f.exists():
        prev = pd.read_csv(f, encoding="utf-8-sig", keep_default_na=False, dtype=str)
        new_keys = set(zip(out["analyte"], out["substance_id"]))
        out = pd.concat([prev[[k not in new_keys for k in zip(prev["analyte"], prev["substance_id"])]], out])
    out.to_csv(f, index=False, encoding="utf-8-sig")
    return out["decision"].value_counts().to_dict()


def save_confidence(x: pd.DataFrame) -> dict:
    """Confiance_T8: 'accepté' takes the three proposed levels, 'corrigé' the levels typed by the validator."""
    x = x[x["decision"].str.strip() != ""].copy()
    dims = ["reliability", "relevance", "consistency"]
    acc = x["decision"].map(ascii_low).str.startswith("accept")
    for c in dims:
        x[c] = x[c].str.strip().where(~acc | (x[c].str.strip() != ""), x[f"{c}_proposé"])
    bad = x[x[dims].apply(lambda r: any(v not in ("Low", "Moderate", "High", "Indeterminate") for v in r), axis=1)]
    if len(bad):
        print("WARNING incomplete corrected rows (kept Indeterminate):", bad["canonical_name"].tolist())
    out = x[["substance_id"] + dims].assign(
        assessed_by=x["assessed_by"].str.strip(), assessed_at=x["assessed_at"].str[:10],
        comment=x["comment"].str.strip(), decision=x["decision"].map(ascii_low))
    out.to_csv(DATA / "confidence_assessment.csv", index=False, encoding="utf-8-sig")
    return {"rows": len(out), "by_decision": out["decision"].value_counts().to_dict()}


def main(path: Path) -> None:
    sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False)
    done = {}
    for name, df in sheets.items():
        low = ascii_low(name)
        if low.startswith("severite"):
            done["severity"] = save_severity(df)
        elif low.startswith("correspondance_analytes"):
            done["analyte_identity"] = save_identity(df)
        elif low.startswith("correspondances_auto"):
            done["auto_mapping_decisions"] = save_mapping_validation(df)
        elif low.startswith("confiance"):
            done["confidence"] = save_confidence(df)
        else:
            base = next((b for b in ("Extraction_tableaux_T4", "Extraction_texte_LLM_T4", "Mentions_substances_T3",
                                     "A_aleatoire_50", "B_aliments_LMR_20") if low.startswith(b.lower())), None)
            base = {"A_aleatoire_50": "T4_tables_v11_A", "B_aliments_LMR_20": "T4_tables_v11_B"}.get(base, base)
            if base:
                df.to_csv(REPORTS / f"human_checks_{base}.csv", index=False, encoding="utf-8-sig")
                done[base] = len(df)
    print(done)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
