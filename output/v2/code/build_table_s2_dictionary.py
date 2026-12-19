# -*- coding: utf-8 -*-
"""Build supplementary Table S2 — chemical substance dictionary for manuscript submission."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows

from paths_v2 import ROOT, V2
from substance_matcher import norm_key

SUBMIT = V2 / "tables_a_soumettre"
SUBSTANCES = V2 / "data" / "substances.csv"
ALIASES = V2 / "data" / "substance_aliases.csv"
CHEMI = ROOT / "trie" / "data" / "chemi_effects_24aug.csv"

HEADER_FILL = PatternFill("solid", fgColor="1B4F72")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=10)
THIN = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TITLE = (
    "Table S2. Chemical substance dictionary, including CAS Registry Numbers, "
    "synonyms, toxicological reference values, critical effects, and IARC classifications."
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
        maxlen = max(len(str(c.value or "")) for c in col[: min(len(col), 120)])
        ws.column_dimensions[letter].width = min(max(maxlen + 2, 12), 48)


def _excel_safe(v):
    if isinstance(v, str):
        return "".join(ch for ch in v if ord(ch) >= 32 or ch in "\n\t")
    return v


def write_df(wb: Workbook, name: str, df: pd.DataFrame) -> None:
    ws = wb.create_sheet(name[:31])
    for r in dataframe_to_rows(df, index=False, header=True):
        ws.append([_excel_safe(x) for x in r])
    style_header(ws)


def aggregate_synonyms(aliases: pd.DataFrame) -> pd.DataFrame:
    out = (
        aliases.groupby("substance_id", sort=False)["alias"]
        .apply(lambda s: "; ".join(dict.fromkeys(s.astype(str))))
        .reset_index(name="synonyms")
    )
    counts = aliases.groupby("substance_id", sort=False).size().reset_index(name="n_synonyms")
    return out.merge(counts, on="substance_id", how="left")


def pick_chemi_row(chemi: pd.DataFrame, cas: str, canon: str, chemi_name: str) -> pd.Series | None:
    if cas and cas != "NR":
        hits = chemi[chemi["cas_from_chemi"] == cas]
        if len(hits) == 1:
            return hits.iloc[0]
        if len(hits) > 1:
            keys = {norm_key(canon), norm_key(chemi_name)}
            keys.discard("")
            for _, row in hits.iterrows():
                if norm_key(row["chemical"]) in keys or norm_key(row["match_key"]) in keys:
                    return row
            return hits.iloc[0]
    for key in (norm_key(chemi_name), norm_key(canon)):
        if not key or key == "nr":
            continue
        hits = chemi[chemi["match_key"] == key]
        if len(hits):
            return hits.iloc[0]
        hits = chemi[chemi["chemical"].map(lambda x: norm_key(x)) == key]
        if len(hits):
            return hits.iloc[0]
    return None


def iarc_label(code) -> str:
    """Chemi stores the IARC group itself ("1", "2A", "2B", "3"), not an ordinal code."""
    if pd.isna(code) or code == "":
        return ""
    c = str(code).strip().upper().removeprefix("GROUP").strip()
    c = c[:-2] if c.endswith(".0") else c
    mapping = {
        "1": "Group 1",
        "2A": "Group 2A",
        "2B": "Group 2B",
        "3": "Group 3",
    }
    return mapping.get(c, str(code))


def build_dictionary_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    subs = pd.read_csv(SUBSTANCES, encoding="utf-8-sig")
    aliases = pd.read_csv(ALIASES, encoding="utf-8-sig")
    chemi = pd.read_csv(CHEMI, encoding="utf-8-sig")
    syn = aggregate_synonyms(aliases)
    base = subs.merge(syn, on="substance_id", how="left")
    base["n_synonyms"] = base["n_synonyms"].fillna(0).astype(int)
    base["synonyms"] = base["synonyms"].fillna("")

    chem_cols = []
    for _, row in base.iterrows():
        hit = None
        if row.get("in_chemi") is True or str(row.get("in_chemi")).lower() == "true":
            hit = pick_chemi_row(
                chemi,
                str(row["cas"]) if row["cas"] != "NR" else "",
                str(row["canonical_name"]),
                str(row["chemi_name"]) if row["chemi_name"] != "NR" else "",
            )
        if hit is None:
            chem_cols.append(
                {
                    "chemi_cas": "",
                    "chemi_level2": "",
                    "chemi_level3": "",
                    "toxicological_reference_value_tdi_rfd_adi": "",
                    "point_of_departure_pod": "",
                    "critical_effect": "",
                    "iarc_from_chemi": "",
                    "iarc_classification": "",
                    "chemi_reference_source": "",
                }
            )
        else:
            chem_cols.append(
                {
                    "chemi_cas": hit.get("cas_from_chemi", ""),
                    "chemi_level2": hit.get("level2", ""),
                    "chemi_level3": hit.get("level3", ""),
                    "toxicological_reference_value_tdi_rfd_adi": hit.get("tdi_rfd_adi", ""),
                    "point_of_departure_pod": hit.get("pod", ""),
                    "critical_effect": hit.get("critical_effect", ""),
                    "iarc_from_chemi": hit.get("iarc_from_chemi", ""),
                    "iarc_classification": iarc_label(hit.get("iarc_from_chemi")),
                    "chemi_reference_source": hit.get("source", ""),
                }
            )
    chem_df = pd.DataFrame(chem_cols)
    out = pd.concat([base, chem_df], axis=1)

    keep = [
        "substance_id",
        "canonical_name",
        "cas",
        "cas_secondary",
        "family",
        "kind",
        "parent_name",
        "in_seed",
        "in_chemi",
        "chemi_name",
        "pubchem_cid",
        "pubchem_title",
        "n_synonyms",
        "synonyms",
        "chemi_cas",
        "toxicological_reference_value_tdi_rfd_adi",
        "point_of_departure_pod",
        "critical_effect",
        "iarc_from_chemi",
        "iarc_classification",
        "chemi_level2",
        "chemi_level3",
        "chemi_reference_source",
        "ambiguity_flag",
        "ambiguity_note",
    ]
    out = out[keep].rename(
        columns={
            "cas": "cas_registry_number",
            "cas_secondary": "secondary_cas_numbers",
            "family": "substance_family",
            "chemi_name": "chemi_inventory_name",
        }
    )

    alias_export = aliases.copy()
    alias_export = alias_export.rename(
        columns={
            "substance_id": "substance_id",
            "alias": "synonym",
            "alias_key": "normalized_match_key",
            "rule": "matching_rule",
            "source": "synonym_source",
        }
    )
    return out, alias_export


def main() -> None:
    SUBMIT.mkdir(parents=True, exist_ok=True)
    dictionary, synonyms_long = build_dictionary_table()

    csv_path = SUBMIT / "Table_S2_chemical_substance_dictionary.csv"
    dictionary.to_csv(csv_path, index=False, encoding="utf-8-sig")

    xlsx_path = SUBMIT / "Table_S2_chemical_substance_dictionary.xlsx"
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "00_readme"
    ws0.append(["title", TITLE])
    ws0.append(["generated_from", f"{SUBSTANCES.name}; {ALIASES.name}; {CHEMI.name}"])
    ws0.append(["n_substances", len(dictionary)])
    ws0.append(["n_synonym_rows", len(synonyms_long)])
    ws0.append(
        [
            "notes",
            "One row per dictionary substance (T3). Synonyms are semicolon-separated in S2_dictionary; "
            "full synonym list in S2_synonyms. TDI/RfD/ADI, POD, critical effect and IARC from Chemi when in_chemi.",
        ]
    )
    for row in ws0.iter_rows(min_row=1, max_row=1):
        for cell in row:
            cell.font = Font(bold=True, name="Calibri", size=11)

    write_df(wb, "S2_dictionary", dictionary)
    write_df(wb, "S2_synonyms", synonyms_long)
    wb.save(xlsx_path)

    (SUBMIT / "README_Table_S2.txt").write_text(
        f"{TITLE}\n\n"
        f"Files:\n"
        f"  - {xlsx_path.name} (sheets S2_dictionary, S2_synonyms)\n"
        f"  - {csv_path.name} (dictionary only, UTF-8 with BOM)\n\n"
        f"Sources: output/v2/data/substances.csv, substance_aliases.csv; trie/data/chemi_effects_24aug.csv\n"
        f"Regenerate: python output/v2/code/build_table_s2_dictionary.py\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(dictionary)} substances -> {xlsx_path}")
    print(f"Wrote {csv_path}")


if __name__ == "__main__":
    main()