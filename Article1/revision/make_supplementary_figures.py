"""Figures missing from the submitted package (R1-C15): Figure 1 (literature flow diagram), Figure S1 (document
types), Figure S2 (publication year by document type) and Figure S4 (operating characteristics of the three
hazard-identification gates). 600 dpi PNG in Article1/revision/out/figures/.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "output" / "v2" / "code"))
import make_figures_v2 as mf  # noqa: E402

DATA = ROOT / "output" / "v2" / "data"
FIG = Path(__file__).resolve().parent / "out" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
TYPES = {"scientific_article": "Research article", "scientific_review": "Review", "efsa_scientific_output": "EFSA output",
         "government_report": "Government report", "toxicological_evaluation": "Toxicological evaluation",
         "surveillance_data": "Surveillance data", "book_or_chapter": "Book/chapter", "thesis": "Thesis",
         "NR": "Not determined"}


def save(fig, name: str) -> None:
    fig.savefig(FIG / f"{name}.png", dpi=600, bbox_inches="tight", pad_inches=0.16)
    plt.close(fig)
    print(name)


def documents() -> pd.DataFrame:
    d = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    d = d[~d["is_duplicate"].astype(bool)].copy()
    d["type"] = d["doc_type"].fillna("NR").map(TYPES).fillna("Not determined")
    d["yr"] = pd.to_numeric(d["year"], errors="coerce")
    return d


def figure_1() -> None:
    mf.FIG = FIG
    mf.fig_prisma()
    (FIG / "Figure_2_prisma.png").replace(FIG / "Figure_1_flow_diagram.png")


def figure_s1(d: pd.DataFrame) -> None:
    c = d["type"].value_counts().sort_values()
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.barh(c.index, c.values, color=mf.OKABE[1], height=0.7)
    for i, v in enumerate(c.values):
        share = v / len(d)
        ax.text(v + 15, i, f"{v:,} ({share:.0%})" if share >= 0.005 else f"{v:,} (<1%)", va="center", fontsize=8)
    ax.set_xlim(0, c.max() * 1.3)
    ax.set_xlabel(f"Documents (n = {len(d):,})")
    save(fig, "Figure_S1_document_types")


def figure_s2(d: pd.DataFrame) -> None:
    top = d["type"].value_counts().index[:4]
    d = d.dropna(subset=["yr"]).copy()
    d["grp"] = d["type"].where(d["type"].isin(top), "Other types")
    d["y"] = d["yr"].astype(int).clip(lower=1990)
    ct = pd.crosstab(d["y"], d["grp"]).reindex(columns=list(top) + ["Other types"], fill_value=0)
    fig, ax = plt.subplots(figsize=(8.2, 3.6))
    bottom = np.zeros(len(ct))
    for k, g in enumerate(ct.columns):
        ax.bar(ct.index, ct[g], bottom=bottom, color=mf.OKABE[k] if k < 4 else mf.OKABE[7], width=0.85, label=g)
        bottom += ct[g].values
    ax.set_xlabel("Publication year (≤1990 pooled)")
    ax.set_ylabel("Documents")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    save(fig, "Figure_S2_year_by_document_type")


def figure_s4() -> None:
    h = pd.read_csv(DATA / "hazard_identification.csv", encoding="utf-8-sig")
    sp = int((h["status"] == "assessed_as_species").sum())
    g1, g2, g3 = (h[c].astype(bool) for c in ("gate_food_link", "gate_adverse_effect", "gate_characterization"))
    n = {"dict": len(h), "g1": int(g1.sum()), "g12": int((g1 & g2).sum()), "g123": int((g1 & g2 & g3).sum()),
         "retained": int((h["status"] == "retained").sum())}
    fl = h["food_link_sources"].fillna("")
    comention_only = int(fl.str.fullmatch(r"corpus:\d+ docs").sum())
    comention_retained = int((fl.str.fullmatch(r"corpus:\d+ docs") & (h["status"] == "retained")).sum())
    ex = h["exposure_value_sources"].fillna("")
    tds_only = int((ex.str.fullmatch(r"tds:detected") & (h["status"] == "retained")).sum())
    cls = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig")
    n_cls = int((cls["priority_abbr"] != "NP").sum())

    fig, ax = plt.subplots(figsize=(8.4, 7.2))
    ax.set_xlim(0, 16), ax.set_ylim(0, 14.4), ax.axis("off")

    def box(x, y, w, hh, text, fc, ec="#333333"):
        ax.add_patch(FancyBboxPatch((x, y), w, hh, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=0.8))
        ax.text(x + w / 2, y + hh / 2, text, ha="center", va="center", fontsize=8, linespacing=1.35)

    def arrow(x1, y1, x2, y2):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=9, lw=0.8, color="#555555"))

    main = "#EAF3FA"
    side = "#F7F7F7"
    box(0.3, 12.6, 6.6, 1.3, f"Dictionary substances\nn = {n['dict']}", main)
    box(0.3, 10.1, 6.6, 1.5, f"Gate 1 open — food link\nn = {n['g1']}", main)
    box(0.3, 7.6, 6.6, 1.5, f"Gates 1 and 2 open — adverse effect\nn = {n['g12']}", main)
    box(0.3, 5.1, 6.6, 1.5, f"Gates 1, 2 and 3 open — quantified\nhazard and exposure values\nn = {n['g123']}", main)
    box(0.3, 2.6, 6.6, 1.5, f"Retained after final review\nn = {n['retained']}"
        + (f"\n(arsenic species assessed together: {sp})" if sp else ""), "#E5F5EF", "#009E73")
    box(0.3, 0.3, 6.6, 1.3, f"Assigned a priority class\nn = {n_cls}", "#E5F5EF", "#009E73")
    box(8.3, 10.1, 7.4, 2.3, f"Gate 1 closed: n = {n['dict'] - n['g1']}\n\nOpened only by co-mention with a food\n"
        f"in the corpus: n = {comention_only}\n(retained: {comention_retained})", side)
    box(8.3, 7.6, 7.4, 1.5, f"Gate 2 closed: n = {n['g1'] - n['g12']}\nNo substance passed on IARC Group 2B alone", side)
    box(8.3, 4.6, 7.4, 2.3, f"Gate 3 closed: n = {n['g12'] - n['g123']}\nmost often no quantified exposure value\n\n"
        f"Retained whose exposure requirement was met\nonly by detection in the US FDA TDS: n = {tds_only}", side)
    for y1, y2 in ((12.6, 11.6), (10.1, 9.1), (7.6, 6.6), (5.1, 4.1), (2.6, 1.6)):
        arrow(3.6, y1, 3.6, y2)
    for y in (11.25, 8.35, 5.85):
        arrow(6.9, y, 8.3, y)
    save(fig, "Figure_S4_gate_operating_characteristics")
    print(n, comention_only, comention_retained, tds_only, n_cls)


def main() -> None:
    d = documents()
    figure_1()
    figure_s1(d)
    figure_s2(d)
    figure_s4()


if __name__ == "__main__":
    main()
