# -*- coding: utf-8 -*-
"""Build supplementary Table S5 — ANSES severity rules and expert validation."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import CODE, DATA, V2

SUBMIT = V2 / "tables_a_soumettre"
RULES_YAML = CODE / "anses_rules.yaml"
SEVERITY = DATA / "severity.csv"
QUEUE = DATA / "severity_validation_queue.csv"
HUMAN_XLSX = V2 / "validation" / "retours" / "Validation_Humaine_T6_NRabhi.xlsx"
REPORT = V2 / "reports" / "t6_severity_report.json"

HEADER_FILL = PatternFill("solid", fgColor="1B4F72")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
THIN = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TITLE = (
    "Table S5. Toxicological severity classification rules, expert validation decisions, "
    "and supporting justifications."
)


def style_header(ws):
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = THIN
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        maxlen = max(len(str(c.value or "")) for c in col[: min(len(col), 80)])
        ws.column_dimensions[letter].width = min(max(maxlen + 2, 12), 52)


def _excel_safe(v):
    if isinstance(v, str):
        return "".join(ch for ch in v if ord(ch) >= 32 or ch in "\n\t")
    return v


def write_df(wb: Workbook, name: str, df: pd.DataFrame) -> None:
    ws = wb.create_sheet(name[:31])
    for r in dataframe_to_rows(df, index=False, header=True):
        ws.append([_excel_safe(x) for x in r])
    style_header(ws)


def load_rules_tables() -> dict[str, pd.DataFrame]:
    rules = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))
    meta = pd.DataFrame(
        [
            {"field": "rules_version", "value": rules.get("version")},
            {"field": "rules_date", "value": rules.get("date")},
            {"field": "source_doc_id", "value": rules.get("source_document", {}).get("doc_id")},
            {
                "field": "source_pages",
                "value": str(rules.get("source_document", {})),
            },
        ]
    )
    categories = pd.DataFrame(
        [
            {
                "anses_severity_category": letter,
                "relative_level": info.get("level"),
                "anses_definition_verbatim": info.get("definition"),
                "legacy_anses_score_doc_only": info.get("score_anses_doc"),
                "source_page": info.get("page"),
            }
            for letter, info in rules.get("categories", {}).items()
        ]
    )
    tree = pd.DataFrame(
        [
            {
                "rule_id": r["id"],
                "proposed_category": r["category"],
                "condition_expression": r["if"],
                "rule_note": r.get("note", ""),
            }
            for r in rules.get("tree", [])
        ]
    )
    predicates = pd.DataFrame(
        [{"predicate_name": k, "regex_pattern": v} for k, v in rules.get("predicates", {}).items()]
    )
    published = pd.DataFrame(rules.get("published", []))
    if len(published):
        published = published.assign(
            substance_ids=published["substance_ids"].apply(
                lambda x: "; ".join(x) if isinstance(x, list) else x
            )
        )
    acc = rules.get("accumulation", {})
    stockholm = pd.DataFrame({"substance_name_stockholm_pop": acc.get("stockholm_pop", [])})
    stated = pd.DataFrame(acc.get("stated_by_anses", []))
    return {
        "metadata": meta,
        "categories": categories,
        "decision_tree": tree,
        "predicates": predicates,
        "published_anses_p1": published,
        "accumulation_stockholm": stockholm,
        "accumulation_stated_anses": stated,
    }


def rule_lookup(tree: pd.DataFrame) -> dict[str, str]:
    return dict(zip(tree["rule_id"], tree["condition_expression"]))


def substance_submission(sev: pd.DataFrame, tree: pd.DataFrame) -> pd.DataFrame:
    cond = rule_lookup(tree)
    out = sev.copy()
    out["rule_condition"] = out["rule_id"].map(cond).fillna("")
    cols = {
        "substance_id": "substance_id",
        "canonical_name": "substance_canonical_name",
        "family": "substance_family",
        "t5_status": "hazard_identification_status",
        "proposed_category": "proposed_anses_severity_category",
        "rule_id": "classification_rule_id",
        "rule_condition": "classification_rule_condition",
        "matched": "matched_predicate_terms",
        "accumulates": "accumulation_demonstrated",
        "accumulation_basis": "accumulation_justification",
        "evidence_source": "supporting_evidence_sources",
        "evidence_text": "critical_effect_text",
        "evidence_record_ids": "supporting_evidence_record_ids",
        "population_note": "anses_population_note",
        "context_not_used": "context_not_used_by_rules",
        "note": "pipeline_note",
        "decision": "expert_decision",
        "validated_category": "expert_validated_category",
        "validated_by": "expert_validated_by",
        "validated_at": "expert_validated_at",
        "validator_comment": "expert_justification",
        "validator_source": "expert_reference_url_or_source",
        "severity_category": "final_severity_category",
        "severity_status": "severity_validation_status",
    }
    out = out[[c for c in cols if c in out.columns]].rename(columns=cols)
    out["category_changed_by_expert"] = (
        out["expert_decision"].isin(["corrected", "corrigé", "corrige"])
        | (
            out["proposed_anses_severity_category"].astype(str)
            != out["expert_validated_category"].astype(str)
        )
    ) & out["expert_validated_category"].notna()
    return out.sort_values(
        ["hazard_identification_status", "classification_rule_id", "substance_canonical_name"],
        ascending=[True, True, True],
        kind="stable",
    )


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    rules_tables = load_rules_tables()
    sev = pd.read_csv(SEVERITY, encoding="utf-8-sig")
    retained = substance_submission(sev[sev["t5_status"] == "retained"], rules_tables["decision_tree"])
    all_props = substance_submission(sev, rules_tables["decision_tree"])

    csv_ret = SUBMIT / "Table_S5_severity_expert_validation_retained.csv"
    csv_all = SUBMIT / "Table_S5_severity_all_substances.csv"
    retained.to_csv(csv_ret, index=False, encoding="utf-8-sig")
    all_props.to_csv(csv_all, index=False, encoding="utf-8-sig")

    xlsx_path = SUBMIT / "Table_S5_toxicological_severity_rules_and_validation.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    rep = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {}
    for row in (
        ("title", TITLE),
        ("rules_file", RULES_YAML.name),
        ("rules_version", rep.get("rules_version", "")),
        ("primary_sheet", "S5_retained_validation — 186 retained hazards with expert decisions"),
        ("n_retained", len(retained)),
        ("n_validated", int((retained["severity_validation_status"] == "validated").sum())),
        ("n_unresolved", int((retained["severity_validation_status"] == "unresolved_by_human").sum())),
        (
            "notes",
            "ANSES categories A–G (most to least severe) enter the 7×7 matrix without numeric scoring. "
            "Rules sheets document P1 published classes and the decision tree (v2.0).",
        ),
    ):
        ws0.append(list(row))
    ws0[1][0].font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S5_retained_validation", retained)
    write_df(wb, "S5_all_substances", all_props)
    write_df(wb, "S5_categories_A_G", rules_tables["categories"])
    write_df(wb, "S5_decision_tree", rules_tables["decision_tree"])
    write_df(wb, "S5_predicates", rules_tables["predicates"])
    if len(rules_tables["published_anses_p1"]):
        write_df(wb, "S5_published_P1", rules_tables["published_anses_p1"])
    write_df(wb, "S5_accum_stockholm", rules_tables["accumulation_stockholm"])
    if len(rules_tables["accumulation_stated_anses"]):
        write_df(wb, "S5_accum_stated", rules_tables["accumulation_stated_anses"])

    wb.save(xlsx_path)

    readme = SUBMIT / "README_Table_S5.txt"
    readme.write_text(
        f"{TITLE}\n\n"
        "=== Fichier à joindre ===\n"
        f"  {xlsx_path.name}\n"
        "    - S5_retained_validation : décisions expert + justifications (souches retenues T5)\n"
        "    - S5_all_substances : propositions pour l’ensemble du dictionnaire (761)\n"
        "    - S5_categories_A_G, S5_decision_tree, S5_predicates, S5_published_P1 : règles codifiées\n"
        "    - S5_accum_* : critères d’accumulation (Stockholm / Anses)\n\n"
        "=== Exports CSV ===\n"
        f"  {csv_ret.name}\n"
        f"  {csv_all.name}\n\n"
        "=== Sources dans le dépôt ===\n"
        f"  1. Règles versionnées : {RULES_YAML}\n"
        f"  2. Table fusionnée (propositions + validation) : {SEVERITY}\n"
        "     Produit par : output/v2/code/t6_severity.py\n"
        f"  3. File de validation initial / archivée : {QUEUE}\n"
        f"  4. Retour expert (oct. 2026) : {HUMAN_XLSX}\n"
        "     (les décisions enregistrées dans severity.csv proviennent de cette validation)\n"
        f"  5. Rapport : {REPORT}\n"
        "  6. Documentation : output/v2/docs/README_T6.md\n\n"
        "Regénération :\n"
        "  python output/v2/code/build_table_s5_severity.py\n",
        encoding="utf-8",
    )

    print(f"Wrote {xlsx_path} ({len(retained)} retained)")
    print(f"Wrote {csv_ret}")


if __name__ == "__main__":
    main()