"""T6 — Severity: ANSES scale A–G proposed by coded rules, used as such after human validation (§7, no numeric score).

Rules and sources: anses_rules.yaml (versioned). For each substance:
  1. P1  category published by Anses (2020) Annexe 3.f, with its verbatim quote and page;
  2. otherwise the Anses decision tree applied to the critical-effect text, i.e. the effect behind the TRV/POD:
     Chemi `critical_effect` (+ `health_condition_cancer`) and the qualitative T4 records (`effect_raw`).
Each proposal keeps the rule that fired, the matched words and its evidence (Chemi row or record_ids).

Only a human-validated category (decision accepted/corrected) enters the 7×7 matrix (columns `validated_category`, `validated_by`, `validated_at`,
filled in data/severity_validation_queue.csv and merged back by this script). Substances that T5 did not retain
get no severity category: they are "not prioritizable" (rule D3), never 0 or Low.

Outputs: data/severity.csv, data/severity_validation_queue.csv, reports/t6_severity_report.json
"""
from __future__ import annotations

import json
import re

import pandas as pd
import yaml

from evidence_sources import chemi_by_sid
from paths_v2 import CODE, DATA, REPORTS
from schema_def import NR, QUALITATIVE_VARIABLES
from speciation import hazard_sids
from substance_matcher import Dictionary, resolve

RULES = yaml.safe_load((CODE / "anses_rules.yaml").read_text(encoding="utf-8"))
PRED = {k: re.compile(v + r"\b" if not v.endswith("$") else v, re.I) for k, v in RULES["predicates"].items()}
NEG = re.compile(RULES["negation"], re.I)
QUEUE = DATA / "severity_validation_queue.csv"
HUMAN_COLS = ["decision", "validated_category", "validated_by", "validated_at", "validator_comment", "validator_source"]
CATEGORIES = list("ABCDEFG")


def accumulating_ids(d: Dictionary, subs: pd.DataFrame) -> dict[str, str]:
    """substance_id -> why it counts as accumulating (Stockholm POP, or accumulation stated by Anses)."""
    out = {}
    for name in RULES["accumulation"]["stockholm_pop"]:
        sid = resolve(d, name)["substance_id"]
        if sid != NR:
            out[sid] = f"Stockholm POP ({name})"
    for e in RULES["accumulation"]["stated_by_anses"]:
        sid = resolve(d, e["name"])["substance_id"]
        if sid != NR:
            out[sid] = f"accumulation stated by Anses 2020 p.{e['page']}"
    for s in subs.itertuples(index=False):
        if s.parent_id in out and s.substance_id not in out:
            out[s.substance_id] = out[s.parent_id] + " via parent group"
    return out


def apply_tree(text: str, family: str, accumulates: bool) -> tuple[str, str, str]:
    """(category, rule id, matched words) — first rule of the tree whose condition holds."""
    affirmed = NEG.sub(" ", text)
    hits = {k: rx.findall(text if k == "no_effect" else affirmed) for k, rx in PRED.items()}
    ns = {k: bool(v) for k, v in hits.items()}
    ns.update(family=family, accumulates=accumulates)
    for rule in RULES["tree"]:
        cond = "True" if rule["if"] == "otherwise" else rule["if"]
        if eval(cond, {"__builtins__": {}}, ns):  # expressions come from the versioned rules file only
            used = [k for k in PRED if k in cond and hits[k]]
            words = "; ".join(f"{k}: {', '.join(sorted({w if isinstance(w, str) else w[0] for w in hits[k]})[:6])}" for k in used)
            return rule["category"], rule["id"], words
    return NR, "X0", ""


def main() -> None:
    d = Dictionary.load(DATA)
    subs = pd.read_csv(DATA / "substances.csv", encoding="utf-8-sig")
    hz = pd.read_csv(DATA / "hazard_identification.csv", encoding="utf-8-sig")
    chemi = chemi_by_sid().set_index("substance_id")
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    ev = ev[(ev["validation_status"] == "valid") & ev["variable"].isin(QUALITATIVE_VARIABLES)]
    name_to_sid = dict(zip(subs["canonical_name"], subs["substance_id"]))
    ev = ev.assign(substance_id=ev["chemical_canonical"].map(name_to_sid))
    acc = accumulating_ids(d, subs)
    published = {sid: p for p in RULES["published"] for sid in p["substance_ids"]}
    sid_name = dict(zip(subs["substance_id"], subs["canonical_name"]))
    rows = []
    for h in hz.itertuples(index=False):
        sid = h.substance_id
        acc_why = acc.get(sid, "")
        base = {"substance_id": sid, "canonical_name": h.canonical_name, "family": h.family, "t5_status": h.status,
                "accumulates": bool(acc_why), "accumulation_basis": acc_why or "not demonstrated"}
        if sid in published:
            p = published[sid]
            rows.append({**base, "proposed_category": p["category"], "rule_id": "P1", "matched": "",
                         "evidence_source": f"Anses 2020 (doc Dfeb6bcf351) p.{p['page']}", "evidence_text": p["quote"],
                         "evidence_record_ids": "", "population_note": p.get("population_note", ""),
                         "context_not_used": "", "note": p.get("note", "")})
            continue
        texts, srcs, rec_ids, context = [], [], [], ""
        for hsid in hazard_sids(sid):
            via = "" if hsid == sid else f"via {sid_name[hsid]} "
            if hsid in chemi.index:
                c = chemi.loc[hsid]
                if isinstance(c["critical_effect"], str) and c["critical_effect"].strip():
                    texts.append(c["critical_effect"].strip())
                    srcs.append(f"{via}chemi:critical_effect")
                if isinstance(c["health_condition_cancer"], str) and c["health_condition_cancer"].strip():
                    context = (context + " | " if context else "") + \
                        f"{via}Chemi cancer note (not the TRV effect, not used by the rules): " + c["health_condition_cancer"].strip()[:400]
                if c["iarc_from_chemi"] != NR:
                    context = (context + " | " if context else "") + f"{via}IARC group {c['iarc_from_chemi']} (Chemi)"
            r = ev[ev["substance_id"] == hsid]
            if len(r):
                texts += r["effect_raw"].tolist()
                rec_ids += r["record_id"].tolist()
                srcs.append(f"{via}records:{len(r)}")
        text = " | ".join(texts)
        if not text:
            rows.append({**base, "proposed_category": NR, "rule_id": "X1", "matched": "",
                         "evidence_source": "", "evidence_text": "", "evidence_record_ids": "",
                         "population_note": "", "context_not_used": context, "note": "no critical-effect text available"})
            continue
        cat, rid, words = apply_tree(text, h.family, bool(acc_why))
        rows.append({**base, "proposed_category": cat, "rule_id": rid, "matched": words,
                     "evidence_source": "; ".join(srcs), "evidence_text": text[:1500],
                     "evidence_record_ids": "|".join(rec_ids[:20]), "population_note": "", "context_not_used": context,
                     "note": "accumulation: Anses default « absence d’accumulation démontrée »" if not acc_why and cat in ("C", "E") else ""})
    sev = pd.DataFrame(rows)

    # human validation: merge decisions already entered in the queue, then rewrite the queue
    if QUEUE.exists():
        q = pd.read_csv(QUEUE, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        q = q[["substance_id", "proposed_category", "rule_id"] + [c for c in HUMAN_COLS if c in q]]
        sev = sev.merge(q, on=["substance_id", "proposed_category", "rule_id"], how="left")
    for c in HUMAN_COLS:
        sev[c] = sev[c].fillna("") if c in sev else ""
    ok = sev["validated_category"].isin(CATEGORIES) & sev["decision"].isin(["accepted", "corrected"])
    unres = sev["decision"] == "unresolved"
    not_prio = {"assessed_as_species": "assessed_as_species"}
    sev["severity_category"] = [c if v and s == "retained" else NR for c, v, s in zip(sev["validated_category"], ok, sev["t5_status"])]
    sev["severity_status"] = ["validated" if v and s == "retained" else
                              "unresolved_by_human" if u and s == "retained" else
                              "pending_human_validation" if s == "retained" else not_prio.get(s, "not_prioritizable")
                              for v, u, s in zip(ok, unres, sev["t5_status"])]
    sev.to_csv(DATA / "severity.csv", index=False, encoding="utf-8-sig")
    queue_cols = ["substance_id", "canonical_name", "family", "t5_status", "proposed_category", "rule_id",
                  "matched", "accumulation_basis", "evidence_source", "evidence_text", "evidence_record_ids",
                  "population_note", "context_not_used", "note"] + HUMAN_COLS
    sev[sev["t5_status"] == "retained"][queue_cols].sort_values(["rule_id", "canonical_name"]).to_csv(QUEUE, index=False, encoding="utf-8-sig")

    # consistency check: the tree applied to Chemi text for substances that Anses classified itself
    check = []
    for sid, p in published.items():
        if sid in chemi.index and isinstance(chemi.loc[sid, "critical_effect"], str):
            cat, rid, words = apply_tree(chemi.loc[sid, "critical_effect"], d.subs.loc[sid, "family"], sid in acc)
            check.append({"substance": d.subs.loc[sid, "canonical_name"], "anses": p["category"], "tree": cat, "rule": rid,
                          "agree": cat == p["category"]})
    ret = sev[sev["t5_status"] == "retained"]
    rep = {
        "rules_version": RULES["version"], "n_substances": len(sev),
        "retained": len(ret),
        "retained_proposed_category": ret["proposed_category"].value_counts().to_dict(),
        "retained_rule": ret["rule_id"].value_counts().to_dict(),
        "all_proposed_category": sev["proposed_category"].value_counts().to_dict(),
        "accumulating_substances": int(sev["accumulates"].sum()),
        "validated": int(ok.sum()),
        "severity_status_retained": ret["severity_status"].value_counts().to_dict(),
        "validated_category_retained": ret.loc[ret["severity_status"] == "validated", "severity_category"].value_counts().sort_index().to_dict(),
        "corrected_by_human": ret.loc[ret["decision"] == "corrected", ["canonical_name", "proposed_category", "validated_category"]]
            .apply(lambda r: f"{r.canonical_name}: {r.proposed_category} -> {r.validated_category}", axis=1).tolist(),
        "unresolved_by_human": ret.loc[ret["severity_status"] == "unresolved_by_human", "canonical_name"].tolist(),
        "anses_published_vs_tree_on_chemi_text": check,
        "note": "catégories ANSES A–G utilisées directement (méthodologie §7, grille 7×7), sans score numérique",
    }
    (REPORTS / "t6_severity_report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
