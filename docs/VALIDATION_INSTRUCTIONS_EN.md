# Human validation instructions (English translation)

The blank workbooks in [`validation_templates/`](../validation_templates) carry their instructions in French
(sheet `Lisez-moi`). **The French originals are unchanged and remain the reference text.** This file is an English
rendering for reviewers who do not read French. Column names inside the workbooks are kept as they are
(`human_check`, `champ_errone`, `commentaire`, `decision`, `dans_classement`, `validated_by`, `validated_at`,
`n_elements_total`, `unit_id`).

Common rules to all workbooks:

* A reviewer fills the green columns only.
* `validated_by` and `validated_at` are filled on every row.
* **NR** ("not reported") is a correct value whenever the source does not give the information, for example a
  toxicological reference value (ADI, ARfD, NOAEL) has no food, so NR is right for the food field.
* Judge each record **against the PDF page cited**, not against what seems plausible.
* The published workbooks contain no data row: the sampled records are not distributed (they quote copyrighted
  source passages). The instructions below refer to the rows of the workbooks the reviewers received.
* Completed workbooks are not distributed with this repository. They are read back with
  `output/v2/code/read_validation_workbook.py` and scored with `score_human_checks.py` / `score_extraction.py`.

---

## 1. `Validation_T4_tableaux_v1.1_2026-10-09.xlsx` — table extraction, rule-set 1.1 (9 Oct 2026)

**Why.** The review of 8 Oct. showed that the food was missing for half of the MRLs and maximum levels. The rules
were corrected (product code of Annex I of Regulation 396/2005, row label, merged cell). Precision must be measured
again on a sample drawn *after* this correction.

**Blind review.** The AI's own judgement is not displayed. It is produced separately to measure agreement.

* Sheet `A_aleatoire_50`: 50 records drawn at random among all valid table records. This is the precision
  measurement that will be published.
* Sheet `B_aliments_LMR_20`: 20 MRLs / maximum levels whose food comes from the new rules (targeted check).

For each row, open the PDF at the indicated page and enter `human_check`:

* **VRAI** (true) = substance, food, variable, statistic, value and unit are all correct;
* **FAUX** (false) = at least one field is wrong or missing although the table gives it. Say which one in `commentaire`.

A toxicological reference value (ADI, ARfD, NOAEL…) has no food: NR is correct there.
Fill `validated_by` and `validated_at` on every row.

## 2. `Validation_aveugle_LLM_50.xlsx` — blind validation of LLM text extraction

(Manuscript revision Foods-4763513, comments R1-C2/C3, R2-1, R3-1.)

This workbook is identical for the two reviewers. **Fill it alone**, without consulting the other reviewer or any AI
judgement. The 50 records were drawn at random (seed 20261211) among valid LLM records never judged before.

For each row read `source_passage` (and open the PDF at the indicated page if needed), then enter `human_check`:

* **VRAI** = substance, food, population, variable, statistic, value, unit and effect are all correct **and** have the
  meaning that the passage gives them (example: an intake estimate is not an ADI; an MRL is not a TDI);
* **FAUX** = at least one field is wrong, or missing although the passage gives it. Name the field in `champ_errone`.

NR is correct when the passage does not give the information (example: no food for an ADI).
Fill `validated_by` and `validated_at` on every row.

## 3. `Validation_aveugle_tableaux_v1.1_complement_regions.xlsx` — blind complement, "caption-region" tables

(Revision comment R1-C11.) Complements workbook 1 (which has only 14 `table_region` records in sheet A):
16 valid `table_region` records drawn at random (seed 20261211), never judged before.

Same instructions as workbook 1: open the PDF at the indicated page; **VRAI** if all fields are correct, **FAUX**
otherwise (name the field in `champ_errone`). A toxicological reference value has no food: NR is correct there.

## 4. `Validation_correspondances_a_confirmer_27.xlsx` — analyte matches still to be confirmed

(Revision comment R1-C4.) Canadian analyte → dictionary matches that remained "to be confirmed".
The chemical identity of these 27 analytes was already confirmed on 7 Oct. 2026. What remains is to decide whether the
analyte of the master file can stand for the dictionary substance (examples: "dimethoate + omethoate" for dimethoate;
free base / salt; metabolite).

* `decision`: **OUI** (yes) = match accepted; **NON** (no) = match rejected (the substance will be ranked with the US
  estimate or declared non-prioritisable).
* `dans_classement` = OUI flags the 10 substances present in the final ranking (handle these first).

Fill `validated_by` and `validated_at` on every row.

## 5. `Validation_rappel_recall.xlsx` — measuring recall (what the pipeline missed)

(Revision comment R3-2.) **The pipeline output is not shown: do not look at the extracted records before you have
finished.**

* Sheet `Tableaux_30`: 30 tables drawn at random (seed 20261211) among those the extractor went through and that contain a unit.
* Sheet `Passages_30`: 30 passages drawn at random among the 470 passages sent to the LLM (50 documents).

For each unit (table or passage):

1. Open the PDF at the indicated page (the displayed text helps to locate the unit; it may be badly split).
2. In sheet `Elements`, list **every eligible piece of evidence**: one chemical substance + one variable of the schema
   (concentration, MRL, ADI, NOAEL, EDI, critical effect…) + its value and unit (or the effect for a qualitative
   variable). One row per value. Copy the `unit_id` of the unit. For a large table list at most 15 elements and give
   the estimated total in `n_elements_total`.
3. In the sheet of the unit, fill `n_elements_total` (0 if the unit contains no eligible element).

Do **not** list: method values (LOD, LOQ, recovery rates), non-food data (blood, soil, water), in-vitro studies.

## 6. `Verification_portes_LLM.xlsx` — targeted check of "gate-opening" LLM records

(Revision comment R1-C2.) **Not blind, and outside the precision estimate.** These are LLM records that alone open
one gate of hazard identification: without them the substance would lose an identification gate and would no longer be
ranked.

For each row: **VRAI** if the record is correct and has the meaning stated by its variable; **FAUX** otherwise.
Watch for errors of meaning: an intake estimate (EDI) labelled ADI is FAUX.
