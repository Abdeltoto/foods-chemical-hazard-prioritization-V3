"""Figures of the manuscript, from the v2 pipeline outputs only (600 dpi PNG, English labels, decimal point).

  python make_figures_v2.py      -> output/v2/figures/Figure_<n>_<name>.png + figures/figure_data.json

Fig. 1 framework and counts; 2 corpus; 3 evidence records and hazard identification; 4 severity; 5 exposure;
6 7 × 7 matrix; 7 priority by family; 8 confidence split by severity and exposure; 9 sensitivity; 10 human verification of AI outputs.
"""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from scipy.stats import spearmanr

from ordinal_grid import EXPOSURE, MATRIX, PRIORITY, PRIORITY_ABBR, SEVERITY, SEXTILES
from paths_v2 import DATA, REPORTS, V2

FIG = V2 / "figures"
FIG.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 11,
                     "axes.labelsize": 9, "xtick.labelsize": 8, "ytick.labelsize": 8,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
                     "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.dpi": 600})
OKABE = ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7", "#999999", "#000000"]
CLASS_COL = dict(zip(["TE", "E", "ME", "M", "MF", "F", "TF"],
                     ["#7F0000", "#D7301F", "#FC8D59", "#FDD49E", "#C7E9C0", "#74C476", "#238B45"]))
PRIO_EN = dict(zip(PRIORITY, ["Very high", "High", "Moderately high", "Moderate", "Moderately low", "Low", "Very low"]))
FAM_EN = {"metal_element": "Metals/elements", "pesticide": "Pesticides", "mycotoxin": "Mycotoxins",
          "process_contaminant": "Process contaminants", "persistent_organic_pollutant": "POPs",
          "food_additive": "Food additives", "NR": "Unassigned"}
J = lambda f: json.loads((REPORTS / f).read_text(encoding="utf-8"))
store: dict = {}


def save(fig, n: int, name: str) -> None:
    fig.savefig(FIG / f"Figure_{n}_{name}.png", dpi=600, bbox_inches="tight", pad_inches=0.16)
    plt.close(fig)
    print(f"Figure {n}: {name}")


def panel(ax, letter: str) -> None:
    ax.set_title(letter, loc="left", fontsize=12, fontweight="bold", pad=8)


# ------------------------------------------------------------------ 1 framework
def fig1() -> None:
    t1, t3, ev, t5 = J("t1_summary.json"), J("t3_dictionary_report.json"), J("evidence_records_report.json"), \
        J("t5_hazard_identification_report.json")
    t8 = J("t8_priority_report.json")
    steps = [
        ("Corpus pre-processing", f"{t1['n_pdfs']:,} PDFs, {t1['n_pages']:,} pages\n{t1['n_canonical_docs']:,} unique documents\nblocks, tables, metadata"),
        ("Substance identification", f"{t3['n_substances']} substances\n{t3['n_aliases']:,} synonyms\nrules for ambiguous names"),
        ("Evidence extraction", f"tables (rules) + text (LLM)\n{ev['n_valid']:,} valid records\npage + verbatim quote"),
        ("Hazard identification", f"food link, adverse effect,\ncharacterization data\n{t5['status']['retained']} substances retained"),
        ("Severity (ANSES A–G)", "published category\nor decision tree\nexpert-validated"),
        ("Exposure (A′–G′)", "P95 dietary intake\nCanada (US secondary)\nsextiles of positive P95"),
        ("Priority (7 × 7 matrix)", f"{t8['classified']} classified\n{t8['retained_t5'] - t8['classified']} non-prioritizable"),
        ("Confidence", "reliability, relevance,\nconsistency\nnon-compensatory rule"),
    ]
    human = {1, 2, 4, 5, 7}
    w, hgt, gap, vgap = 3.15, 1.95, 0.62, 1.0
    fig, ax = plt.subplots(figsize=(9.6, 4.9))
    ax.set_xlim(-0.05, 4 * w + 3 * gap + 0.15), ax.set_ylim(-0.85, 2 * hgt + vgap + 0.25), ax.axis("off")
    for i, (title, body) in enumerate(steps):
        col, row = i % 4, i // 4
        x, y = col * (w + gap), (1 - row) * (hgt + vgap)
        ax.add_patch(FancyBboxPatch((x, y), w, hgt, boxstyle="round,pad=0.02,rounding_size=0.08", lw=0.9,
                                    ec="#0072B2", fc="#EAF3FA" if i < 4 else "#FDF1E2"))
        ax.text(x + 0.12, y + hgt - 0.16, f"{i + 1}. {title}", fontsize=8, fontweight="bold", va="top")
        ax.text(x + 0.12, y + hgt - 0.52, body, fontsize=7.2, va="top", linespacing=1.4)
        if i in human:
            ax.text(x + w - 0.16, y + 0.18, "H", fontsize=7, fontweight="bold", color="white", ha="center", va="center",
                    bbox=dict(boxstyle="circle,pad=0.22", fc="#D55E00", ec="none"))
        if col < 3:
            ax.add_patch(FancyArrowPatch((x + w + 0.02, y + hgt / 2), (x + w + gap - 0.02, y + hgt / 2),
                                         arrowstyle="-|>", mutation_scale=9, lw=0.9, color="#555555"))
    xr, xl = 3 * (w + gap) + w / 2, w / 2
    y_top, y_bot = hgt + vgap, hgt
    ax.plot([xr, xr, xl, xl], [y_top, y_top - 0.28, y_top - 0.28, y_bot + 0.06], color="#555555", lw=0.9, solid_capstyle="butt")
    ax.add_patch(FancyArrowPatch((xl, y_bot + 0.16), (xl, y_bot + 0.02), arrowstyle="-|>", mutation_scale=9, lw=0.9, color="#555555"))
    ax.text(0, -0.62, "H = human verification of the AI output before it enters the validated dataset.\n"
            "A record enters the dataset only with its page and verbatim source passage.", fontsize=7.5, style="italic", va="top")
    save(fig, 1, "framework")


# ------------------------------------------------------------------ 2 corpus
def fig2() -> None:
    d = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    d = d[~d["is_duplicate"].astype(bool)]
    yr = pd.to_numeric(d["year"], errors="coerce").dropna().astype(int)
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 3.3), gridspec_kw={"width_ratios": [1.45, 1], "wspace": 0.55})
    bins = np.arange(yr.clip(lower=1980).min(), yr.max() + 2)
    axs[0].hist(yr.clip(lower=1980), bins=bins, color=OKABE[4], edgecolor="white", lw=0.3)
    axs[0].set_xlabel("Publication year (≤1980 pooled)"), axs[0].set_ylabel("Documents")
    names = {"scientific_article": "Research article", "scientific_review": "Review", "efsa_scientific_output": "EFSA output",
             "government_report": "Government report", "toxicological_evaluation": "Toxicological evaluation",
             "surveillance_data": "Surveillance data", "book_or_chapter": "Book/chapter", "thesis": "Thesis", "NR": "Not determined"}
    c = d["doc_type"].fillna("NR").map(names).value_counts().sort_values()
    axs[1].barh(c.index, c.values, color=OKABE[1])
    for i, v in enumerate(c.values):
        axs[1].text(v + 20, i, f"{v:,}", va="center", fontsize=8)
    axs[1].set_xlabel("Documents"), axs[1].set_xlim(0, c.max() * 1.22)
    panel(axs[0], "a"), panel(axs[1], "b")
    store["corpus"] = {"canonical": len(d), "year_min": int(yr.min()), "year_max": int(yr.max()),
                       "since_2015": int((yr >= 2015).sum()), "types": c.to_dict()}
    save(fig, 2, "corpus")


# ------------------------------------------------------------------ 3 evidence + hazard identification
def fig3() -> None:
    ev = pd.read_parquet(DATA / "evidence_records.parquet")
    v = ev[ev["validation_status"] == "valid"]
    groups = {"Concentration": ["concentration", "occurrence_rate"], "MRL / ML": ["MRL", "ML"],
              "Reference values": ["ADI", "TDI", "ARfD", "RfD", "TWI"],
              "Points of departure": ["NOAEL", "LOAEL", "BMDL"], "Exposure estimates": ["EDI", "HQ", "consumption"],
              "Qualitative effects": ["genotoxicity", "carcinogenicity", "critical_effect", "neurotoxicity"]}
    rows = []
    for g, vars_ in groups.items():
        x = v[v["variable"].isin(vars_)]
        rows.append((g, int((x["extraction_method"] == "rule").sum()), int((x["extraction_method"] == "llm").sum())))
    r = pd.DataFrame(rows, columns=["group", "tables", "text"]).iloc[::-1]
    h = pd.read_csv(DATA / "hazard_identification.csv", encoding="utf-8-sig")
    h = h[h["status"] != "assessed_as_species"]
    h["fam"] = h["family"].map(FAM_EN).fillna("Other families")
    ct = pd.crosstab(h["fam"], h["status"]).reindex(columns=["retained", "knowledge_gap"], fill_value=0)
    ct = ct.loc[ct.sum(axis=1).sort_values().index]
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 3.6), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.42})
    axs[0].barh(r["group"], r["tables"], color=OKABE[4], label="Tables (rule-based)", height=0.72)
    axs[0].barh(r["group"], r["text"], left=r["tables"], color=OKABE[0], label="Text (LLM)", height=0.72)
    for i, (a, b) in enumerate(zip(r["tables"], r["text"])):
        axs[0].text(a + b + 12, i, str(a + b), va="center", fontsize=8)
    axs[0].set_xlabel("Valid evidence records")
    axs[0].set_xlim(0, (r["tables"] + r["text"]).max() * 1.18)
    axs[1].barh(ct.index, ct["retained"], color=OKABE[2], label="Retained", height=0.72)
    axs[1].barh(ct.index, ct["knowledge_gap"], left=ct["retained"], color=OKABE[7], label="Knowledge gap", height=0.72)
    axs[1].set_xlabel("Substances")
    h0, l0 = axs[0].get_legend_handles_labels()
    h1, l1 = axs[1].get_legend_handles_labels()
    fig.legend(h0 + h1, l0 + l1, frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.08))
    fig.subplots_adjust(top=0.84)
    panel(axs[0], "a"), panel(axs[1], "b")
    store["evidence"] = {"valid": len(v), "by_group": {g: int(a + b) for g, a, b in rows}, "docs": int(v["doc_id"].nunique()),
                         "substances": int(v["chemical_canonical"].nunique()), "hazard_id": ct.to_dict()}
    save(fig, 3, "evidence_hazard_identification")


# ------------------------------------------------------------------ 4 severity
def fig4() -> None:
    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig", keep_default_na=False)
    cat = p["severity_category"].where(p["severity_status"] == "validated", "U")
    order = SEVERITY + ["U"]
    c = cat.value_counts().reindex(order, fill_value=0)
    prop = p["proposed_category"].replace({"": "NR", "none": "NR"})
    val = cat
    rows_ = SEVERITY + ["NR"]
    m = pd.crosstab(prop, val).reindex(index=rows_, columns=order, fill_value=0)
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 3.5), gridspec_kw={"width_ratios": [1, 1.2], "wspace": 0.38})
    axs[0].bar(c.index, c.values, color=[OKABE[5]] * 2 + [OKABE[0]] * 2 + [OKABE[1]] * 3 + [OKABE[7]], width=0.72)
    for i, v in enumerate(c.values):
        axs[0].text(i, v + 3, str(v), ha="center", fontsize=8)
    axs[0].set_ylim(0, c.max() * 1.14)
    axs[0].set_xlabel("Validated ANSES severity category"), axs[0].set_ylabel("Retained substances")
    im = axs[1].imshow(m.values, cmap="Blues", vmin=0, vmax=max(10, m.values.max() / 3))
    axs[1].set_xticks(range(len(order)), order, rotation=0), axs[1].set_yticks(range(len(rows_)), rows_)
    axs[1].set_xlabel("Expert-validated category"), axs[1].set_ylabel("Category proposed by the rules")
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            if m.values[i, j]:
                axs[1].text(j, i, m.values[i, j], ha="center", va="center", fontsize=8,
                            color="white" if m.values[i, j] > 30 else "black")
    axs[1].spines[:].set_visible(False)
    panel(axs[0], "a"), panel(axs[1], "b")
    agree = int(sum(m.at[s, s] for s in SEVERITY))
    store["severity"] = {"validated": c.to_dict(), "proposed_equals_validated": agree,
                         "proposed_NR": int(m.loc["NR"].sum())}
    save(fig, 4, "severity")


# ------------------------------------------------------------------ 5 exposure
def fig5() -> None:
    ca = pd.read_csv(DATA / "exposure_p95_canada.csv", encoding="utf-8-sig")
    p95 = pd.to_numeric(ca["p95"], errors="coerce").dropna()
    pos = p95[p95 > 0]
    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig")
    b = p.dropna(subset=["p95_canada", "p95_us_lb"])
    b = b[(b["p95_canada"] > 0) & (b["p95_us_lb"] > 0)]
    rho, pv = spearmanr(b["p95_canada"], b["p95_us_lb"])
    fig, axs = plt.subplots(1, 2, figsize=(8.4, 3.6), gridspec_kw={"wspace": 0.38})
    lp = np.log10(pos)
    counts, _, _ = axs[0].hist(lp, bins=40, color=OKABE[4], edgecolor="white", lw=0.3)
    edges = [lp.min() - 0.3] + [np.log10(SEXTILES[s]) for s in ["S1", "S2", "S3", "S4", "S5"]] + [lp.max() + 0.3]
    top = counts.max()
    axs[0].set_ylim(0, top * 1.28)
    for s in ["S1", "S2", "S3", "S4", "S5"]:
        axs[0].axvline(np.log10(SEXTILES[s]), color=OKABE[5], lw=0.8, ls="--")
    for k, lab in enumerate(["F′", "E′", "D′", "C′", "B′", "A′"]):
        axs[0].text((edges[k] + edges[k + 1]) / 2, top * 1.12, lab, ha="center", fontsize=9,
                    fontweight="bold", color=OKABE[5])
    axs[0].set_xlabel("log$_{10}$ P95 dietary intake (µg/kg bw/day)\n"
                      f"{len(pos)} positive P95 shown; {int((p95 == 0).sum())} zeros are level G′ (not plotted)")
    axs[0].set_ylabel("Analytes (Canadian master file)")
    axs[1].scatter(b["p95_us_lb"], b["p95_canada"], s=9, alpha=0.7, color=OKABE[2], edgecolor="none")
    lim = [min(b["p95_us_lb"].min(), b["p95_canada"].min()) / 2, max(b["p95_us_lb"].max(), b["p95_canada"].max()) * 2]
    axs[1].plot(lim, lim, color="#777777", lw=0.6, ls=":")
    axs[1].set_xscale("log"), axs[1].set_yscale("log"), axs[1].set_xlim(lim), axs[1].set_ylim(lim)
    axs[1].set_xlabel("P95, US NHANES × FDA TDS, lower bound"), axs[1].set_ylabel("P95, Canadian master file")
    axs[1].text(0.04, 0.96, f"Spearman ρ = {rho:.2f}\n(n = {len(b)})", transform=axs[1].transAxes, fontsize=8, va="top",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none"))
    panel(axs[0], "a"), panel(axs[1], "b")
    store["exposure"] = {"positive": len(pos), "zero": int((p95 == 0).sum()), "spearman_retained": round(float(rho), 3),
                         "n_both_positive_retained": len(b), "p": float(f"{pv:.2g}")}
    save(fig, 5, "exposure")


# ------------------------------------------------------------------ 6 matrix
def fig6() -> None:
    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig")
    cls = p[p["priority_class"] != "non priorisable"]
    n = pd.crosstab(cls["severity_category"], cls["exposure_level"]).reindex(index=SEVERITY, columns=EXPOSURE, fill_value=0)
    fig, ax = plt.subplots(figsize=(6.4, 4.8))
    for i in range(7):
        for j in range(7):
            a = MATRIX[i][j]
            ax.add_patch(plt.Rectangle((j, 6 - i), 1, 1, fc=CLASS_COL[a], ec="white", lw=1.2))
            ax.text(j + 0.5, 6 - i + 0.66, a, ha="center", va="center", fontsize=8,
                    color="white" if a in ("TE", "E", "TF") else "black")
            k = n.values[i, j]
            ax.text(j + 0.5, 6 - i + 0.30, str(k) if k else "·", ha="center", va="center", fontsize=10, fontweight="bold",
                    color="white" if a in ("TE", "E", "TF") else "black")
    ax.set_xlim(0, 7), ax.set_ylim(0, 7)
    ax.set_xticks(np.arange(7) + 0.5, EXPOSURE), ax.set_yticks(np.arange(7) + 0.5, SEVERITY[::-1])
    ax.set_xlabel("Exposure level (P95 sextiles)"), ax.set_ylabel("ANSES severity category")
    ax.spines[:].set_visible(False), ax.tick_params(length=0)
    leg = [plt.Rectangle((0, 0), 1, 1, fc=CLASS_COL[a]) for a in CLASS_COL]
    ax.legend(leg, [f"{a}  {PRIO_EN[p_]}" for p_, a in PRIORITY_ABBR.items()], frameon=False, fontsize=8,
              loc="upper left", bbox_to_anchor=(1.04, 1.0), borderaxespad=0)
    save(fig, 6, "matrix_7x7")


# ------------------------------------------------------------------ 7 priority by family
def fig7() -> None:
    p = pd.read_csv(DATA / "priority_final.csv", encoding="utf-8-sig")
    p["fam"] = p["family"].fillna("NR").map(FAM_EN).fillna("Other families")
    p["cls"] = p["priority_abbr"]
    order = ["TE", "E", "ME", "M", "MF", "F", "TF", "NP"]
    ct = pd.crosstab(p["fam"], p["cls"]).reindex(columns=order, fill_value=0)
    ct = ct.loc[ct.sum(axis=1).sort_values().index]
    fig, ax = plt.subplots(figsize=(8.2, 3.6))
    left = np.zeros(len(ct))
    for c in order:
        ax.barh(ct.index, ct[c], left=left, color=CLASS_COL.get(c, "#BDBDBD"), edgecolor="white", lw=0.4, height=0.68,
                label=f"{c}  {PRIO_EN.get(next((k for k, v in PRIORITY_ABBR.items() if v == c), ''), 'Non-prioritizable')}")
        left += ct[c].values
    for i, t in enumerate(left):
        ax.text(t + 1.5, i, str(int(t)), va="center", fontsize=8)
    ax.set_xlim(0, left.max() * 1.14)
    ax.set_xlabel("Retained substances")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    fig.subplots_adjust(bottom=0.28)
    store["priority_by_family"] = ct.to_dict(orient="index")
    save(fig, 7, "priority_by_family")


# ------------------------------------------------------------------ 8 confidence, split by axis
def fig8() -> None:
    axdf = pd.read_csv(DATA / "confidence_axes.csv", encoding="utf-8-sig")
    cells = [
        ("reliability_severity", "Reliability, severity"),
        ("reliability_exposure", "Reliability, exposure"),
        ("relevance_severity", "Relevance, severity"),
        ("relevance_exposure", "Relevance, exposure"),
        ("consistency_severity", "Consistency, severity"),
        ("consistency_exposure", "Consistency, exposure"),
    ]
    lv = ["High", "Moderate", "Low", "Indeterminate"]
    col = {"High": OKABE[2], "Moderate": OKABE[0], "Low": OKABE[5], "Indeterminate": OKABE[7]}
    ink = {"High": "white", "Moderate": "black", "Low": "white", "Indeterminate": "black"}
    d = pd.DataFrame({lab: axdf[c].value_counts().reindex(lv, fill_value=0) for c, lab in cells}).T
    labels = list(d.index)
    fig, ax = plt.subplots(figsize=(7.2, 3.5))
    left = np.zeros(len(labels))
    y = np.arange(len(labels))
    for level in lv:
        vals = d[level].values[::-1]
        ax.barh(y, vals, left=left, color=col[level], label=level, edgecolor="white", lw=0.4, height=0.72)
        for i, v in enumerate(vals):
            if v >= 18:
                ax.text(left[i] + v / 2, i, str(int(v)), ha="center", va="center", fontsize=7, color=ink[level])
        left += vals
    ax.set_yticks(y)
    ax.set_yticklabels(labels[::-1])
    ax.set_xlabel("Classified substances (n = 179)")
    ax.set_xlim(0, 179 * 1.04)
    ax.tick_params(axis="y", length=0)
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.02), borderaxespad=0)
    fig.subplots_adjust(top=0.86, bottom=0.14, left=0.32, right=0.98)
    store["confidence_axes"] = {
        "n": int(len(axdf)),
        "cells": {c: {k: int(v) for k, v in axdf[c].value_counts().items()} for c, _ in cells},
        "overall": {k: int(v) for k, v in axdf["confidence_proposed"].value_counts().items()},
    }
    old = FIG / "Figure_8_confidence_proposed.png"
    if old.exists():
        old.unlink()
    save(fig, 8, "confidence_axes")


# ------------------------------------------------------------------ 9 sensitivity
def fig9() -> None:
    s = J("t8_sensitivity_report.json")
    rows = [("US exposure instead of Canadian\n(n = %d)" % s["S1_exposure_source_us_lb"]["n_compared"], s["S1_exposure_source_us_lb"]),
            ("Non-detects at LOD/2, US-based\n(n = %d)" % s["S2_us_mb"]["n_compared"], s["S2_us_mb"]),
            ("Non-detects at LOD, US-based\n(n = %d)" % s["S2_us_ub"]["n_compared"], s["S2_us_ub"]),
            ("Rule-proposed severity, before\nexpert validation (n = %d)" % s["S4_severity_before_human_validation"]["n_compared"],
             s["S4_severity_before_human_validation"])]
    fig, ax = plt.subplots(figsize=(7.4, 3.2))
    for i, (lab, r) in enumerate(rows[::-1]):
        n = r["n_compared"]
        hi, lo = 100 * r["higher_priority"] / n, 100 * r["lower_priority"] / n
        ax.barh(i, -lo, color=OKABE[2], height=0.62), ax.barh(i, hi, color=OKABE[5], height=0.62)
        ax.text(hi + 2, i, f"{hi:.0f}%", va="center", fontsize=8)
        ax.text(-lo - 2, i, f"{lo:.0f}%", va="center", ha="right", fontsize=8)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows[::-1]])
    ax.axvline(0, color="black", lw=0.6)
    ax.set_xlim(-48, 112)
    ax.set_xlabel("Substances changing class (%):  ← lower priority     |     higher priority →")
    ax.tick_params(axis="y", length=0)
    save(fig, 9, "sensitivity")


# ------------------------------------------------------------------ 10 human verification
def fig10() -> None:
    t3, t4t, t4l, h = J("t3_review_scores.json"), J("t4_table_review_scores.json"), J("t4_llm_acceptance.json"), J("human_checks_scores.json")
    rows = [
        ("Substance mentions, development (n = 50)", t3["development"]["scores"]["random"]["proportion"], t3["development"]["scores"]["random"]["wilson95"], "dev"),
        ("Substance mentions, acceptance (n = 50)", t3["acceptance"]["scores"]["random"]["proportion"], t3["acceptance"]["scores"]["random"]["wilson95"], "acc"),
        ("Substance mentions, expert (n = 271)", h["t3_mentions"]["all"]["precision_human"], h["t3_mentions"]["all"]["precision_human_wilson95"], "exp"),
        ("Table records, development 1 (n = 40)", t4t["dev1"]["precision"], t4t["dev1"]["wilson95"], "dev"),
        ("Table records, development 2 (n = 40)", t4t["dev2"]["precision"], t4t["dev2"]["wilson95"], "dev"),
        ("Table records, acceptance (n = 50)", t4t["final"]["precision"], t4t["final"]["wilson95"], "acc"),
        ("Table records, expert (n = 50)", h["t4_tables"]["precision_human"], h["t4_tables"]["precision_human_wilson95"], "exp"),
        ("Text records (LLM), before guards (n = 50)", t4l["round1"]["precision"], t4l["round1"]["wilson95"], "dev"),
        ("Text records (LLM), after guards (n = 50)", t4l["round2"]["precision"], t4l["round2"]["wilson95"], "acc"),
    ]
    col = {"dev": OKABE[7], "acc": OKABE[4], "exp": OKABE[5]}
    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    for i, (lab, p_, ci, k) in enumerate(rows[::-1]):
        ax.errorbar(p_, i, xerr=[[p_ - ci[0]], [ci[1] - p_]], fmt="o", color=col[k], ms=5, capsize=2.5, lw=1.0)
        ax.text(1.035, i, f"{p_:.2f}", va="center", ha="left", fontsize=8)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows[::-1]])
    ax.set_xlim(0.40, 1.16), ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel("Precision (95% Wilson interval)")
    ax.tick_params(axis="y", length=0)
    for k, lab in [("dev", "AI review, development round"), ("acc", "AI review, acceptance round"), ("exp", "Expert review")]:
        ax.plot([], [], "o", color=col[k], label=lab, ms=5)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.42, 1.16))
    fig.subplots_adjust(top=0.86)
    save(fig, 10, "human_verification")


def fig_prisma() -> None:
    """PRISMA 2020 flow from the recorded counts only. Blank cells of the source diagram are not filled."""
    fig, ax = plt.subplots(figsize=(8.8, 8.4))
    ax.set_xlim(0, 16.2), ax.set_ylim(0, 15.2), ax.axis("off")

    def box(x, y, w, h, text, fc, ec="#333333"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=fc, ec=ec, lw=0.8))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=7.4, linespacing=1.35)

    def arrow(x1, y1, x2, y2):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=9,
                                     lw=0.8, color="#555555", shrinkA=0, shrinkB=0))

    box(0.25, 12.5, 7.2, 2.2,
        "Records from databases (n = 24,297)\n"
        "Web of Science, 6810    CAB Abstracts, 5937\n"
        "Global Health, 4511    Embase, 3565\n"
        "MEDLINE, 3474", "#EAF3FA")
    box(8.6, 12.5, 7.2, 2.2,
        "Records from other sources\n"
        "Citation searching, n = 5\n"
        "Grey literature, n = 15\n"
        "Total: not reported", "#FFF8E8", "#C47B00")
    box(8.6, 10.15, 7.2, 2.05,
        "Removed before screening (n = 14,329)\n"
        "Duplicates, manual, n = 3\n"
        "Duplicates, Covidence, n = 14,326\n"
        "Automation tools, n = 0\n"
        "Other reasons: not reported", "#F7F7F7")
    box(0.25, 8.55, 7.2, 1.25, "Titles and abstracts screened\nn = 9968", "#EAF3FA")
    box(8.6, 8.55, 7.2, 1.25, "Excluded at screening\nn = 6967", "#F7F7F7")
    box(0.25, 6.15, 7.2, 1.25, "Full texts sought and assessed\nn = 3001", "#EAF3FA")
    box(8.6, 4.85, 7.2, 2.55,
        "Excluded at full text (n = 517)\n"
        "Not related to food, 273     Feed, 14\n"
        "Full text not available, 156\n"
        "Language other than English or French, 63\n"
        "Paywalled, 9     Wrong outcomes, 2", "#F7F7F7")
    box(0.25, 1.15, 7.2, 1.35, "Studies included from the databases\nn = 2484", "#E5F5EF", "#009E73")
    arrow(3.85, 12.5, 3.85, 9.8)
    arrow(3.85, 11.15, 8.6, 11.15)
    arrow(7.45, 9.17, 8.6, 9.17)
    arrow(3.85, 8.55, 3.85, 7.4)
    arrow(7.45, 6.77, 8.6, 6.77)
    arrow(3.85, 6.15, 3.85, 2.5)
    ax.text(0.2, 0.05, "2484 = 3001 − 517. The 5 + 15 records from other sources are not included in this total.",
            fontsize=7, style="italic", color="#555555")
    save(fig, 2, "prisma")


if __name__ == "__main__":
    for f in (fig1, fig2, fig3, fig4, fig5, fig6, fig7, fig8, fig9, fig10):
        f()
    (FIG / "figure_data.json").write_text(json.dumps(store, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
