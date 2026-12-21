# Release checklist — v1.0.1

Status: **v1.0.0 was published on 2026-12-20 (GitHub release and Zenodo deposit) and is withdrawn**: its validation workbooks
still contained the records sampled for validation. **v1.0.1** replaces it, with blank templates and an unchanged methodology.

## To be confirmed by the authors before publication
- [ ] **Author names and order** as in `CITATION.cff` / `.zenodo.json` (Rabhi, Atia, Beaudry, Quessy) match the manuscript.
- [ ] **Affiliations.** Rabhi, Beaudry and Quessy: Faculté de médecine vétérinaire, Université de Montréal (as in the original metadata). The record has **no
      affiliation for Atia**: add the one he wants to appear.
- [ ] **ORCID iDs.** None is recorded: they could not be verified from public sources and were not guessed. Add `orcid: "https://orcid.org/0000-0000-0000-0000"` in
      `CITATION.cff` and `"orcid": "0000-0000-0000-0000"` in `.zenodo.json` for each author who has one.
- [ ] **`date-released`** in `CITATION.cff` (currently the date of the original metadata) set to the actual release date.
- [ ] **Reference to the article.** When the article is published, replace `preferred-citation` (status `submitted`) by the final reference and add a
      `related_identifiers` entry (`isSupplementTo`) with its DOI in `.zenodo.json`. Never add a DOI that does not exist yet.
- [ ] **Licences.** Code Apache-2.0 (with `NOTICE`); templates and documentation CC BY 4.0. Zenodo accepts one licence per record; Apache-2.0 is declared and the CC BY 4.0 scope is stated in the description.
      Confirm this is the intended presentation, or split the templates into a separate record.
- [ ] **Corpus statement.** `data/research_corpus_manifest.csv` is empty. Decide whether to publish the checksum inventory (identifiers, checksums, optionally file names) of the
      2,458-document corpus, using `python ingest.py --inventory ... [--no-filenames]`.
- [ ] **Third-party material.** Confirm that the demonstration manifest (metadata only) is acceptable to publish; review `docs/DATA_AVAILABILITY.md`.
- [ ] **CI green** on the default branch (Python 3.12 and 3.13), then merge `improve/reproducibility-fair`.

## Steps once approved
1. Merge the branch, update the points above, run `python -m pytest tests` and `cffconvert --validate`.
2. Tag `v1.0.1` and create the GitHub release (Zenodo's GitHub integration deposits it; the DOI is minted at that moment).
3. Put the minted DOI into the article's data-availability statement and into `CITATION.cff` (`identifiers`) in the next commit.
