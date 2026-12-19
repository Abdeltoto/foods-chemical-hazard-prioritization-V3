"""Diagnostic split of the T8 confidence proposal into severity and exposure.

The proposal in t8_confidence.py keeps one level per dimension. Reliability is already the
weaker of two bases, but relevance and consistency are scored on the exposure column only.
This script writes the six cells of the framework without changing confidence_proposed.csv.

Severity relevance and severity consistency use only fields already traced by T6/T7.
A single toxicological line cannot show concordance, so consistency stays Indeterminate.
Agreement of the Anses tree across texts is not treated as High: it is Moderate, and the
biological concordance of the critical effects remains an expert judgment.
"""
from __future__ import annotations

import json

import pandas as pd

from evidence_sources import chemi_by_sid
from ordinal_grid import exposure_level
from paths_v2 import DATA, REPORTS
from schema_def import QUALITATIVE_VARIABLES
from speciation import hazard_sids
from t6_severity import apply_tree
from t8_confidence import ca_reservation, consistency, exposure_basis, relevance, severity_basis, weaker

OUT = DATA / "confidence_axes.csv"


def _trv(chemi: pd.DataFrame, sid: str) -> list[str]:
    if sid not in chemi.index:
        return []
    c = chemi.loc[sid]
    bits = []
    if pd.notna(c.tdi_rfd_adi):
        bits.append("TDI/RfD/ADI")
    if pd.notna(c.pod):
        bits.append("POD")
    return bits


def severity_relevance(r, chemi: pd.DataFrame) -> tuple[str, str]:
    form = ca_reservation(r)
    bits: list[str] = []
    for sid in hazard_sids(r.substance_id):
        bits = _trv(chemi, sid) or bits
    has_trv = bool(bits)
    chemi_line = "chemi:critical_effect" in r.evidence_source or r.evidence_source.startswith("chemi")
    if r.rule_id == "P1":
        level, why = "High", "catégorie Anses publiée pour un danger chimique alimentaire"
    elif has_trv and chemi_line:
        level, why = "High", "effet critique à la base d'une VTR orale (" + "+".join(bits) + ")"
    elif chemi_line:
        level, why = "Indeterminate", "effet critique sans VTR orale structurée : voie et pertinence humaine non établies"
    else:
        level, why = "Indeterminate", "pas de ligne toxicologique structurée pour la voie, la forme et la pertinence humaine"
    if form and level == "High":
        return "Moderate", why + " ; forme chimique non propre à la substance (" + form + ")"
    if form:
        return level, why + " ; " + form
    return level, why


def toxicology_texts(r, chemi: pd.DataFrame, ev: pd.DataFrame) -> list[tuple[str, str]]:
    """Effect texts only. A published Anses sentence states a category; it is not an effect text."""
    texts: list[tuple[str, str]] = []
    for sid in hazard_sids(r.substance_id):
        if sid not in chemi.index:
            continue
        effect = chemi.loc[sid].critical_effect
        if isinstance(effect, str) and effect.strip():
            via = "" if sid == r.substance_id else "via parent "
            texts.append((f"Chemi {via}".strip(), effect))
    recs = ev[ev["substance_id"].isin(hazard_sids(r.substance_id))]
    for doc, g in recs.groupby("doc_id"):
        blob = " | ".join(x for x in g["effect_raw"].dropna().astype(str) if x.strip() and x != "NR")
        if blob:
            texts.append((f"T4 {doc}", blob))
    return texts


def severity_consistency(r, texts: list[tuple[str, str]]) -> tuple[str, str, int]:
    """Compare conclusions the pipeline can actually read. NR is not an agreement."""
    conclusions: list[tuple[str, str]] = []
    letters = list("ABCDEFG")
    if r.rule_id == "P1" and r.severity_category in letters:
        conclusions.append(("Anses publié", r.severity_category))
    elif r.proposed_category in letters and r.severity_category in letters and r.proposed_category != r.severity_category:
        conclusions.append(("règle automatique", r.proposed_category))
        conclusions.append(("catégorie retenue", r.severity_category))
    unread = []
    for label, text in texts:
        cat, rid, _ = apply_tree(text, r.family, str(r.accumulates) == "True")
        if cat == "NR":
            unread.append(f"{label} {rid}")
        else:
            conclusions.append((label, cat))
    n_src = len(texts) + (1 if r.rule_id == "P1" else 0)
    detail = ", ".join(f"{label} {cat}" for label, cat in conclusions)
    if unread:
        detail = (detail + " ; " if detail else "") + "texte non lu par l'arbre : " + ", ".join(unread)
    categories = sorted({cat for _, cat in conclusions})
    if len(conclusions) < 2:
        return "Indeterminate", f"moins de deux conclusions lisibles : concordance non évaluable | {detail}", n_src
    if len(categories) == 1:
        return ("Moderate",
                f"{len(conclusions)} conclusions en catégorie {categories[0]} ; concordance biologique non jugée | {detail}",
                n_src)
    return "Low", f"conclusions discordantes ({', '.join(categories)}) | {detail}", n_src


def build() -> pd.DataFrame:
    pri = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig", dtype=str).fillna("")
    cls = pri[pri["priority_class"] != "non priorisable"]
    sev = pd.read_csv(DATA / "severity.csv", encoding="utf-8-sig", dtype=str).fillna("")
    exp = pd.read_csv(DATA / "exposure_final.csv", encoding="utf-8-sig", dtype=str).fillna("")
    chemi = chemi_by_sid().set_index("substance_id")
    subs = pd.read_csv(DATA / "substances.csv", encoding="utf-8-sig", dtype=str).fillna("")
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    ev = ev[(ev["validation_status"] == "valid") & ev["variable"].isin(QUALITATIVE_VARIABLES)].copy()
    name_to_sid = dict(zip(subs["canonical_name"], subs["substance_id"]))
    ev["substance_id"] = ev["chemical_canonical"].map(name_to_sid)
    pub = pd.read_csv(DATA / "exposure_p95_published.csv", encoding="utf-8-sig")
    pub_max = pub.groupby("chemical_canonical")["value_harmonized"].max()
    df = cls.merge(sev[["substance_id", "rule_id", "evidence_source", "evidence_text", "accumulates"]], on="substance_id")
    df = df.merge(exp[["substance_id", "ca_aggregate"]], on="substance_id", how="left").fillna("")
    rows = []
    for r in df.itertuples(index=False):
        sb, sb_why = severity_basis(r)
        eb, eb_why = exposure_basis(r)
        rlv, rlv_why = relevance(r)
        levels = {"Canada": exposure_level(pd.to_numeric(r.p95_canada, errors="coerce")),
                  "US": exposure_level(pd.to_numeric(r.p95_us_lb, errors="coerce"))}
        if r.canonical_name in pub_max.index:
            levels["publié"] = exposure_level(float(pub_max[r.canonical_name]))
        con, con_why = consistency(levels)
        rel_s_level, rel_s_why = severity_relevance(r, chemi)
        texts = toxicology_texts(r, chemi, ev)
        con_s, con_s_why, n_tox = severity_consistency(r, texts)
        rows.append({
            "substance_id": r.substance_id, "canonical_name": r.canonical_name, "family": r.family,
            "severity_category": r.severity_category, "exposure_level": r.exposure_level,
            "priority_abbr": r.priority_abbr, "confidence_proposed": r.confidence_proposed,
            "reliability_severity": sb, "reliability_severity_reason": sb_why,
            "reliability_exposure": eb, "reliability_exposure_reason": eb_why,
            "reliability": weaker(sb, eb),
            "relevance_severity": rel_s_level, "relevance_severity_reason": rel_s_why,
            "relevance_exposure": rlv, "relevance_exposure_reason": rlv_why,
            "consistency_severity": con_s, "consistency_severity_reason": con_s_why,
            "consistency_exposure": con, "consistency_exposure_reason": con_why,
            "n_toxicology_lines": n_tox,
        })
    return pd.DataFrame(rows)


def main() -> None:
    out = build()
    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    summary = {
        "n": int(len(out)),
        "counts": {c: out[c].value_counts().to_dict() for c in [
            "reliability_severity", "reliability_exposure", "reliability",
            "relevance_severity", "relevance_exposure",
            "consistency_severity", "consistency_exposure", "confidence_proposed"]},
        "n_toxicology_lines": {str(k): int(v) for k, v in out["n_toxicology_lines"].value_counts().sort_index().items()},
        "by_priority": pd.crosstab(out["priority_abbr"], out["confidence_proposed"]).to_dict(),
    }
    (REPORTS / "t8_confidence_axes.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT.name, len(out))
    for c, d in summary["counts"].items():
        print(c, d)
    print("lines", summary["n_toxicology_lines"])


if __name__ == "__main__":
    main()
