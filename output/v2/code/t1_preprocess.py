"""T1 — Lecture des PDF : pages, blocs de texte et cellules de tableaux.

En trois temps :
  1. process_pdf lit chaque PDF une fois (PyMuPDF) et range le brut en cache.
  2. postprocess_doc classe les blocs (corps, titre, légende, en-tête) et
     rattache à chaque tableau la légende la plus proche.
  3. merge_outputs réunit tous les documents, repère les doublons et écrit
     blocks.parquet, pages.parquet, tables.parquet et documents.csv.

Un bloc garde toujours sa page et sa position : on peut retrouver le passage
dans le PDF d'origine.

Fichiers écrits dans output/v2/data :
  blocks.parquet   un bloc de texte : document, page, position, texte, rôle
  pages.parquet    une page : texte sans en-tête ni pied de page
  tables.parquet   une cellule de tableau : tableau, page, ligne, colonne, légende
  documents.csv    un PDF : type, agence, doublon, besoin de reconnaissance optique
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from paths_v2 import CACHE, CORPUS, DATA, REPORTS, ROOT

CACHE_VERSION = "t1-v2"
# Bande du haut et du bas de la page (9 %) où l'on cherche les en-têtes et pieds de page.
ZONE = 0.09
CAPTION_RE = re.compile(
    r"^\s*(?i:supplementary\s+)?(?i:table|tab\.|tableau|fig\.?|figure)\s*S?\d+(?:\.\d+)?[A-Za-z]?\b(?!\s+(?!cont)[a-z])"
)
NUMBERED_HEADING_RE = re.compile(r"^\s*(?:\d+(?:\.\d+){0,3}\.?|[IVX]{1,5}\.)\s+[A-Z]")
PAGE_NUM_RE = re.compile(r"^\W*(?:page\s*)?\d{1,4}(?:\s*(?:of|/|sur|de)\s*\d{1,4})?\W*$", re.I)


def doc_id_for(rel_path: str) -> str:
    """Identifiant stable du fichier, tiré de son chemin. Le même PDF garde le même id."""
    return "D" + hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:10]


def normalize(text: str) -> str:
    """Met le texte à plat : césures recollées, retours à la ligne remplacés par des espaces."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("\u00ad", "")
    t = re.sub(r"(\w)-\n(?=[a-z])", r"\1", t)
    t = t.replace("\n", " ")
    return re.sub(r"\s+", " ", t).strip()


def repeat_key(norm: str) -> str:
    """Signature d'un texte répété. Les numéros de page deviennent « # », pour que
    « Page 3 » et « Page 12 » comptent comme le même en-tête."""
    return re.sub(r"\d+", "#", norm.lower())[:80]


def process_pdf(pdf_path: str, doc_id: str, rel_path: str) -> dict:
    """Lit un PDF et écrit trois caches bruts : blocs, cellules de tableaux, pages.

    Ne classe pas encore le texte. Si ce PDF a déjà été lu avec la même version
    du parseur, on reprend le cache et on ne rouvre pas le fichier.
    """
    import fitz

    cache_meta = CACHE / f"{doc_id}.json"
    if cache_meta.exists():
        meta = json.loads(cache_meta.read_text(encoding="utf-8"))
        if meta.get("cache_version") == CACHE_VERSION:
            return meta

    t0 = time.time()
    meta = {
        "cache_version": CACHE_VERSION,
        "doc_id": doc_id,
        "pdf_name": Path(pdf_path).name,
        "rel_path": rel_path,
        "error": "",
    }
    blocks: list[dict] = []
    cells: list[dict] = []
    pages: list[dict] = []
    try:
        raw = Path(pdf_path).read_bytes()
        meta["sha1_bytes"] = hashlib.sha1(raw).hexdigest()
        doc = fitz.open(stream=raw, filetype="pdf")
        meta["n_pages"] = doc.page_count
        meta["encrypted"] = bool(doc.is_encrypted)
        md = doc.metadata or {}
        meta["pdf_title"] = (md.get("title") or "").strip()[:300]
        meta["pdf_author"] = (md.get("author") or "").strip()[:300]
        meta["pdf_producer"] = (md.get("producer") or "").strip()[:200]

        for pno in range(doc.page_count):
            page = doc[pno]
            h = page.rect.height or 1.0
            n_images = len(page.get_images(full=False))
            # "dict" donne les blocs dans l'ordre de lecture, avec police et position.
            try:
                d = page.get_text("dict", sort=True)
            except Exception as exc:  # noqa: BLE001
                d = {"blocks": []}
                meta["error"] += f"p{pno+1}:dict:{str(exc)[:60]};"
            bidx = 0
            for b in d.get("blocks", []):
                # type 0 = texte. Les images et les traits sont laissés de côté ici.
                if b.get("type") != 0:
                    continue
                lines_txt = []
                sizes = Counter()
                bold_chars = 0
                n_chars = 0
                for ln in b.get("lines", []):
                    span_txt = []
                    for sp in ln.get("spans", []):
                        s = sp.get("text", "")
                        if not s:
                            continue
                        span_txt.append(s)
                        k = len(s.strip())
                        n_chars += k
                        sizes[round(float(sp.get("size", 0)), 1)] += k
                        if int(sp.get("flags", 0)) & 16 or "bold" in str(sp.get("font", "")).lower():
                            bold_chars += k
                    if span_txt:
                        lines_txt.append("".join(span_txt))
                text_raw = "\n".join(lines_txt).strip()
                if not text_raw:
                    continue
                x0, y0, x1, y1 = b.get("bbox", (0, 0, 0, 0))
                blocks.append({
                    "doc_id": doc_id,
                    "page": pno + 1,
                    "block_no": bidx,
                    "x0": round(x0, 1), "y0": round(y0, 1),
                    "x1": round(x1, 1), "y1": round(y1, 1),
                    "page_height": round(h, 1),
                    "text_raw": text_raw,
                    "text_norm": normalize(text_raw),
                    # Taille la plus fréquente et part de gras : servent ensuite à reconnaître un titre.
                    "font_size": max(sizes, key=sizes.get) if sizes else 0.0,
                    "bold_frac": round(bold_chars / n_chars, 3) if n_chars else 0.0,
                    "n_chars": n_chars,
                    # Vrai si le bloc touche la bande du haut ou du bas de la page.
                    "in_margin_zone": bool(y0 < ZONE * h or y1 > (1 - ZONE) * h),
                })
                bidx += 1

            # Tableaux dessinés avec des traits. Chaque cellule est une ligne du cache.
            n_tables = 0
            try:
                found = page.find_tables()
                for ti, tab in enumerate(found.tables):
                    rows = tab.extract() or []
                    n_rows = len(rows)
                    n_cols = max((len(r) for r in rows), default=0)
                    filled = sum(1 for r in rows for c in r if c not in (None, ""))
                    total = sum(len(r) for r in rows) or 1
                    table_id = f"{doc_id}_p{pno+1}_t{ti+1}"
                    tb = tab.bbox
                    n_tables += 1
                    for ri, r in enumerate(rows):
                        for ci, c in enumerate(r):
                            cells.append({
                                "table_id": table_id,
                                "doc_id": doc_id,
                                "page": pno + 1,
                                "table_index": ti + 1,
                                "row": ri,
                                "col": ci,
                                "is_header_row": ri == 0,
                                "text_raw": "" if c is None else str(c),
                                "text_norm": "" if c is None else normalize(str(c)),
                                "n_rows": n_rows,
                                "n_cols": n_cols,
                                "fill_frac": round(filled / total, 3),
                                "tx0": round(tb[0], 1), "ty0": round(tb[1], 1),
                                "tx1": round(tb[2], 1), "ty1": round(tb[3], 1),
                            })
            except Exception as exc:  # noqa: BLE001
                meta["error"] += f"p{pno+1}:tables:{str(exc)[:60]};"

            pages.append({
                "doc_id": doc_id,
                "page": pno + 1,
                "n_images": n_images,
                "n_tables": n_tables,
            })
        doc.close()
    except Exception as exc:  # noqa: BLE001
        meta["error"] += f"open:{str(exc)[:200]}"

    meta["seconds_extract"] = round(time.time() - t0, 2)
    pd.DataFrame(blocks).to_parquet(CACHE / f"{doc_id}_blocks_raw.parquet", index=False)
    pd.DataFrame(cells).to_parquet(CACHE / f"{doc_id}_cells_raw.parquet", index=False)
    pd.DataFrame(pages).to_parquet(CACHE / f"{doc_id}_pages_raw.parquet", index=False)
    cache_meta.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def postprocess_doc(doc_id: str) -> dict:
    """Classe les blocs déjà extraits et fabrique le texte propre de chaque page.

    Cette étape est rapide et toujours refaite : on peut changer les règles de
    classement sans relire les PDF.
    """
    meta = json.loads((CACHE / f"{doc_id}.json").read_text(encoding="utf-8"))
    blocks = pd.read_parquet(CACHE / f"{doc_id}_blocks_raw.parquet").to_dict("records")
    cells = pd.read_parquet(CACHE / f"{doc_id}_cells_raw.parquet").to_dict("records")
    pages = pd.read_parquet(CACHE / f"{doc_id}_pages_raw.parquet").to_dict("records")

    _classify_blocks(blocks)
    _attach_captions(cells, blocks)
    page_df = _page_rows(pages, blocks)

    meta["n_blocks"] = len(blocks)
    meta["n_table_cells"] = len(cells)
    meta["n_tables"] = int(sum(p["n_tables"] for p in pages))
    meta["n_chars_clean"] = int(page_df["n_chars_clean"].sum()) if len(page_df) else 0
    meta["n_pages_textless"] = int((page_df["n_chars_clean"] < 20).sum()) if len(page_df) else 0
    meta["n_pages_image_only"] = int(((page_df["n_chars_clean"] < 20) & (page_df["n_images"] > 0)).sum()) if len(page_df) else 0
    head = " ".join(page_df.sort_values("page")["clean_text"].tolist())[:6000] if len(page_df) else ""
    meta["head_text"] = head
    meta["language"] = detect_language(" ".join(page_df["clean_text"].tolist())[:20000] if len(page_df) else "")
    fp_src = re.sub(r"[^a-z0-9]", "", head.lower())[:2000]
    meta["text_fingerprint"] = hashlib.sha1(fp_src.encode()).hexdigest() if len(fp_src) >= 500 else ""
    full_src = re.sub(r"[^a-z0-9]", "", " ".join(page_df.sort_values("page")["clean_text"].tolist()).lower()) if len(page_df) else ""
    meta["fulltext_fingerprint"] = hashlib.sha1(full_src.encode()).hexdigest() if len(full_src) >= 500 else ""

    pd.DataFrame(blocks).to_parquet(CACHE / f"{doc_id}_blocks.parquet", index=False)
    pd.DataFrame(cells).to_parquet(CACHE / f"{doc_id}_cells.parquet", index=False)
    page_df.to_parquet(CACHE / f"{doc_id}_pages.parquet", index=False)
    return meta


LANG_WORDS = {
    "en": {"the", "and", "of", "with", "for", "were", "was", "this", "that", "from"},
    "fr": {"les", "des", "et", "dans", "pour", "une", "sur", "est", "aux", "par"},
    "de": {"und", "der", "die", "das", "mit", "von", "für", "nicht", "ist", "werden"},
    "es": {"los", "las", "del", "para", "con", "una", "por", "que", "como", "más"},
    "it": {"della", "delle", "degli", "per", "con", "una", "sono", "nel", "che", "alla"},
    "pt": {"dos", "das", "para", "com", "uma", "não", "pelo", "pela", "são", "em"},
}


def detect_language(text: str) -> str:
    """Langue probable d'après quelques mots très fréquents. « NR » s'il y a trop peu de texte."""
    words = re.findall(r"[a-zà-ÿß]+", text.lower())
    if len(words) < 50:
        return "NR"
    c = Counter(words)
    scores = {lang: sum(c[w] for w in ws) for lang, ws in LANG_WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 0.02 * len(words) else "other"


def _classify_blocks(blocks: list[dict]) -> None:
    """Donne à chaque bloc un rôle : corps, titre, légende ou en-tête/pied de page.

    Un texte des marges qui revient sur au moins 30 % des pages (et au moins 3)
    est un en-tête ou un pied de page. Un titre est court, ne finit pas par un
    point, et il est plus gros, en gras, ou numéroté. La « section » d'un bloc
    est le dernier titre rencontré au-dessus de lui.
    """
    if not blocks:
        return
    n_pages = max(b["page"] for b in blocks)
    zone_pages: dict[str, set[int]] = defaultdict(set)
    for b in blocks:
        if b["in_margin_zone"]:
            zone_pages[repeat_key(b["text_norm"])].add(b["page"])
    repeated = {k for k, v in zone_pages.items() if n_pages >= 3 and len(v) >= 3 and len(v) / n_pages >= 0.3}

    sizes = Counter()
    for b in blocks:
        sizes[b["font_size"]] += b["n_chars"]
    body = max(sizes, key=sizes.get) if sizes else 0.0

    section = "NR"
    for b in blocks:
        t = b["text_norm"]
        kind = "body"
        if b["in_margin_zone"] and (repeat_key(t) in repeated or PAGE_NUM_RE.match(t)):
            kind = "header_footer"
        elif CAPTION_RE.match(t):
            kind = "caption"
        elif (
            len(t) <= 150
            and re.search(r"[A-Za-z]{3}", t)
            and not t.endswith((".", ",", ";"))
            and (
                (body and b["font_size"] >= body * 1.15)
                or (b["bold_frac"] >= 0.8 and len(t) <= 120)
                or (NUMBERED_HEADING_RE.match(t) and len(t) <= 120)
            )
        ):
            kind = "heading"
        b["kind"] = kind
        if kind == "heading":
            section = t[:200]
        b["section"] = section


TABLE_CAPTION_RE = re.compile(
    r"^\s*(?i:supplementary\s+)?(?i:table|tab\.|tableau)\s*S?\d+(?:\.\d+)?[A-Za-z]?\b(?!\s+(?!cont)[a-z])"
)
SECTION_STOP_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+){0,3}\.?\s+[A-Z]|[IVX]{1,5}\.\s+[A-Z]|"
    r"(?i:references|bibliography|acknowledg\w*|discussion|conclusions?|results(?: and discussion)?|"
    r"materials? and methods|methods|introduction|abstract|appendix|annex)\s*$)"
)


def _attach_captions(cells: list[dict], blocks: list[dict]) -> None:
    """Cherche la légende de chaque tableau, dans cet ordre :

    au-dessus sur la même page, à l'intérieur du cadre, dans la première ligne,
    juste en dessous, ou en bas de la page précédente. Sinon la légende reste « NR ».
    Un tableau de moins de 2 lignes, de moins de 2 colonnes, ou rempli à moins
    de 30 %, est marqué de qualité faible.
    """
    caps = defaultdict(list)
    for b in blocks:
        if TABLE_CAPTION_RE.match(b["text_norm"]):
            caps[b["page"]].append(b)
    by_table = defaultdict(list)
    for c in cells:
        by_table[c["table_id"]].append(c)
    tables_on_page = defaultdict(list)
    for tid, tc in by_table.items():
        tables_on_page[tc[0]["page"]].append((tc[0]["ty0"], tc[0]["ty1"]))

    for tid, tc in by_table.items():
        c0 = tc[0]
        page, ty0, ty1 = c0["page"], c0["ty0"], c0["ty1"]
        caption, how = "NR", "NR"
        above = [
            b for b in caps.get(page, [])
            if b["y1"] <= ty0 + 5
            and not any(b["y1"] <= oy0 and oy1 <= ty0 + 1 and (oy0, oy1) != (ty0, ty1) for oy0, oy1 in tables_on_page[page])
        ]
        inside = [b for b in caps.get(page, []) if ty0 - 5 <= b["y0"] <= ty0 + 60]
        below = [b for b in caps.get(page, []) if 0 <= b["y0"] - ty1 < 80]
        first_row = " ".join(x["text_norm"] for x in tc if x["row"] == 0 and x["text_norm"])
        prev = [b for b in caps.get(page - 1, []) if b["y0"] > 0.6 * b["page_height"]]
        if above:
            b = min(above, key=lambda b: ty0 - b["y1"])
            caption, how = b["text_norm"], "above"
        elif inside:
            b = min(inside, key=lambda b: b["y0"])
            caption, how = b["text_norm"], "inside_frame"
        elif TABLE_CAPTION_RE.match(first_row):
            caption, how = first_row, "first_row"
        elif below:
            b = min(below, key=lambda b: b["y0"] - ty1)
            caption, how = b["text_norm"], "below"
        elif prev:
            b = max(prev, key=lambda b: b["y0"])
            caption, how = b["text_norm"], "previous_page"
        continued = bool(re.search(r"\(cont(?:inued|\.)?\)|continued", caption, re.I))
        for x in tc:
            x["caption"] = caption[:400]
            x["caption_source"] = how
            x["is_continuation"] = continued
            x["table_quality"] = (
                "low" if x["n_rows"] < 2 or x["n_cols"] < 2 or x["fill_frac"] < 0.3 else "ok"
            )


def _page_rows(pages: list[dict], blocks: list[dict]) -> pd.DataFrame:
    """Texte de la page sans les en-têtes ni les pieds de page."""
    by_page = defaultdict(list)
    for b in blocks:
        by_page[b["page"]].append(b)
    rows = []
    for p in pages:
        bl = by_page.get(p["page"], [])
        clean = " ".join(b["text_norm"] for b in bl if b.get("kind") != "header_footer")
        rows.append({
            **p,
            "n_blocks": len(bl),
            "n_chars_raw": sum(len(b["text_norm"]) for b in bl),
            "n_chars_clean": len(clean),
            "clean_text": clean,
        })
    return pd.DataFrame(rows)


DOC_TYPE_RULES = [
    ("thesis", r"\bthesis\b|\bdissertation\b|doctoral|doktorsk|magistarsk|mémoire de|th[eè]se de doctorat"),
    ("efsa_scientific_output", r"efsa journal|efsa supporting publication|10\.2903/|reasoned opinion|conclusion on the peer review"),
    ("toxicological_evaluation", r"toxicological profile|who food additives series|jecfa|joint fao/who expert committee|iarc monographs|monographs on the evaluation|environmental health criteria|toxicological review of|integrated risk information system|\biris\b assessment"),
    ("surveillance_data", r"total diet study|monitoring report|monitoring programme|monitoring program|national residue|annual report on pesticide residues|surveillance report|food safety action plan|survey of .{0,40}(residues|contaminants)"),
    ("government_report", r"health canada|santé canada|canadian food inspection agency|\bcfia\b|\bacia\b|u\.s\. food and drug administration|environmental protection agency|\batsdr\b|agency for toxic substances|\banses\b|food and agriculture organization|world health organization|codex alimentarius|food standards australia|food standards agency|bundesinstitut|\brivm\b|ministry of health|technical report|government of"),
]
REVIEW_RE = re.compile(r"\b(review|overview|state of the art|systematic review|meta-analysis)\b", re.I)
ARTICLE_RE = re.compile(r"\b10\.\d{4,9}/|\breceived\b.{0,40}\baccepted\b|\babstract\b|\bkeywords?\b", re.I)
AGENCIES = {
    "EFSA": r"\befsa\b|european food safety authority",
    "Health Canada": r"health canada|santé canada",
    "CFIA": r"canadian food inspection agency|\bcfia\b",
    "FDA": r"food and drug administration|\bu\.?s\.? fda\b",
    "EPA": r"environmental protection agency|\bus ?epa\b",
    "ATSDR": r"\batsdr\b|agency for toxic substances",
    "ANSES": r"\banses\b",
    "FAO/WHO": r"food and agriculture organization|world health organization|\bjecfa\b|codex alimentarius",
    "IARC": r"\biarc\b|international agency for research on cancer",
}


def classify_doc(head: str, name: str) -> tuple[str, str, str]:
    """Type du document (article, rapport, avis EFSA, etc.) et agences citées.

    Le choix se fait par des mots du titre de fichier et du début du texte.
    Retourne le type, la règle qui a décidé, et les agences trouvées.
    """
    blob = f"{name} {head[:4000]}".lower()
    agencies = [a for a, rx in AGENCIES.items() if re.search(rx, blob)]
    for label, rx in DOC_TYPE_RULES:
        m = re.search(rx, blob)
        if m:
            if label == "government_report" and ARTICLE_RE.search(blob) and re.search(r"\b10\.\d{4,9}/", blob):
                break
            return label, f"{label}:{m.group(0)[:60]}", "|".join(agencies) or "NR"
    if re.search(r"\bisbn\b|\bchapter\s+\d+|\bin:\s.{0,80}\(eds?\.?\)|academic press|crc press|woodhead publishing", blob):
        return "book_or_chapter", "book_markers", "|".join(agencies) or "NR"
    if ARTICLE_RE.search(blob):
        title_zone = blob[:600]
        if REVIEW_RE.search(title_zone):
            return "scientific_review", "article+review_term", "|".join(agencies) or "NR"
        return "scientific_article", "article_markers", "|".join(agencies) or "NR"
    return "NR", "no_rule", "|".join(agencies) or "NR"


def merge_outputs(metas: list[dict]) -> pd.DataFrame:
    """Réunit tous les PDF en quatre fichiers, et marque les doublons.

    Trois sortes de doublons : le fichier est identique (même empreinte), le
    texte entier est le même, ou seul le début du texte est partagé. Un seul
    document de chaque groupe est gardé comme canonique. Un PDF avec très peu
    de texte, ou dont plus de la moitié des pages ne sont que des images, est
    signalé comme ayant besoin d'une reconnaissance optique (non lancée ici).
    """
    def _cat(suffix: str) -> pd.DataFrame:
        parts = []
        for m in metas:
            p = CACHE / f"{m['doc_id']}_{suffix}.parquet"
            if p.exists():
                df = pd.read_parquet(p)
                if len(df):
                    parts.append(df)
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    blocks = _cat("blocks")
    blocks.to_parquet(DATA / "blocks.parquet", index=False)
    pages = _cat("pages")
    pages.to_parquet(DATA / "pages.parquet", index=False)
    cells = _cat("cells")
    cells.to_parquet(DATA / "tables.parquet", index=False)

    docs = pd.DataFrame(metas)
    types = docs.apply(lambda r: classify_doc(r.get("head_text", "") or "", r["pdf_name"]), axis=1)
    docs["doc_type"] = [t[0] for t in types]
    docs["doc_type_rule"] = [t[1] for t in types]
    docs["agencies"] = [t[2] for t in types]
    m = docs["pdf_name"].str.extract(r"^((?:19|20)\d{2})_")[0]
    docs["year"] = pd.to_numeric(m, errors="coerce").astype("Int64")

    docs = docs.sort_values("pdf_name").reset_index(drop=True)
    first_bytes = docs.drop_duplicates("sha1_bytes").set_index("sha1_bytes")["doc_id"]
    docs["exact_duplicate_of"] = [
        first_bytes.get(h) if first_bytes.get(h) != d else "" for h, d in zip(docs["sha1_bytes"], docs["doc_id"])
    ]
    fp = docs[docs["fulltext_fingerprint"].fillna("") != ""]
    first_fp = fp.drop_duplicates("fulltext_fingerprint").set_index("fulltext_fingerprint")["doc_id"]
    docs["text_duplicate_of"] = [
        (first_fp.get(f) if f and first_fp.get(f) != d else "")
        for f, d in zip(docs["fulltext_fingerprint"].fillna(""), docs["doc_id"])
    ]
    hp = docs[docs["text_fingerprint"].fillna("") != ""]
    first_head = hp.drop_duplicates("text_fingerprint").set_index("text_fingerprint")["doc_id"]
    docs["shared_head_with"] = [
        (first_head.get(f) if f and first_head.get(f) != d and not td else "")
        for f, d, td in zip(docs["text_fingerprint"].fillna(""), docs["doc_id"], docs["text_duplicate_of"])
    ]
    docs.loc[docs["exact_duplicate_of"] != "", "shared_head_with"] = ""
    docs["is_duplicate"] = (docs["exact_duplicate_of"] != "") | (docs["text_duplicate_of"] != "")
    canon = docs["exact_duplicate_of"].where(docs["exact_duplicate_of"] != "", docs["text_duplicate_of"])
    docs["canonical_doc_id"] = canon.where(canon != "", docs["doc_id"])

    n = docs["n_pages"].fillna(0).clip(lower=1)
    docs["ocr_needed"] = (docs["n_chars_clean"].fillna(0) < 500) | (docs["n_pages_image_only"].fillna(0) / n > 0.5)
    docs["ocr_status"] = docs["ocr_needed"].map({True: "needed_not_run_no_ocr_engine", False: "not_needed"})

    cols = [
        "doc_id", "pdf_name", "rel_path", "year", "language", "doc_type", "doc_type_rule", "agencies",
        "n_pages", "n_pages_textless", "n_pages_image_only", "n_blocks", "n_tables",
        "n_table_cells", "n_chars_clean", "ocr_needed", "ocr_status", "is_duplicate",
        "canonical_doc_id", "exact_duplicate_of", "text_duplicate_of", "shared_head_with",
        "sha1_bytes", "text_fingerprint", "fulltext_fingerprint",
        "encrypted", "pdf_title", "pdf_author", "pdf_producer", "seconds_extract", "error",
    ]
    docs[[c for c in cols if c in docs.columns]].to_csv(DATA / "documents.csv", index=False, encoding="utf-8-sig")
    return docs


def qc_traceability(blocks: pd.DataFrame, docs: pd.DataFrame, n: int = 200, seed: int = 7) -> pd.DataFrame:
    """Contrôle : on rouvre le PDF et on vérifie que le passage est bien sur la page citée.

    On tire au sort des blocs de corps d'au moins 60 caractères. Si le passage
    n'est pas sur cette page, on note la première autre page où il apparaît.
    """
    import fitz

    pool = blocks[(blocks["kind"] == "body") & (blocks["text_norm"].str.len() >= 60)]
    sample = pool.sample(n=min(n, len(pool)), random_state=seed)
    path_by_doc = dict(zip(docs["doc_id"], docs["rel_path"]))
    def squash(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", s).lower())

    rows = []
    for r in sample.itertuples(index=False):
        lines = [ln.strip() for ln in r.text_raw.split("\n") if len(ln.strip()) >= 10]
        probe = (lines[0] if lines else r.text_norm)[:50]
        by_search = by_text = False
        found_elsewhere = []
        try:
            d = fitz.open(ROOT / path_by_doc[r.doc_id])
            pg = d[r.page - 1]
            by_search = bool(pg.search_for(probe))
            by_text = squash(probe) in squash(pg.get_text("text"))
            if not (by_search or by_text):
                for i in range(d.page_count):
                    if i != r.page - 1 and squash(probe) in squash(d[i].get_text("text")):
                        found_elsewhere.append(i + 1)
                        break
            d.close()
        except Exception as exc:  # noqa: BLE001
            probe = f"ERROR {exc}"
        rows.append({
            "doc_id": r.doc_id, "page": r.page, "block_no": r.block_no, "probe": probe,
            "found_by_search": by_search, "found_in_page_text": by_text,
            "found_on_cited_page": by_search or by_text,
            "found_on_other_page": "|".join(map(str, found_elsewhere)),
        })
    qc = pd.DataFrame(rows)
    qc.to_csv(REPORTS / "t1_traceability_qc.csv", index=False, encoding="utf-8-sig")
    return qc


def main() -> None:
    """Parcourt le dossier des PDF, extrait, classe, fusionne, puis écrit le rapport."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    pdfs = sorted(p for p in CORPUS.rglob("*.pdf") if p.is_file())
    if args.limit:
        pdfs = pdfs[: args.limit]
    jobs = []
    for p in pdfs:
        rel = str(p.relative_to(ROOT))
        jobs.append((str(p), doc_id_for(rel), rel))
    print(f"T1 start: {len(jobs)} pdfs", flush=True)

    extracted = []
    failed = []
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(process_pdf, *j): j for j in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            path, did, rel = futs[fut]
            try:
                extracted.append(fut.result()["doc_id"])
            except Exception as exc:  # noqa: BLE001
                failed.append({"doc_id": did, "pdf_name": Path(path).name, "rel_path": rel, "error": f"worker:{exc}"})
            if i % 100 == 0 or i == len(jobs):
                print(f"  extract {i}/{len(jobs)}  {time.time()-t0:.0f}s", flush=True)

    metas = list(failed)
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, m in enumerate(ex.map(postprocess_doc, extracted, chunksize=8), 1):
            metas.append(m)
            if i % 500 == 0 or i == len(extracted):
                print(f"  postprocess {i}/{len(extracted)}  {time.time()-t0:.0f}s", flush=True)

    docs = merge_outputs(metas)
    blocks = pd.read_parquet(DATA / "blocks.parquet")
    pages = pd.read_parquet(DATA / "pages.parquet")
    tables = pd.read_parquet(DATA / "tables.parquet")
    qc = qc_traceability(blocks, docs)

    summary = {
        "n_pdfs": int(len(docs)),
        "n_pages": int(docs["n_pages"].fillna(0).sum()),
        "n_pages_indexed": int(len(pages)),
        "n_pages_with_text": int((pages["n_chars_clean"] >= 20).sum()),
        "n_blocks": int(len(blocks)),
        "blocks_by_kind": blocks["kind"].value_counts().to_dict(),
        "n_tables": int(tables["table_id"].nunique()) if len(tables) else 0,
        "n_tables_min2x2": int(tables[(tables["n_rows"] >= 2) & (tables["n_cols"] >= 2)]["table_id"].nunique()) if len(tables) else 0,
        "n_tables_with_caption": int(tables[tables["caption"] != "NR"]["table_id"].nunique()) if len(tables) else 0,
        "caption_source": tables.drop_duplicates("table_id")["caption_source"].value_counts().to_dict() if len(tables) else {},
        "n_tables_quality_ok": int(tables[tables["table_quality"] == "ok"]["table_id"].nunique()) if len(tables) else 0,
        "n_tables_quality_ok_with_caption": int(tables[(tables["table_quality"] == "ok") & (tables["caption"] != "NR")]["table_id"].nunique()) if len(tables) else 0,
        "languages": docs["language"].value_counts().to_dict() if "language" in docs else {},
        "n_table_cells": int(len(tables)),
        "doc_types": docs["doc_type"].value_counts().to_dict(),
        "n_ocr_needed": int(docs["ocr_needed"].sum()),
        "n_exact_duplicates": int((docs["exact_duplicate_of"] != "").sum()),
        "n_text_duplicates": int((docs["text_duplicate_of"] != "").sum()),
        "n_shared_head_not_duplicate": int((docs["shared_head_with"] != "").sum()),
        "n_canonical_docs": int((~docs["is_duplicate"]).sum()),
        "n_docs_with_error": int((docs["error"].fillna("") != "").sum()),
        "traceability_qc_n": int(len(qc)),
        "traceability_qc_found_on_cited_page": int(qc["found_on_cited_page"].sum()),
        "runtime_s": round(time.time() - t0, 1),
    }
    (REPORTS / "t1_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
