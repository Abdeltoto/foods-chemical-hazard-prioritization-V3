"""T4a — Score the reviews of table-extracted records.

A record is correct only if substance, food, population, variable, statistic, value and unit are all right
(§5: a correct value attached to the wrong food or substance is an error). NR is not an error.

Rounds:
  dev1   t4_table_review_sample.csv      drawn before the last rule changes (used to tune rules)
  dev2   t4_table_acceptance_sample.csv  idem
  final  t4_table_acceptance_final.csv   drawn after the last rule change of the measured version

Output: reports/t4_table_review_scores.json, reports/<sample>_judged.csv
Reviewer: AI assistant; human confirmation pending (column human_check left empty).
"""
from __future__ import annotations

import json
import math

import pandas as pd

from paths_v2 import REPORTS

ROUNDS = {
    "dev1": ("t4_table_review_sample.csv", {
        0: "row is BjF; substance read as the PAH group",
        1: "row is Aflatoxin B2 (missing from the dictionary); read as the aflatoxin group",
        2: "value is the ADI column of a THQ table, read as EDI",
        7: "value is the ADI column of a THQ table, read as EDI",
        8: "food: crab flesh read as meat",
        13: "value is the ADI column of a THQ table, read as EDI",
        24: "concentration range read as MRL (broken header)",
        31: "'DON +' (sum with derivatives), LB/UB column unclear",
        32: "row is 5MCh; substance read as the PAH group",
        36: "row is DBalP; substance read as the PAH group",
    }),
    "dev2": ("t4_table_acceptance_sample.csv", {
        7: "food: crab flesh read as meat",
        11: "row is 'Light PAHs'; group from the column header",
        12: "TeA (tenuazonic acid) read as the food 'tea'",
        20: "row is BaA; substance read as the PAH group",
        22: "row is BcFl; substance read as the PAH group",
        26: "header names Aflatoxin B2 in a separate cell; read as the group",
        28: "statistic P95 not verifiable from the header",
        32: "row is BkF; substance read as the PAH group",
    }),
    "final": ("t4_table_acceptance_final.csv", {
        0: "broken region header; column meaning not verifiable",
        11: "column order unclear (n, mean, max, min?); statistic not verifiable",
        14: "zeta-cypermethrin read as cypermethrin",
        20: "'Butter cookies' read as butter (dairy)",
        37: "column is sweet spring tangelo; food_raw taken as 'peach' from the caption",
        45: "column is loquat; food_raw taken as 'peach' from the caption",
        46: "'Maximum (residue) level' is a limit (ML), read as concentration max",
    }),
}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(c - h, 3), round(c + h, 3)]


def main() -> None:
    out = {}
    for name, (fname, wrong) in ROUNDS.items():
        s = pd.read_csv(REPORTS / fname, encoding="utf-8-sig", dtype=str).reset_index(drop=True)
        s["review_index"] = range(len(s))
        s["correct"] = [i not in wrong for i in s["review_index"]]
        s["review_note"] = [wrong.get(i, "") for i in s["review_index"]]
        s["reviewer"] = "AI assistant (pending human confirmation)"
        s["human_check"] = ""
        s.to_csv(REPORTS / fname.replace(".csv", "_judged.csv"), index=False, encoding="utf-8-sig")
        k, n = int(s["correct"].sum()), len(s)
        by_src = {src: f"{int(g['correct'].sum())}/{len(g)}" for src, g in s.groupby("source_type")}
        out[name] = {"file": fname, "n": n, "correct": k, "precision": round(k / n, 3), "wilson95": wilson(k, n),
                     "by_source_type": by_src}
    (REPORTS / "t4_table_review_scores.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
