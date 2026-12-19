"""T5 — Hazard identification and knowledge gaps (§6 of the integrated methodology).

For every canonical substance of the T3 dictionary, three gates (§6):
  G1 food link        "Est-elle associée à un aliment ou à un matériau au contact des aliments ?"
  G2 adverse effect   "Des effets néfastes sur la santé ont-ils été documentés ?"
  G3 characterization "Existe-t-il des données permettant sa caractérisation ?"
                      = a hazard value (TRV or POD) AND an occurrence/exposure value.

Each gate lists the sources that open it, so the decision can be audited:
  records   validated T4 evidence records (data/evidence_records.parquet), with their record_ids
  tds       FDA TDS 2018–2022: analyte detected in at least one food sample
  chemi     Chemi database (food-chemical inventory, TRV/POD, critical effect, IARC) — secondary source
  anses_2020  severity category published by Anses (2020) Annexe 3.f, from anses_rules.yaml (G2 only)
  corpus    the substance is named in the same passage as a food term in >= 2 documents (G1 only)

Status:
  retained          the three gates are open
  not_food_related  G1 closed and the corpus passages that name the substance mention only non-food
                    matrices (urine, soil, water bodies, air...) in >= 3 passages and never a food
  assessed_as_species  parent element prioritised through one species (speciation_rules.yaml, e.g. arsenic ->
                    inorganic arsenic); the species inherits its hazard evidence. Not prioritised on its own.
  knowledge_gap     any other case; the closed gates are listed. Never read as "low risk" (rule D3).
"""
from __future__ import annotations

import json
from collections import defaultdict

import pandas as pd
import pyarrow.parquet as pq
import yaml

from evidence_sources import chemi_by_sid, tds_analyte_map
from food_lexicon import FOOD_INDEX, NON_FOOD_KEYS, find_terms
from paths_v2 import CODE, DATA, REPORTS
from schema_def import NR, POD_VARIABLES, QUALITATIVE_VARIABLES, TRV_VARIABLES
from speciation import SPECIES_OF, hazard_sids
from substance_matcher import Dictionary, tokenize

FOOD_VARS = {"concentration", "occurrence_rate", "EDI", "consumption", "MRL", "ML"}
EXPOSURE_VARS = {"concentration", "occurrence_rate", "EDI"}
HAZARD_VARS = TRV_VARIABLES | POD_VARIABLES
CHEMI_FOOD_LEVEL2 = {"Residues", "Contaminants", "Natural Toxins"}
IARC_EFFECT = {"1", "2A", "2B"}
MAX_CTX = 300            # passages examined per substance for the corpus co-occurrence indicator
MAX_IDS = 20             # record_ids kept per gate (the full list is in the records file)


def _ids(df: pd.DataFrame) -> str:
    ids = df["record_id"].tolist()
    return "|".join(ids[:MAX_IDS]) + (f"|...(+{len(ids) - MAX_IDS})" if len(ids) > MAX_IDS else "")


def corpus_cooccurrence() -> pd.DataFrame:
    """Per substance: documents whose passage names a food term; passages naming only non-food matrices."""
    m = pq.read_table(DATA / "substance_mentions.parquet", columns=["doc_id", "substance_id", "context", "zone", "accepted"],
                      filters=[("zone", "=", "main"), ("accepted", "=", True)]).to_pandas()
    m = m.drop_duplicates(["doc_id", "substance_id", "context"])
    m = m.sample(frac=1, random_state=0).groupby("substance_id").head(MAX_CTX)
    food_docs, nonfood_only, n_ctx = defaultdict(set), defaultdict(int), defaultdict(int)
    for r in m.itertuples(index=False):
        n_ctx[r.substance_id] += 1
        if find_terms(r.context, FOOD_INDEX):
            food_docs[r.substance_id].add(r.doc_id)
        else:
            folded = [t[3] for t in tokenize(r.context)]
            if any(tuple(folded[i:i + len(k)]) == k for k in NON_FOOD_KEYS for i in range(len(folded) - len(k) + 1)):
                nonfood_only[r.substance_id] += 1
    sids = set(n_ctx)
    return pd.DataFrame({"substance_id": sorted(sids)}).assign(
        corpus_passages_examined=lambda x: x.substance_id.map(n_ctx),
        corpus_docs_food_passage=lambda x: x.substance_id.map(lambda s: len(food_docs[s])),
        corpus_passages_nonfood_only=lambda x: x.substance_id.map(lambda s: nonfood_only[s]))


def main() -> None:
    d = Dictionary.load(DATA)
    subs = pd.read_csv(DATA / "substances.csv", encoding="utf-8-sig")
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    ev = ev[(ev["validation_status"] == "valid") & (ev["chemical_canonical"] != NR)]
    name_to_sid = dict(zip(subs["canonical_name"], subs["substance_id"]))
    ev = ev.assign(substance_id=ev["chemical_canonical"].map(name_to_sid))
    num = pd.to_numeric(ev["value_harmonized"], errors="coerce")
    ev = ev.assign(has_value=num.notna() & (num > 0))

    chemi = chemi_by_sid().set_index("substance_id")
    tds = pq.read_table(DATA / "tds_samples.parquet", columns=["analyte", "detected", "tds_food_no"]).to_pandas()
    amap = tds_analyte_map(d, tds["analyte"].unique())
    tds = tds.merge(amap[["analyte", "substance_id"]], on="analyte")
    tds = tds[tds["substance_id"] != NR]
    tds_stats = tds.groupby("substance_id").agg(tds_samples=("detected", "size"), tds_detected=("detected", "sum"),
                                                tds_foods_detected=("tds_food_no", lambda s: s[tds.loc[s.index, "detected"]].nunique()))
    docs = pd.read_csv(DATA / "doc_substances.csv", encoding="utf-8-sig")
    n_docs = docs[docs["tagged"] & (docs["n_main"] > 0)].groupby("substance_id")["doc_id"].nunique()
    co = corpus_cooccurrence().set_index("substance_id")
    rules = yaml.safe_load((CODE / "anses_rules.yaml").read_text(encoding="utf-8"))
    anses_pub = {sid: p for p in rules["published"] for sid in p["substance_ids"]}

    sid_name = dict(zip(subs["substance_id"], subs["canonical_name"]))
    rows = []
    for s in subs.itertuples(index=False):
        sid = s.substance_id
        r = ev[ev["substance_id"] == sid]
        c = chemi.loc[sid] if sid in chemi.index else None
        t = tds_stats.loc[sid] if sid in tds_stats.index else None
        cc = co.loc[sid] if sid in co.index else None
        # G1 food link
        r_food = r[r["variable"].isin(FOOD_VARS) & ((r["food_category"] != NR) | r["variable"].isin({"EDI", "MRL", "ML"}))]
        g1 = []
        if len(r_food):
            g1.append(f"records:{len(r_food)}")
        if t is not None and t["tds_detected"] > 0:
            g1.append(f"tds:detected {int(t['tds_detected'])}/{int(t['tds_samples'])} samples")
        if c is not None and c["level2"] in CHEMI_FOOD_LEVEL2:
            g1.append(f"chemi:{c['level2']}/{c['level3']}")
        if cc is not None and cc["corpus_docs_food_passage"] >= 2:
            g1.append(f"corpus:{int(cc['corpus_docs_food_passage'])} docs")
        # G2 adverse effect and hazard value; a species also counts the hazard evidence of its parent element
        g2, haz, r_eff, r_haz = [], [], [], []
        for hsid in hazard_sids(sid):
            via = "" if hsid == sid else f"via {sid_name[hsid]} "
            rh = ev[ev["substance_id"] == hsid]
            ch = chemi.loc[hsid] if hsid in chemi.index else None
            re_, rz = rh[rh["variable"].isin(HAZARD_VARS | QUALITATIVE_VARIABLES)], rh[rh["variable"].isin(HAZARD_VARS) & rh["has_value"]]
            r_eff.append(re_)
            r_haz.append(rz)
            if len(re_):
                g2.append(f"{via}records:{len(re_)}")
            if ch is not None and isinstance(ch["critical_effect"], str) and ch["critical_effect"].strip():
                g2.append(f"{via}chemi:critical_effect")
            if ch is not None and ch["iarc_from_chemi"] in IARC_EFFECT:
                g2.append(f"{via}chemi:IARC {ch['iarc_from_chemi']}")
            if hsid in anses_pub:
                g2.append(f"{via}anses_2020:Annexe 3.f p.{anses_pub[hsid]['page']} category {anses_pub[hsid]['category']}")
            if len(rz):
                haz.append(f"{via}records:{len(rz)}")
            if ch is not None and ((ch["tdi_rfd_adi"] or 0) > 0 or (ch["pod"] or 0) > 0):
                haz.append(f"{via}chemi:" + "+".join(x for x, v in (("TDI/RfD/ADI", ch["tdi_rfd_adi"]), ("POD", ch["pod"]))
                                                     if pd.notna(v) and v > 0))
        r_eff, r_haz = pd.concat(r_eff), pd.concat(r_haz)
        # G3 characterization = hazard value AND exposure value
        r_exp = r[r["variable"].isin(EXPOSURE_VARS) & r["has_value"] & ((r["food_category"] != NR) | (r["variable"] == "EDI"))]
        exp = []
        if len(r_exp):
            exp.append(f"records:{len(r_exp)}")
        if t is not None and t["tds_detected"] > 0:
            exp.append("tds:detected")
        g3 = bool(haz and exp)
        missing = [n for n, ok in (("food_link", g1), ("adverse_effect", g2), ("hazard_value", haz), ("exposure_value", exp)) if not ok]
        if sid in SPECIES_OF:
            status = "assessed_as_species"
        elif g1 and g2 and g3:
            status = "retained"
        elif not g1 and cc is not None and cc["corpus_docs_food_passage"] == 0 and cc["corpus_passages_nonfood_only"] >= 3:
            status = "not_food_related"
        else:
            status = "knowledge_gap"
        rows.append({
            "substance_id": sid, "canonical_name": s.canonical_name, "family": s.family, "kind": s.kind, "cas": s.cas,
            "n_docs_main": int(n_docs.get(sid, 0)), "n_valid_records": len(r),
            "gate_food_link": bool(g1), "gate_adverse_effect": bool(g2), "gate_characterization": g3,
            "status": status, "missing": "|".join(missing) if status not in ("retained", "assessed_as_species") else "",
            "assessed_as": sid_name[SPECIES_OF[sid]] if sid in SPECIES_OF else "",
            "food_link_sources": "; ".join(g1), "adverse_effect_sources": "; ".join(g2),
            "hazard_value_sources": "; ".join(haz), "exposure_value_sources": "; ".join(exp),
            "food_link_record_ids": _ids(r_food), "adverse_effect_record_ids": _ids(r_eff),
            "hazard_value_record_ids": _ids(r_haz), "exposure_value_record_ids": _ids(r_exp),
            "corpus_docs_food_passage": int(cc["corpus_docs_food_passage"]) if cc is not None else 0,
            "corpus_passages_nonfood_only": int(cc["corpus_passages_nonfood_only"]) if cc is not None else 0,
            "secondary_only": bool(g1 and g2 and g3) and not (len(r_food) and len(r_eff) and len(r_haz) and len(r_exp)),
        })
    out = pd.DataFrame(rows)
    out.to_csv(DATA / "hazard_identification.csv", index=False, encoding="utf-8-sig")
    in_corpus = out[out["n_docs_main"] > 0]
    rep = {
        "n_substances": len(out), "status": out["status"].value_counts().to_dict(),
        "status_substances_named_in_corpus": in_corpus["status"].value_counts().to_dict(),
        "gates_open": {g: int(out[g].sum()) for g in ("gate_food_link", "gate_adverse_effect", "gate_characterization")},
        "retained_with_all_four_parts_from_records": int((out["status"].eq("retained") & ~out["secondary_only"]).sum()),
        "missing_parts_among_knowledge_gap": pd.Series(
            [m for x in out.loc[out["status"] == "knowledge_gap", "missing"] for m in x.split("|") if m]).value_counts().to_dict(),
        "tds_analytes": int(amap.shape[0]), "tds_analytes_resolved": int((amap["substance_id"] != NR).sum()),
    }
    (REPORTS / "t5_hazard_identification_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
