"""T3 — Record review judgements and compute precision (Wilson 95% intervals).

Judgements were made by reading each mention in context (t3_show_review.py). Reviewer: AI assistant;
the judged CSVs keep a `human_check` column for confirmation by a human reviewer (§16).

Rule for elements: a salt or complex of the element (lead citrate, lead(II) ions) counts as the element;
a compound whose toxicity does not come from the element (zinc phosphide -> phosphine) does not.
For `lead_rejected` rows, `correct` means the rejection was right (the word is not the metal).
"""
from __future__ import annotations

import json
import math

import pandas as pd

from paths_v2 import REPORTS

REVIEWER = "AI assistant (pending human confirmation)"

ROUNDS = {
    "development": {
        "file": "t3_review_sample.csv",
        "seed": 13,
        "wrong": {
            "R032": "'the lead formulation' (pesticide dossier term), not the metal",
            "R039": "'lead' ends the block; the sentence continues 'lead to' (verb)",
            "R067": "'the lead formulation' (pesticide dossier term)",
            "R076": "'the lead formulation' (pesticide dossier term)",
            "R234": "'3-hydroxycarbofuran' inside '3-hydroxycarbofuran-7-phenol' (other metabolite)",
            "R124": "missed: 'Lead has been in use since antiquity' is the metal",
            "R127": "missed: 'one chemical (lead)' is the metal",
            "R128": "missed: 'translocation of lead to aerial plant parts' is the metal",
            "R130": "missed: 'contained lead in excess' is the metal",
            "R133": "missed: heading '5.1.2. Lead'",
            "R134": "missed: 'Lead-induced toxicity'",
            "R142": "missed: 'exhaust which releases lead'",
            "R144": "missed: 'shielded with lead' (metallic lead)",
            "R147": "missed: title 'Lead: a silent menace'",
            "R155": "missed: 'lead creates breaks in DNA'",
        },
        "notes": {"R024": "lead citrate (EM stain): lead compound, counted as lead"},
    },
    "acceptance": {
        "file": "t3_acceptance_sample.csv",
        "seed": 2026,
        "wrong": {
            "R176": "'15 Ac-DON' is 15-acetyl-deoxynivalenol, a different compound",
            "R233": "'zinc phosphide' (fumigant, toxicity from phosphine), not zinc",
            "R250": "'zeta-cypermethrin' is a distinct active substance",
            "R268": "'methiocarb sulfone phenol' is another metabolite",
            "R127": "missed: 'Lead entering the body is mostly stored in the bones'",
            "R152": "missed: 'limit of toxic lead to 0.1 mg/kg'",
        },
        "notes": {
            "R014": "lead citrate (EM stain): lead compound, counted as lead",
            "R190": "isotope-labelled TeA internal standard: identity is TeA",
            "R132": "'Devrinol 50 DF (not lead)': 'lead formulation' sense, rejection correct",
        },
    },
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(c - h, 3), round(c + h, 3)


def score(df: pd.DataFrame) -> dict:
    out = {}
    for sample, g in df.groupby("sample", sort=False):
        k, n = int((g["judgement"] == "correct").sum()), len(g)
        row = {"n": n, "correct": k, "proportion": round(k / n, 3), "wilson95": wilson(k, n)}
        if sample == "lead_doc":
            per_doc = g.groupby("doc_id")["judgement"].apply(lambda j: (j == "correct").all())
            kd, nd = int(per_doc.sum()), len(per_doc)
            any_ok = g.groupby("doc_id")["judgement"].apply(lambda j: (j == "correct").any())
            row.update({"docs": nd, "docs_all_mentions_correct": kd, "doc_precision": round(kd / nd, 3),
                        "doc_wilson95": wilson(kd, nd), "docs_at_least_one_correct": int(any_ok.sum())})
        out[sample] = row
    return out


def main() -> None:
    report = {}
    for name, r in ROUNDS.items():
        df = pd.read_csv(REPORTS / r["file"], encoding="utf-8-sig", keep_default_na=False)
        df["judgement"] = ["wrong" if i in r["wrong"] else "correct" for i in df["review_id"]]
        df["note"] = [r["wrong"].get(i) or r["notes"].get(i, "") for i in df["review_id"]]
        df["reviewer"] = REVIEWER
        df["human_check"] = ""
        df.to_csv(REPORTS / r["file"].replace(".csv", "_judged.csv"), index=False, encoding="utf-8-sig")
        report[name] = {"seed": r["seed"], "file": r["file"].replace(".csv", "_judged.csv"), "scores": score(df)}
    dev_docs = set(pd.read_csv(REPORTS / ROUNDS["development"]["file"], encoding="utf-8-sig").query("sample == 'lead_doc'")["doc_id"])
    acc_docs = set(pd.read_csv(REPORTS / ROUNDS["acceptance"]["file"], encoding="utf-8-sig").query("sample == 'lead_doc'")["doc_id"])
    report["acceptance"]["lead_docs_also_in_development"] = len(dev_docs & acc_docs)
    lead = report["acceptance"]["scores"]["lead_doc"]
    report["acceptance_criterion"] = {
        "criterion": "precision >= 0.95 on 50 documents tagged Lead",
        "doc_precision": lead["doc_precision"],
        "wilson95": lead["doc_wilson95"],
        "met": lead["doc_precision"] >= 0.95,
    }
    (REPORTS / "t3_review_scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
