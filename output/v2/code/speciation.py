"""Speciation rules (speciation_rules.yaml): which substance carries the hazard evidence of another."""
from __future__ import annotations

import yaml

from paths_v2 import CODE

RULES = yaml.safe_load((CODE / "speciation_rules.yaml").read_text(encoding="utf-8"))["rules"]
PARENT_OF = {r["species"]: r["parent"] for r in RULES}
SPECIES_OF = {r["parent"]: r["species"] for r in RULES}


def hazard_sids(sid: str) -> list[str]:
    """Substance ids whose hazard-side evidence counts for sid (itself first)."""
    return [sid, PARENT_OF[sid]] if sid in PARENT_OF else [sid]
