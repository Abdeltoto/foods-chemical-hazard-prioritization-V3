"""Neutral compatibility step between T1b and the later stages.

When every table of a corpus is found by T1 (ruling lines), T1b has nothing to add and writes two parquet files with
no columns. t4_tables.py and validate_records.py then fail on a missing column although nothing is wrong with the
data. Writing the same files with their usual columns and zero rows is equivalent for the extractors: no cell and no
region is added or removed. The original scripts are not modified.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

import pyarrow as pa
import pyarrow.parquet as pq

REGION_SCHEMA = pa.schema([
    ("region_id", pa.string()), ("doc_id", pa.string()), ("page", pa.int64()), ("caption_page", pa.int64()),
    ("caption", pa.string()), ("x0", pa.float64()), ("y0", pa.float64()), ("x1", pa.float64()), ("y1", pa.float64()),
    ("region_text_raw", pa.string()), ("n_chars", pa.int64()), ("grid_found", pa.bool_()), ("detection", pa.string())])


def ensure_t1b_schema(data: Path) -> list[str]:
    """Return the names of the files that were rewritten as empty files with a schema."""
    fixed = []
    cells, regions, ref = data / "tables_caption_anchored.parquet", data / "table_regions.parquet", data / "tables.parquet"
    if cells.exists() and ref.exists() and len(pd.read_parquet(cells).columns) == 0:
        pd.read_parquet(ref).iloc[0:0].to_parquet(cells, index=False)
        fixed.append(cells.name)
    if regions.exists() and len(pd.read_parquet(regions).columns) == 0:
        pq.write_table(REGION_SCHEMA.empty_table(), regions)
        fixed.append(regions.name)
    return fixed
