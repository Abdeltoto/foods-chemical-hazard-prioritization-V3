#!/usr/bin/env python3
"""Maintainer tool: assemble data/demo_manifest.csv.

Bibliographic fields of DOI-identified documents are read from Crossref (not typed). The fields that
only a curator can establish - hazard category, the licence statement actually read, the licence
evidence and the download policy - are listed below, one entry per document, with the date the
licence was checked. Checksums, T1 identifiers and retrieval dates are NOT set here: they are written
by `python ingest.py --manifest data/demo_manifest.csv --update-manifest` at download time.

Re-running this script overwrites the curated columns; run ingest afterwards to restore checksums.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ingestion.registry import NR, empty_row, validate_row, write_manifest  # noqa: E402
from ingestion.sources import crossref_lookup, permission_from_spdx, spdx_from_url  # noqa: E402

CHECKED = "licence checked 2026-12-19"
CC = "https://creativecommons.org/licenses/"
MDPI = "licence statement in the article (Europe PMC full-text XML, element license) and Crossref licence URL agree: CC BY 4.0"
NATURE = "licence statement in the article (Europe PMC full-text XML): Creative Commons Attribution 4.0; Crossref licence URL agrees"

# (doc_key, doi, hazard, pdf_url, evidence)
JOURNAL = [
    ("DEMO-001", "10.3390/nu13124450", "mycotoxin;dietary_exposure", "https://www.mdpi.com/2072-6643/13/12/4450/pdf", MDPI),
    ("DEMO-002", "10.1038/s41598-020-64295-8", "mycotoxin;dietary_exposure", "https://www.nature.com/articles/s41598-020-64295-8.pdf", NATURE),
    ("DEMO-003", "10.1371/journal.pone.0217990", "metal_element;dietary_exposure",
     "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0217990&type=printable",
     "licence statement in the article (Europe PMC full-text XML): PLOS open access, Creative Commons Attribution; Crossref licence URL agrees"),
    ("DEMO-004", "10.3390/foods12061204", "metal_element;dietary_exposure", "https://www.mdpi.com/2304-8158/12/6/1204/pdf", MDPI),
    ("DEMO-005", "10.1038/s41598-021-89204-5", "pesticide;dietary_exposure", "https://www.nature.com/articles/s41598-021-89204-5.pdf", NATURE),
    ("DEMO-006", "10.3390/molecules27228072", "pesticide;dietary_exposure", "https://www.mdpi.com/1420-3049/27/22/8072/pdf", MDPI),
    ("DEMO-007", "10.3390/foods12020346", "process_contaminant", "https://www.mdpi.com/2304-8158/12/2/346/pdf", MDPI),
    ("DEMO-008", "10.3390/foods14234165", "pfas;dietary_exposure", "https://www.mdpi.com/2304-8158/14/23/4165/pdf", MDPI),
    ("DEMO-011", "10.3390/foods15203734", "food_additive;metal_element;dietary_exposure", "https://www.mdpi.com/2304-8158/15/20/3734/pdf", MDPI),
    ("DEMO-012", "10.14252/foodsafetyfscj.d-22-00003", "metal_element;dietary_exposure", NR,
     "licence statement in the article (Europe PMC full-text XML): CC BY 4.0; Crossref has no licence element for this article"),
    ("DEMO-013", "10.1371/journal.pone.0341825", "food_additive;dietary_exposure",
     "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0341825&type=printable",
     "licence statement in the article (Europe PMC full-text XML): PLOS open access, Creative Commons Attribution; Crossref licence URL agrees"),
]
# EFSA Journal: licence read from the Europe PMC record (field `license` = "cc by-nd"); Crossref carries no licence element.
# EFSA/Wiley pages answer automated requests with a bot challenge, so these two are link-only.
EFSA = [
    ("DEMO-009", "10.2903/j.efsa.2020.6223", "pfas;toxicological_reference_value", "PMC7507523",
     "EFSA Panel on Contaminants in the Food Chain (CONTAM)"),
    ("DEMO-010", "10.2903/j.efsa.2020.6113", "mycotoxin;toxicological_reference_value", "PMC10464718",
     "EFSA Panel on Contaminants in the Food Chain (CONTAM)"),
]


def base(**kw):
    r = empty_row()
    r.update(kw)
    r["source_type"] = "manifest"
    return r


# Crossref has no licence element for this article; the licence was read in the article itself (see evidence).
LICENSE_FALLBACK = {"DEMO-012": CC + "by/4.0/"}


def journal_row(key, doi, hazard, pdf, evidence):
    m = crossref_lookup(doi, "atia@biena.ca")
    time.sleep(1.0)
    if m["license_url"] == NR and key in LICENSE_FALLBACK:
        m["license_url"] = LICENSE_FALLBACK[key]
    spdx = spdx_from_url(m["license_url"])
    perm, cond = permission_from_spdx(spdx)
    r = base(doc_key=key, title=m["title"], authors=m["authors"], year=m["year"], doi=m["doi"],
             official_url=f"https://doi.org/{m['doi']}", pdf_url=pdf if pdf != NR else m["pdf_url"],
             document_type="journal_article", hazard_category=hazard, source_org=m["source_org"],
             license=spdx, license_url=m["license_url"], license_evidence=f"{evidence}; {CHECKED}",
             redistribution_permission=perm, redistribution_conditions=cond,
             download_policy="auto" if (pdf != NR or m["pdf_url"] != NR) else "manual")
    if r["pdf_url"] == NR:
        r["notes"] = "no direct PDF link in Crossref; add pdf_url after checking the publisher site"
    return r


def efsa_row(key, doi, hazard, pmcid, author):
    m = crossref_lookup(doi, "atia@biena.ca")
    time.sleep(1.0)
    return base(doc_key=key, title=m["title"], authors=author, year=m["year"], doi=m["doi"],
                official_url=f"https://doi.org/{m['doi']}", document_type="regulatory_report", hazard_category=hazard,
                source_org="European Food Safety Authority (EFSA Journal)", license="CC-BY-ND-4.0",
                license_url=CC + "by-nd/4.0/",
                license_evidence=f"Europe PMC record {pmcid}: licence field 'cc by-nd' (EFSA Journal open access); Crossref has no licence element; {CHECKED}",
                redistribution_permission="yes_with_conditions",
                redistribution_conditions="attribution; unmodified copies only (no derivatives)",
                download_policy="manual",
                notes="official site answers automated requests with a bot challenge: open the DOI link in a browser and save the PDF; "
                      "then import with `python ingest.py --source <folder>`")


OTHER = [
    base(doc_key="DEMO-014", title="Evaluation of certain contaminants in food: ninety-third report of the Joint FAO/WHO Expert Committee on Food Additives (WHO Technical Report Series, No. 1040)",
         authors="Joint FAO/WHO Expert Committee on Food Additives (JECFA)", year="2023", doi=NR,
         official_url="https://inchem.org/documents/jecfa/jecmono/v1040je01.pdf",
         pdf_url="https://inchem.org/documents/jecfa/jecmono/v1040je01.pdf", document_type="regulatory_report",
         hazard_category="mycotoxin;toxicological_reference_value;dietary_exposure",
         source_org="World Health Organization; Food and Agriculture Organization of the United Nations",
         license="CC-BY-NC-SA-3.0-IGO", license_url=CC + "by-nc-sa/3.0/igo/",
         license_evidence=f"licence statement printed on page 4 of the document (ISBN 978-92-4-006845-2); {CHECKED}",
         redistribution_permission="yes_with_conditions", redistribution_conditions="attribution; non-commercial use only; share-alike; WHO/FAO endorsement not implied",
         download_policy="auto", notes="covers trichothecenes T-2 and HT-2 (group ARfD and TDI)"),
    base(doc_key="DEMO-015", title="Safety evaluation of certain contaminants in food: prepared by the ninety-first meeting of the Joint FAO/WHO Expert Committee on Food Additives (JECFA) (WHO Food Additives Series, No. 82)",
         authors="Joint FAO/WHO Expert Committee on Food Additives (JECFA)", year="2023", doi=NR,
         official_url="https://inchem.org/documents/jecfa/jecmono/v82je01.pdf",
         pdf_url="https://inchem.org/documents/jecfa/jecmono/v82je01.pdf", document_type="regulatory_report",
         hazard_category="metal_element;mycotoxin;toxicological_reference_value;dietary_exposure",
         source_org="World Health Organization; Food and Agriculture Organization of the United Nations",
         license="CC-BY-NC-SA-3.0-IGO", license_url=CC + "by-nc-sa/3.0/igo/",
         license_evidence=f"licence statement printed on page 4 of the document (ISBN 978-92-4-006076-0); {CHECKED}",
         redistribution_permission="yes_with_conditions", redistribution_conditions="attribution; non-commercial use only; share-alike; WHO/FAO endorsement not implied",
         download_policy="auto", notes="362 pages: cadmium dietary exposure, ergot alkaloids, previous cargoes; the longest document of the demonstration corpus"),
    base(doc_key="DEMO-016", title="Action Levels for Lead in Processed Food Intended for Babies and Young Children: Guidance for Industry",
         authors="U.S. Food and Drug Administration (Human Foods Program)", year="2025", doi=NR,
         official_url="https://www.fda.gov/regulatory-information/search-fda-guidance-documents/guidance-industry-action-levels-lead-processed-food-intended-babies-and-young-children",
         pdf_url="https://www.fda.gov/media/164684/download", document_type="guidance",
         hazard_category="metal_element", source_org="U.S. Food and Drug Administration",
         license="US-Gov-PD", license_url="https://www.fda.gov/about-fda/about-website/website-policies",
         license_evidence=f"FDA website policies, section 'Linking to or Copying Information on the FDA Website': content not copyrighted and in the public domain unless otherwise noted; the document carries no contrary notice; {CHECKED}",
         redistribution_permission="yes", redistribution_conditions="none (credit appreciated, not required)",
         download_policy="auto", notes="docket FDA-2022-D-0278"),
    base(doc_key="DEMO-017", title="Acrylamide in selected foods - April 1, 2013, to March 31, 2015: food chemistry - targeted surveys - final report",
         authors="Canadian Food Inspection Agency", year="2026", doi=NR,
         official_url="https://publications.gc.ca/site/eng/9.960376/publication.html",
         pdf_url="https://publications.gc.ca/collections/collection_2026/acia-cfia/A104-699-2026-eng.pdf",
         document_type="technical_report", hazard_category="process_contaminant",
         source_org="Canadian Food Inspection Agency (Government of Canada)",
         license="LicenseRef-GoC-Terms-NonCommercial", license_url="https://www.canada.ca/en/transparency/terms.html",
         license_evidence=f"the document carries a Crown copyright notice only; the Government of Canada Terms and Conditions permit reproduction for non-commercial purposes with the original title, author and URL cited and an accuracy check; commercial reproduction needs written permission; {CHECKED}",
         redistribution_permission="yes_with_conditions",
         redistribution_conditions="non-commercial reproduction only; cite full title, author and original URL; verify accuracy; Canada wordmark and symbols excluded",
         download_policy="manual", notes="year is the catalogue copyright year (2026); the survey covers 2013-2015. Automated retrieval returns an HTML 'archived information' page; "
                                       "open the official URL, follow 'Continue to publication' and save the PDF. Issued by CFIA with Health Canada Bureau of Chemical Safety review; "
                                       "no Health Canada-authored PDF with a verifiable licence was found"),
]


def main() -> None:
    rows = [journal_row(*j) for j in JOURNAL] + [efsa_row(*e) for e in EFSA] + OTHER
    rows.sort(key=lambda r: r["doc_key"])
    bad = False
    for r in rows:
        for p in validate_row(r):
            print(f"{r['doc_key']}: {p}", file=sys.stderr)
            bad = True
    write_manifest(rows, REPO / "data" / "demo_manifest.csv")
    print(f"wrote {len(rows)} rows")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
