"""T1b — Caption-anchored tables.

Most tables in scientific PDFs have no ruling lines, so `find_tables()` (line
strategy) misses them. For every "Table N" caption that T1 did not attach to a
detected table, the region below the caption (up to the next heading/caption or
the page foot) is re-read:

  1. `find_tables(clip=region, strategy="text")` -> cell grid if >= 2 x 2;
  2. otherwise the raw lines of the region are kept as a `table_region`.

Outputs (output/v2/data):
  tables_caption_anchored.parquet  cells, same columns as tables.parquet + detection
  table_regions.parquet            one row per caption region: raw lines, bbox, page
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from paths_v2 import CACHE, DATA, REPORTS, ROOT
from t1_preprocess import SECTION_STOP_RE, TABLE_CAPTION_RE, normalize

T1B_VERSION = "t1b-v3"
MAX_REGION_H = 700.0
MIN_REGION_H = 40.0


def _is_stop(b: dict) -> bool:
    if b.get("kind") == "caption":
        return not re.match(r"(?i)^\s*(table|tab\.)\s*S?\d+.{0,20}\(cont", b["text_norm"])
    return b.get("kind") == "heading" and bool(SECTION_STOP_RE.match(b["text_norm"]))


def _region_for(cap: dict, page_blocks: list[dict], W: float, H: float, y_start: float) -> tuple[float, float, float, float]:
    """Full width unless the page is two-column in this band and nothing below the
    caption crosses the gutter; then the caption's column."""
    y0 = y_start
    stops = [b["y0"] for b in page_blocks if b["y0"] > y0 + 8 and _is_stop(b)]
    y1 = min(min(stops) - 0.5 if stops else H * 0.93, y0 + MAX_REGION_H)
    band = [b for b in page_blocks if b["y1"] > y0 and b["y0"] < y1 and b.get("kind") != "header_footer"]
    crosses = any(b["x0"] < 0.45 * W and b["x1"] > 0.55 * W for b in band)
    left = any(b["x1"] < 0.5 * W for b in band)
    right = any(b["x0"] > 0.5 * W for b in band)
    x0, x1 = 0.0, W
    if left and right and not crosses:
        x0, x1 = (0.5 * W - 2, W) if cap["x0"] > 0.45 * W else (0.0, 0.5 * W + 2)
        col_stops = [
            b["y0"] for b in page_blocks
            if b["y0"] > y0 + 8 and _is_stop(b) and not (b["x1"] < x0 or b["x0"] > x1)
        ]
        y1 = min(min(col_stops) - 0.5 if col_stops else H * 0.93, y0 + MAX_REGION_H)
    return x0, y0, x1, y1


def _split_word_rate(rows: list[list]) -> float:
    pairs = splits = 0
    for r in rows:
        cells = [("" if c is None else str(c)).strip() for c in r]
        for a, b in zip(cells, cells[1:]):
            if a and b:
                pairs += 1
                if a[-1].isalpha() and b[0].islower():
                    splits += 1
    return splits / pairs if pairs else 0.0


def process_doc(doc_id: str, rel_path: str) -> dict:
    import fitz

    flag = CACHE / f"{doc_id}_t1b.json"
    if flag.exists():
        m = json.loads(flag.read_text(encoding="utf-8"))
        if m.get("v") == T1B_VERSION:
            return m

    blocks = pd.read_parquet(CACHE / f"{doc_id}_blocks.parquet")
    cells = pd.read_parquet(CACHE / f"{doc_id}_cells.parquet")
    out_cells, regions = [], []
    m = {"v": T1B_VERSION, "doc_id": doc_id, "n_captions": 0, "n_grid": 0, "n_region_only": 0, "error": ""}
    if len(blocks) == 0:
        flag.write_text(json.dumps(m), encoding="utf-8")
        return m

    caps = blocks[blocks["text_norm"].str.match(TABLE_CAPTION_RE)]
    used = set()
    if len(cells) and "caption" in cells.columns:
        ok = cells[(cells["table_quality"] == "ok") & (cells["caption"] != "NR")]
        used = set(zip(ok["page"], ok["caption"].str[:120]))
    todo = [r for r in caps.to_dict("records") if (r["page"], r["text_norm"][:120]) not in used]
    m["n_captions"] = len(todo)
    if not todo:
        flag.write_text(json.dumps(m), encoding="utf-8")
        return m

    by_page = {p: g.to_dict("records") for p, g in blocks.groupby("page")}
    try:
        doc = fitz.open(ROOT / rel_path)
        for k, cap in enumerate(todo, 1):
            cap_page = cap["page"]
            page = doc[cap_page - 1]
            W, H = page.rect.width, page.rect.height
            region_page = cap_page
            x0, y0, x1, y1 = _region_for(cap, by_page.get(cap_page, []), W, H, cap["y1"] + 0.5)
            if y1 - y0 < MIN_REGION_H and cap["y1"] > 0.75 * H and cap_page < doc.page_count:
                region_page = cap_page + 1
                page = doc[region_page - 1]
                W, H = page.rect.width, page.rect.height
                x0, y0, x1, y1 = _region_for(cap, by_page.get(region_page, []), W, H, 0.06 * H)
            if y1 - y0 < 12:
                m.setdefault("n_skipped_small", 0)
                m["n_skipped_small"] += 1
                continue
            rid = f"{doc_id}_p{region_page}_c{k}"
            clip = fitz.Rect(x0, y0, x1, y1)
            words = [w for w in page.get_text("words") if w[1] < y1 and w[3] > y0 and w[2] > x0 and w[0] < x1]
            if words:
                clip = fitz.Rect(min(x0, min(w[0] for w in words)) - 1, y0, max(x1, max(w[2] for w in words)) + 1, y1)
                x0, x1 = clip.x0, clip.x1
            region_text = page.get_text("text", clip=clip, sort=True).strip()
            region_lines = [ln for ln in region_text.split("\n") if ln.strip()]
            grid = None
            try:
                ft = page.find_tables(clip=clip, strategy="text")
                best = None
                for tab in ft.tables:
                    rows = tab.extract() or []
                    nr, nc = len(rows), max((len(r) for r in rows), default=0)
                    if nr >= 2 and nc >= 2 and (best is None or nr * nc > best[1] * best[2]):
                        best = (rows, nr, nc, tab.bbox)
                grid = best
            except Exception as exc:  # noqa: BLE001
                m["error"] += f"p{region_page}:{str(exc)[:50]};"
            detection = "NR"
            if grid:
                rows, nr, nc, tb = grid
                filled = sum(1 for r in rows for c in r if c not in (None, ""))
                total = sum(len(r) for r in rows) or 1
                fill = round(filled / total, 3)
                split_rate = round(_split_word_rate(rows), 3)
                quality = "low" if fill < 0.3 or split_rate > 0.10 else "ok"
                detection = "text_strategy_caption_anchored"
                for ri, r in enumerate(rows):
                    for ci, c in enumerate(r):
                        out_cells.append({
                            "table_id": rid, "doc_id": doc_id, "page": region_page, "caption_page": cap_page,
                            "table_index": k, "row": ri, "col": ci, "is_header_row": ri == 0,
                            "text_raw": "" if c is None else str(c),
                            "text_norm": "" if c is None else normalize(str(c)),
                            "n_rows": nr, "n_cols": nc, "fill_frac": fill,
                            "tx0": round(tb[0], 1), "ty0": round(tb[1], 1),
                            "tx1": round(tb[2], 1), "ty1": round(tb[3], 1),
                            "caption": cap["text_norm"][:400], "caption_source": "anchor",
                            "is_continuation": bool(re.search(r"\(cont", cap["text_norm"], re.I)),
                            "table_quality": quality,
                            "split_word_rate": split_rate,
                            "detection": detection,
                        })
                m["n_grid"] += 1
            else:
                m["n_region_only"] += 1
            regions.append({
                "region_id": rid, "doc_id": doc_id, "page": region_page, "caption_page": cap_page,
                "caption": cap["text_norm"][:400],
                "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1),
                "region_text_raw": "\n".join(region_lines),
                "n_chars": sum(len(t) for t in region_lines),
                "grid_found": detection != "NR",
                "detection": detection if detection != "NR" else "caption_region_text",
            })
        doc.close()
    except Exception as exc:  # noqa: BLE001
        m["error"] += f"open:{str(exc)[:100]}"

    pd.DataFrame(out_cells).to_parquet(CACHE / f"{doc_id}_cells_cap.parquet", index=False)
    pd.DataFrame(regions).to_parquet(CACHE / f"{doc_id}_regions.parquet", index=False)
    flag.write_text(json.dumps(m), encoding="utf-8")
    return m


def main(workers: int = 6) -> None:
    docs = pd.read_csv(DATA / "documents.csv", encoding="utf-8-sig")
    docs = docs[~docs["is_duplicate"].astype(bool)]
    t0 = time.time()
    metas = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = ex.map(process_doc, docs["doc_id"], docs["rel_path"], chunksize=4)
        for i, mm in enumerate(futs, 1):
            metas.append(mm)
            if i % 250 == 0 or i == len(docs):
                print(f"  t1b {i}/{len(docs)}  {time.time()-t0:.0f}s", flush=True)

    def _cat(suffix: str) -> pd.DataFrame:
        parts = []
        for did in docs["doc_id"]:
            p = CACHE / f"{did}_{suffix}.parquet"
            if p.exists():
                df = pd.read_parquet(p)
                if len(df):
                    parts.append(df)
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    cells = _cat("cells_cap")
    regions = _cat("regions")
    if len(regions):
        pages = pd.read_parquet(DATA / "pages.parquet", columns=["doc_id", "page", "n_images"])
        regions = regions.merge(pages, on=["doc_id", "page"], how="left")
        regions["image_table_suspected"] = (regions["n_chars"] < 20) & (regions["n_images"].fillna(0) > 0)
    cells.to_parquet(DATA / "tables_caption_anchored.parquet", index=False)
    regions.to_parquet(DATA / "table_regions.parquet", index=False)
    mdf = pd.DataFrame(metas)
    summary = {
        "n_canonical_docs": int(len(docs)),
        "n_unattached_table_captions": int(mdf["n_captions"].sum()),
        "n_regions": int(len(regions)),
        "n_regions_with_grid": int(regions["grid_found"].sum()) if len(regions) else 0,
        "n_regions_text_only": int((~regions["grid_found"]).sum()) if len(regions) else 0,
        "n_grid_tables_quality_ok": int(cells[cells["table_quality"] == "ok"]["table_id"].nunique()) if len(cells) else 0,
        "n_regions_empty_text": int((regions["n_chars"] < 20).sum()) if len(regions) else 0,
        "n_regions_next_page": int((regions["page"] != regions["caption_page"]).sum()) if len(regions) else 0,
        "n_regions_image_table_suspected": int(regions["image_table_suspected"].sum()) if len(regions) else 0,
        "n_skipped_small": int(mdf.get("n_skipped_small", pd.Series(dtype=float)).fillna(0).sum()),
        "n_docs_with_error": int((mdf["error"] != "").sum()),
        "runtime_s": round(time.time() - t0, 1),
    }
    (REPORTS / "t1b_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
