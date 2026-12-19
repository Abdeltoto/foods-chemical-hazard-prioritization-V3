"""Revised supplementary tables S2–S8 for the resubmission of Foods-4763513.

Starts from the deposited workbooks (Article1/_txt/supp) and edits them cell by cell with openpyxl, so that
formatting is kept and no calculation is redone. Changes:

  R1-C16  analyte names: characters lost when the Canadian master file was read with the wrong code page
          (U+FFFD replacement character, and "č" for "è") are restored; 'inf' strings in S3 are emptied and
          flagged; numeric columns stored as text are converted; IARC groups are written "Group 2B" everywhere
          (the former S2 label also mapped Chemi group 3 to "Group 2B", a display error only).
  R1-C4   S6: decisions of 18 Dec 2026 on the 27 pending correspondences (26 confirmed, 1 rejected).
  R1-C13  S6 readme: the four statuses that make up the 428 rows.
  R1-C14  S4: threshold legend moved from the data rows to the readme.
  R1-C18  S4: exposure_data_source column.
  R1-C12  S5: rule X1 defined in the decision tree and explained in the four retained rows.
  R1-C1   S3, S5, S7 readme: table-extraction and severity rule versions.
  R1-C6, R1-C10  S7: essential-nutrient stratum, main-ranking exposure level and class, revised confidence.
  new     S8: sensitivity analyses (from sensitivity_analyses.py).

Outputs: Article1/revision/supp_revised/Table_S*.xlsx and revision_log.csv
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SRC = ROOT / "Article1" / "_txt" / "supp"
DST = HERE / "supp_revised"
OUT = HERE / "out"
MASTER = ROOT / "output" / "v2" / "validation" / "retours" / "Fichier_maitre_exposition_Aprime_Gprime_2026-10-07.xlsx"
PENDING = HERE / "validation" / "Validation_correspondances_a_confirmer_27.xlsx"
TODAY = "2026-12-18"
LOG: list[dict] = []

# --------------------------------------------------------------------------- encoding repair
LOST = "\ufffd"
WORD = re.compile(r"[\wÀ-ÿŒœ’'" + LOST + r"]+")
# Words whose lost letter is not é and cannot be recovered from a correctly spelled occurrence in the files
EXCEPTIONS = {"D" + LOST + "ners": "Dîners", "Ma" + LOST + "s": "Maïs", "ma" + LOST + "s": "maïs",
              "Pr" + LOST + "t": "Prêt", "p" + LOST + "te": "pâte", "s" + LOST + "ches": "sèches",
              LOST + "ufs": "Œufs", LOST + "thyl" + LOST + "nediamine": "Éthylènediamine"}
VOCAB: dict[str, str] = {}


def build_vocab(strings: set[str]) -> None:
    for s in strings:
        if LOST in s:
            continue
        for t in WORD.findall(s):
            if re.search("[À-ÿ]", t):
                VOCAB.setdefault(t.lower(), t)


def repair_word(t: str, first: bool) -> str:
    if LOST not in t:
        return t
    if t in EXCEPTIONS:
        return EXCEPTIONS[t]
    rx = re.compile("^" + re.escape(t).replace(re.escape(LOST), "[éèêëàâîôûçï]") + "$", re.I)
    hits = {v for k, v in VOCAB.items() if rx.match(k)}
    if len(hits) == 1:
        h = hits.pop()
        upper = first if t[0] == LOST else t[0].isupper()
        return (h[0].upper() if upper else h[0].lower()) + h[1:]
    t = re.sub(r"^([dDlL])" + LOST + r"(?=[aeiouyhéè])", r"\1’", t)
    t = re.sub(LOST + r"(?=ne\b|nes\b)", "è", t)
    if t.startswith(LOST):
        t = ("É" if first else "é") + t[1:]
    return t.replace(LOST, "é")


def repair(s: str, cp1250: bool) -> str:
    if cp1250:
        s = s.replace("č", "è")
    if LOST not in s:
        return s
    out, pos, first = [], 0, True
    for m in WORD.finditer(s):
        out.append(s[pos:m.start()])
        out.append(repair_word(m.group(), first or s[max(0, m.start() - 1)] == "("))
        pos, first = m.end(), False
    return "".join(out) + s[pos:]


# --------------------------------------------------------------------------- openpyxl helpers
def header(ws) -> dict[str, int]:
    return {c.value: c.column for c in ws[1] if c.value is not None}


def log(wb: str, sheet: str, change: str, before="", after="", n=1) -> None:
    LOG.append({"workbook": wb, "sheet": sheet, "change": change, "before": before, "after": after, "n_cells": n})


def readme_set(ws, key: str, value) -> None:
    for row in ws.iter_rows(min_col=1, max_col=2):
        if row[0].value == key:
            row[1].value = value
            return
    ws.append([key, value])


def add_column(ws, name: str, values: list) -> None:
    j = ws.max_column + 1
    ws.cell(1, j, name).font = Font(bold=True)
    for i, v in enumerate(values, start=2):
        ws.cell(i, j, v)


def column_values(ws, name: str) -> list:
    j = header(ws)[name]
    return [ws.cell(i, j).value for i in range(2, ws.max_row + 1)]


# --------------------------------------------------------------------------- generic passes
NUM = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")
NOT_NUMERIC = re.compile(r"raw|_id$|^id$|cas|regex|url|code|string|name|note|comment", re.I)


def pass_encoding(wb, name: str, cp1250: bool) -> None:
    for ws in wb.worksheets:
        changed: dict[tuple[str, str], int] = {}
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and (LOST in c.value or (cp1250 and "č" in c.value)):
                    new = repair(c.value, cp1250)
                    if new != c.value:
                        changed[(c.value, new)] = changed.get((c.value, new), 0) + 1
                        c.value = new
        for (b, a), n in changed.items():
            log(name, ws.title, "encoding repaired", b, a, n)


def pass_numeric(wb, name: str) -> None:
    for ws in wb.worksheets[1:]:
        for col, j in header(ws).items():
            if NOT_NUMERIC.search(str(col)):
                continue
            cells = [ws.cell(i, j) for i in range(2, ws.max_row + 1) if ws.cell(i, j).value not in (None, "")]
            texts = [c for c in cells if isinstance(c.value, str)]
            if not texts or len(cells) < 3:
                continue
            ok = [c for c in texts if NUM.match(c.value.strip())]
            if (len(cells) - len(texts) + len(ok)) / len(cells) >= 0.95 and ok:
                for c in ok:
                    v = float(c.value)
                    c.value = int(v) if v.is_integer() and "." not in c.value and "e" not in c.value.lower() else v
                log(name, ws.title, f"numeric text converted ({col})", n=len(ok))


# --------------------------------------------------------------------------- table-specific changes
IARC = {"1": "Group 1", "2A": "Group 2A", "2B": "Group 2B", "3": "Group 3"}


def iarc(v):
    if v in (None, ""):
        return v
    k = str(v).strip().upper().removeprefix("GROUP").strip()
    k = k[:-2] if k.endswith(".0") else k
    return IARC.get(k, v)


def s2(wb) -> None:
    ws = wb["S2_dictionary"]
    h = header(ws)
    chemi = column_values(ws, "iarc_from_chemi")
    n = 0
    for i, v in enumerate(chemi, start=2):
        ws.cell(i, h["iarc_from_chemi"]).value = iarc(v)
        old = ws.cell(i, h["iarc_classification"]).value
        ws.cell(i, h["iarc_classification"]).value = iarc(v)
        n += old != iarc(v)
    log("S2", ws.title, "IARC harmonised to 'Group X'; Chemi group 3 no longer labelled 'Group 2B'", n=n)
    readme_set(wb["00_readme"], "revision_2026-12-18",
               "IARC groups written 'Group 1/2A/2B/3' in both columns. The submitted iarc_classification column "
               "mislabelled the 42 Chemi group-3 entries as 'Group 2B'; Gate 2 read the raw group and was not affected.")


def s3(wb) -> None:
    for ws in (wb[s] for s in wb.sheetnames if s != "00_readme"):
        h = header(ws)
        cols = [c for c in ("value_numeric_parsed", "value_harmonized") if c in h]
        flags, n_nr = [], 0
        for i in range(2, ws.max_row + 1):
            hit = False
            for c in cols:
                v = ws.cell(i, h[c]).value
                if isinstance(v, str) and v.strip().lower() in ("inf", "-inf"):
                    ws.cell(i, h[c]).value = None
                    hit = True
                elif isinstance(v, str) and v.strip() == "NR":
                    ws.cell(i, h[c]).value = None
                    n_nr += 1
            flags.append("non-finite parsed value (was 'inf'); left empty" if hit else None)
        if n_nr:
            log("S3", ws.title, "'NR' emptied in numeric columns (value_numeric_parsed, value_harmonized)", n=n_nr)
        if any(flags):
            add_column(ws, "value_flag", flags)
            log("S3", ws.title, "'inf' emptied and flagged", n=sum(f is not None for f in flags))
    r = wb["00_readme"]
    readme_set(r, "table_extraction_rules_version", "v1.1 (all records in this table)")
    readme_set(r, "severity_rules_version", "v2.0 (anses_rules.yaml, see Table S5)")
    readme_set(r, "revision_2026-12-18", "'inf' strings removed (value_flag column); numeric columns stored as numbers; "
               "in value_numeric_parsed and value_harmonized an empty cell means not reported (formerly 'NR').")


def s4(wb, thresholds_note: str) -> None:
    for s in ("S4_all_analytes", "S4_dictionary_mapped"):
        ws = wb[s]
        ws.delete_cols(header(ws)["p95_edi_threshold_reference"])
        add_column(ws, "exposure_data_source", ["CA"] * (ws.max_row - 1))
        log("S4", s, "p95_edi_threshold_reference column removed from data rows; exposure_data_source added")
    r = wb["00_readme"]
    readme_set(r, "exposure_thresholds", thresholds_note)
    readme_set(r, "exposure_data_source", "CA for every row of this table (Canadian master file). Substances "
               "classified with the US NHANES × FDA TDS lower-bound estimate are identified in Table S7.")
    readme_set(r, "revision_2026-12-18", "Analyte names with lost accents restored; threshold legend moved here.")


def s5(wb) -> None:
    ws = wb["S5_decision_tree"]
    ws.append(["X1", "NR", "no critical-effect text available",
               "no critical-effect text in the dictionary or the extracted records: the decision tree cannot be "
               "applied and the category is left to expert judgment"])
    log("S5", ws.title, "rule X1 defined")
    note = "X1: no critical-effect text available; category assigned by expert judgment (see S5_decision_tree)"
    for s in ("S5_retained_validation", "S5_all_substances"):
        ws = wb[s]
        h = header(ws)
        n = 0
        for i in range(2, ws.max_row + 1):
            if ws.cell(i, h["classification_rule_id"]).value == "X1" and not ws.cell(i, h["classification_rule_condition"]).value:
                ws.cell(i, h["classification_rule_condition"]).value = note
                n += 1
        log("S5", s, "X1 rows explained", n=n)
    r = wb["00_readme"]
    readme_set(r, "table_extraction_rules_version", "v1.1 (evidence records used by the decision tree)")
    readme_set(r, "revision_2026-12-18", "Rule X1 defined in S5_decision_tree; X1 rows completed.")


def s6(wb) -> None:
    dec = pd.read_excel(PENDING, "Correspondances_27")
    dec = {r.dictionary_substance_name: r for r in dec.itertuples()}
    ws = wb["S6_all_analytes"]
    h = header(ws)
    done = []
    for i in range(2, ws.max_row + 1):
        if ws.cell(i, h["matching_status"]).value != "pending_confirmation":
            continue
        r = dec.get(ws.cell(i, h["dictionary_substance_name"]).value)
        if r is None:
            continue
        yes = str(r.decision).strip().upper() == "OUI"
        upd = {"matching_status": "expert_validated_match" if yes else "rejected_by_expert",
               "expert_mapping_decision": "oui" if yes else "non", "expert_decision_code": "oui" if yes else "non",
               "expert_decision_raw": r.decision, "expert_mapping_comment": r.commentaire,
               "expert_mapping_validated_by": r.validated_by, "expert_mapping_validated_at": TODAY,
               "expert_correspondence_validated": yes, "expert_correspondence_rejected": not yes,
               "pending_expert_confirmation": False}
        for k, v in upd.items():
            ws.cell(i, h[k]).value = v
        done.append((ws.cell(i, h["original_analyte_name_retained"]).value, ws.cell(i, h["substance_id"]).value,
                     ws.cell(i, h["chronic_edi_p95_ug_kg_bw_d"]).value, yes, r))
    log("S6", ws.title, "27 pending correspondences decided (18 Dec 2026)", n=len(done))
    lg = wb["S6_mapping_validation_log"]
    for analyte, sid, p95, yes, r in done:
        lg.append([analyte, sid, p95, "oui" if yes else "non", r.decision, r.commentaire, r.validated_by, TODAY])
    log("S6", lg.title, "27 decisions appended", n=len(done))
    n_yes = sum(d[3] for d in done)
    rd = wb["00_readme"]
    readme_set(rd, "n_pending", f"27 at submission; resolved on {TODAY}: {n_yes} confirmed, {len(done) - n_yes} rejected")
    readme_set(rd, "mapping_validation_counts",
               "At submission: 295 validated + 27 pending + 104 not mapped + 2 rejected = 428. "
               f"After the {TODAY} decisions: {295 + n_yes} validated + 104 not mapped + {2 + len(done) - n_yes} rejected = 428.")
    readme_set(rd, "revision_2026-12-18", "Pending decisions recorded in S6_mapping_validation_log; accents restored. "
               "S6_pending_confirmation keeps the 27 rows as they stood at submission.")


def s7(wb) -> None:
    m = pd.read_csv(OUT / "main_ranking_no_nutrients.csv", encoding="utf-8-sig", keep_default_na=False)
    m = m.set_index("substance_id")
    for s in ("S7_classified", "S7_all_retained"):
        ws = wb[s]
        ids = column_values(ws, "substance_id")
        get = lambda col, sid, default="": m.at[sid, col] if sid in m.index else default
        nut = [get("priority_abbr_no_nutrients", sid) == "nutrient" if sid in m.index else None for sid in ids]
        add_column(ws, "essential_nutrient_stratum", nut)
        add_column(ws, "exposure_level_main_ranking",
                   [None if n is None else (None if n else get("exposure_level_no_nutrients", sid)) for sid, n in zip(ids, nut)])
        add_column(ws, "priority_class_main_ranking",
                   [None if n is None else ("separate stratum" if n else get("priority_abbr_no_nutrients", sid))
                    for sid, n in zip(ids, nut)])
        add_column(ws, "proposed_confidence_overall_revised", [get("confidence_revised", sid, None) for sid in ids])
        log("S7", s, "main-ranking class, nutrient stratum and revised confidence added")
    r = wb["00_readme"]
    readme_set(r, "table_extraction_rules_version", "v1.1")
    readme_set(r, "severity_rules_version", "v2.0 (anses_rules.yaml)")
    readme_set(r, "main_ranking", "Main ranking (Table 3a, Figure 6): 173 substances, essential nutrients (Cu, Mn, Mo, "
               "Mg, Se, Zn) in a separate stratum, exposure thresholds recomputed without them (S5 = 0.0557 µg/kg bw/day).")
    readme_set(r, "revised_confidence", "proposed_confidence_overall_revised: a Low toxicological consistency lowers "
               "the proposed overall confidence by one level (Section 2.10).")
    readme_set(r, "revision_2026-12-18", "Columns added for the main ranking and the revised confidence rule; "
               "original columns unchanged.")


SCENARIOS = {
    "R1_nutrients_excluded": "Essential nutrients removed from the thresholds and from the ranking",
    "R2a_exposure_one_level_lower": "Every exposure level shifted one sextile down",
    "R2b_exposure_one_level_higher": "Every exposure level shifted one sextile up",
    "R3a_sextiles_from_retained_only": "Sextiles computed on the retained substances only",
    "R3b_log_equal_width_bins": "Six equal-width bins on the log10 P95 scale",
    "R4_top10_p95_removed": "Ten highest P95 values of the master file removed",
    "R5a_severity_double_weight": "Severity weighted twice as much as exposure",
    "R5b_exposure_double_weight": "Exposure weighted twice as much as severity",
    "R8_llm_records_removed": "LLM-derived records removed and gates re-evaluated",
}


def s8() -> None:
    res = json.loads((OUT / "sensitivity_results.json").read_text(encoding="utf-8"))
    wb = Workbook()
    r = wb.active
    r.title = "00_readme"
    for k, v in [("title", "Table S8. Sensitivity analyses of the priority classes."),
                 ("script", "Article1/revision/sensitivity_analyses.py (inputs: Tables S4, S6, S7)"),
                 ("reference", f"R0: published thresholds and classes reproduced for "
                               f"{res['R0_reproduction']['classes_reproduced']}/{res['R0_reproduction']['n']} substances"),
                 ("sheets", "S8_scenarios: one row per scenario; S8_by_substance: class of each substance per "
                            "scenario; S8_arsenic and S8_pending_mappings: targeted checks")]:
        r.append([k, v])
    ws = wb.create_sheet("S8_scenarios")
    cols = ["scenario", "description", "n_compared", "n_changed", "share_changed", "max_steps",
            "very_high_or_high", "entered_top3", "left_top3"] + [f"n_{c}" for c in ["TE", "E", "ME", "M", "MF", "F", "TF"]]
    ws.append(cols)
    for k, d in SCENARIOS.items():
        x = res[k]
        ws.append([k, d, x["n_compared"], x["n_changed"], x["share_changed"], x["max_steps"],
                   "; ".join(x["very_high_or_high"]), "; ".join(x["entered_top3"]), "; ".join(x["left_top3"])]
                  + [x["class_counts"][c] for c in ["TE", "E", "ME", "M", "MF", "F", "TF"]])
    ws = wb.create_sheet("S8_by_substance")
    rb = pd.read_csv(OUT / "robustness_by_substance.csv")
    ws.append(list(rb.columns))
    for row in rb.itertuples(index=False):
        ws.append(list(row))
    ws = wb.create_sheet("S8_arsenic")
    ws.append(["arsenic_species_used", "result"])
    for k, v in res["R6_arsenic"].items():
        ws.append([k, json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v])
    ws = wb.create_sheet("S8_pending_mappings")
    ws.append(["check", "result"])
    for k, v in res["R7_pending_mappings"].items():
        ws.append([k, json.dumps(v, ensure_ascii=False)])
    for w in wb.worksheets:
        for c in w[1]:
            c.font = Font(bold=True)
    wb.save(DST / "Table_S8_sensitivity_analyses.xlsx")
    log("S8", "all", "new table created")


# --------------------------------------------------------------------------- main
def main() -> None:
    DST.mkdir(exist_ok=True)
    files = {k: next(SRC.glob(f"Table_{k}_*.xlsx")) for k in ("S2", "S3", "S4", "S5", "S6", "S7")}
    strings: set[str] = set()
    for f in list(files.values()) + [MASTER, PENDING]:
        for d in pd.read_excel(f, sheet_name=None, dtype=str).values():
            for c in d.columns:
                strings |= set(d[c].dropna())
    build_vocab(strings)
    s4_old = pd.read_excel(files["S4"], "S4_all_analytes").p95_edi_threshold_reference.dropna()
    th = sorted(float(v) for v in s4_old if isinstance(v, float))
    thresholds_note = ("Level G′: P95 = 0. Positive P95 values (µg/kg bw/day) split into six empirical sextiles: "
                       f"F′ ≤ {th[0]:.4g} < E′ ≤ {th[1]:.4g} < D′ ≤ {th[2]:.4g} < C′ ≤ {th[3]:.4g} < B′ ≤ {th[4]:.4g} < A′. "
                       "Relative classes, not health-based limits.")

    edits = {"S2": s2, "S3": s3, "S4": lambda wb: s4(wb, thresholds_note), "S5": s5, "S6": s6, "S7": s7}
    for k, f in files.items():
        out = DST / f.name
        shutil.copy2(f, out)
        wb = load_workbook(out)
        pass_encoding(wb, k, cp1250=k in ("S4", "S6", "S7"))
        edits[k](wb)
        pass_numeric(wb, k)
        wb.save(out)
        print(f"{k}: {out.name}")
    s8()
    pd.DataFrame(LOG).to_csv(DST / "revision_log.csv", index=False, encoding="utf-8-sig")
    lg = pd.DataFrame(LOG)
    print(lg.groupby(["workbook", "change"]).n_cells.sum().to_string())


if __name__ == "__main__":
    main()
