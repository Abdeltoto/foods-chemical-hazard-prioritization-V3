"""T2 — Single source of truth for the evidence-record schema (§3–4).

Generates:
  output/v2/schema/evidence_record.schema.json   JSON Schema (draft 2020-12)
  output/v2/schema/vocabularies.json             controlled vocabularies
  output/v2/schema/DATA_DICTIONARY.md            field list for the supplement

Rules encoded here:
  - every field is present; an absent value is the string "NR", never empty or null;
  - original values (`*_raw`) and harmonized values (`*_harmonized`, `*_canonical`,
    `*_category`) live in separate fields;
  - each record cites document + page + (table/region) + verbatim passage.
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA_VERSION = "2.0.0"
NR = "NR"
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"

VOCAB: dict[str, list[str]] = {
    "source_type": ["text", "table_ruled", "table_region"],
    "family": [
        "metal_element", "mycotoxin", "pesticide", "veterinary_drug", "persistent_organic_pollutant",
        "pfas", "food_contact_material", "process_contaminant", "natural_plant_toxin",
        "marine_biotoxin", "food_additive", "nitrate_nitrite", "radionuclide", "microplastic",
        "other", NR,
    ],
    "food_category": [
        "cereals", "dairy", "meat", "fish_seafood", "eggs", "fruit", "vegetables", "legumes",
        "nuts_seeds", "oils_fats", "sugar_confectionery", "non_alcoholic_beverages",
        "alcoholic_beverages", "coffee_tea_cocoa", "spices_herbs", "infant_foods",
        "drinking_water", "food_supplements", "composite_foods", "total_diet", "animal_feed",
        "food_contact_material", "other", NR,
    ],
    "processing_stage": ["raw", "processed", "cooked", "ready_to_eat", "packaged", "as_consumed", "other", NR],
    "population_category": [
        "general_population", "adults", "elderly", "adolescents", "children", "toddlers", "infants",
        "pregnant_women", "women_childbearing_age", "high_consumers", "occupational", "animals",
        "other", NR,
    ],
    "variable": [
        "concentration", "occurrence_rate",
        "ADI", "TDI", "TWI", "PTWI", "PTMI", "ARfD", "RfD", "NOAEL", "LOAEL", "BMD", "BMDL", "POD",
        "MRL", "ML",
        "EDI", "consumption", "body_weight",
        "HQ", "MOE",
        "critical_effect", "target_organ", "carcinogenicity", "genotoxicity",
        "reproductive_toxicity", "developmental_toxicity", "neurotoxicity", "immunotoxicity",
        "organ_toxicity",
    ],
    "statistic": ["single", "mean", "median", "P50", "P90", "P95", "P97.5", "P99", "min", "max", "sd", NR],
    "value_qualifier": ["=", "<", ">", "<=", ">=", "~", NR],
    "nd_treatment": ["lower_bound", "middle_bound", "upper_bound", "excluded", "other", NR],
    "data_type": ["measured", "modelled", "regulatory"],
    "model": ["deterministic", "probabilistic", NR],
    "extraction_method": ["llm", "rule", "manual"],
    "status": ["extracted", "verified", "corrected", "rejected"],
}

NUMERIC_VARIABLES = {
    "concentration", "occurrence_rate", "ADI", "TDI", "TWI", "PTWI", "PTMI", "ARfD", "RfD",
    "NOAEL", "LOAEL", "BMD", "BMDL", "POD", "MRL", "ML", "EDI", "consumption", "body_weight",
    "HQ", "MOE",
}
QUALITATIVE_VARIABLES = set(VOCAB["variable"]) - NUMERIC_VARIABLES
TRV_VARIABLES = {"ADI", "TDI", "TWI", "PTWI", "PTMI", "ARfD", "RfD"}
POD_VARIABLES = {"NOAEL", "LOAEL", "BMD", "BMDL", "POD"}
LIMIT_VARIABLES = {"MRL", "ML"}

# (field, type, required-non-NR, vocabulary or None, description)
FIELDS: list[tuple[str, str, bool, str | None, str]] = [
    # traceability
    ("record_id", "string", True, None, "Unique identifier of the record"),
    ("doc_id", "string", True, None, "Document identifier from T1 (`documents.csv`, canonical document)"),
    ("year", "string", False, None, "Publication year as reported (from T1)"),
    ("page", "integer", True, None, "1-based PDF page where the passage appears"),
    ("source_type", "string", True, "source_type", "Where the value was read: running text, ruled table, caption-anchored table region"),
    ("table_id", "string", False, None, "`table_id` (T1) or `region_id` (T1b) when source_type is a table"),
    ("section", "string", False, None, "Section heading of the passage (from T1)"),
    ("source_passage", "string", True, None, "Verbatim passage containing the value (≥ 15 characters)"),
    ("context_passage", "string", False, None, "Verbatim supporting context: table caption, column header, footnote"),
    # chemical identity
    ("chemical_raw", "string", True, None, "Substance name exactly as written"),
    ("chemical_canonical", "string", False, None, "Harmonized substance name (T3)"),
    ("cas", "string", False, None, "CAS registry number, checksum-valid"),
    ("family", "string", False, "family", "Harmonized chemical family"),
    ("synonyms", "string", False, None, "Pipe-separated synonyms (T3)"),
    ("regulatory_designation", "string", False, None, "Regulatory designation as written (e.g. IARC Group 1, EU MRL)"),
    # food
    ("food_raw", "string", False, None, "Food matrix exactly as written"),
    ("food_category", "string", False, "food_category", "Harmonized food category"),
    ("country", "string", False, None, "Country or region as written"),
    ("processing_stage", "string", False, "processing_stage", "Food-processing stage when reported"),
    # population
    ("population_raw", "string", False, None, "Population exactly as written"),
    ("population_category", "string", False, "population_category", "Harmonized population category"),
    # measured / modelled / regulatory quantity
    ("variable", "string", True, "variable", "What the value is"),
    ("statistic", "string", False, "statistic", "Summary statistic of the value"),
    ("value_raw", "string", False, None, "Value exactly as written, e.g. `1.2 × 10−3`, `<LOD`, `Group 2B`"),
    ("value_qualifier", "string", False, "value_qualifier", "Qualifier written with the value"),
    ("value_numeric", "number_or_NR", False, None, "Parsed number in the original unit"),
    ("unit_raw", "string", False, None, "Unit exactly as written"),
    ("value_harmonized", "number_or_NR", False, None, "Value converted to `unit_harmonized`"),
    ("unit_harmonized", "string", False, None, "Canonical unit for the dimension (see units.py)"),
    ("harmonization_note", "string", False, None, "How the conversion was done, or why it was not"),
    ("n_samples", "integer_or_NR", False, None, "Number of samples analysed"),
    ("n_positive", "integer_or_NR", False, None, "Number of samples above LOD/LOQ"),
    ("lod_raw", "string", False, None, "Limit of detection with its unit, as written"),
    ("loq_raw", "string", False, None, "Limit of quantification with its unit, as written"),
    ("nd_treatment", "string", False, "nd_treatment", "Handling of non-detects"),
    ("data_type", "string", True, "data_type", "Measured, modelled or regulatory"),
    ("model", "string", False, "model", "Exposure model, when variable is EDI"),
    # qualitative toxicology
    ("effect_raw", "string", False, None, "Health effect / organ / classification text, as written"),
    # quality flags
    ("ambiguity_flag", "boolean", True, None, "True if the record is ambiguous"),
    ("ambiguity_note", "string", False, None, "Required when ambiguity_flag is true"),
    # provenance and human oversight
    ("extraction_method", "string", True, "extraction_method", "LLM, rule or manual"),
    ("extractor", "string", True, None, "Model name + version, rule id, or annotator"),
    ("extracted_at", "string", True, None, "ISO-8601 timestamp"),
    ("status", "string", True, "status", "Lifecycle status (§16)"),
    ("verified_by", "string", False, None, "Human verifier; required when status is verified or corrected"),
    ("verified_at", "string", False, None, "ISO-8601 timestamp of verification"),
    ("schema_version", "string", True, None, "Version of this schema"),
]
FIELD_NAMES = [f[0] for f in FIELDS]


def _json_type(t: str) -> dict:
    if t == "string":
        return {"type": "string", "minLength": 1}
    if t == "integer":
        return {"type": "integer", "minimum": 1}
    if t == "boolean":
        return {"type": "boolean"}
    if t == "number_or_NR":
        return {"oneOf": [{"type": "number"}, {"const": NR}]}
    if t == "integer_or_NR":
        return {"oneOf": [{"type": "integer", "minimum": 0}, {"const": NR}]}
    raise ValueError(t)


def json_schema() -> dict:
    props = {}
    for name, typ, req, vocab, desc in FIELDS:
        p = _json_type(typ)
        if vocab:
            values = [v for v in VOCAB[vocab] if v != NR]
            p = {"type": "string", "enum": values if req else values + [NR]}
        elif req and typ == "string":
            p = {"type": "string", "minLength": 1, "not": {"const": NR}}
        p["description"] = desc
        props[name] = p
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "evidence_record.schema.json",
        "title": "Evidence record — AI-assisted food chemical risk assessment",
        "description": "One record per extracted value. Absent information is 'NR'.",
        "version": SCHEMA_VERSION,
        "type": "object",
        "properties": props,
        "required": FIELD_NAMES,
        "additionalProperties": False,
    }


def nr_record() -> dict:
    """Empty template: every optional field set to NR."""
    rec = {}
    for name, typ, _req, _v, _d in FIELDS:
        rec[name] = False if typ == "boolean" else NR
    rec["schema_version"] = SCHEMA_VERSION
    rec["status"] = "extracted"
    return rec


def data_dictionary_md() -> str:
    lines = [
        "# Evidence record — data dictionary",
        "",
        f"Schema version {SCHEMA_VERSION}. One row per extracted value. Every field is present;",
        "absent information is written `NR` (Not Reported), never left empty or set to zero.",
        "Original values (`*_raw`) and harmonized values are kept in separate fields.",
        "",
        "| Field | Type | Mandatory (not NR) | Vocabulary | Description |",
        "|---|---|---|---|---|",
    ]
    for name, typ, req, vocab, desc in FIELDS:
        lines.append(f"| `{name}` | {typ} | {'yes' if req else 'no'} | {vocab or ''} | {desc} |")
    lines += ["", "## Controlled vocabularies", ""]
    for k, vals in VOCAB.items():
        lines.append(f"- **{k}**: " + ", ".join(f"`{v}`" for v in vals))
    lines += [
        "",
        "## Variable groups",
        "",
        "- Numeric: " + ", ".join(sorted(NUMERIC_VARIABLES)),
        "- Qualitative (value in `effect_raw`): " + ", ".join(sorted(QUALITATIVE_VARIABLES)),
    ]
    return "\n".join(lines) + "\n"


def write_all() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    (SCHEMA_DIR / "evidence_record.schema.json").write_text(json.dumps(json_schema(), indent=2, ensure_ascii=False), encoding="utf-8")
    (SCHEMA_DIR / "vocabularies.json").write_text(json.dumps(VOCAB, indent=2, ensure_ascii=False), encoding="utf-8")
    (SCHEMA_DIR / "DATA_DICTIONARY.md").write_text(data_dictionary_md(), encoding="utf-8")
    (SCHEMA_DIR / "record_template.json").write_text(json.dumps(nr_record(), indent=2), encoding="utf-8")


if __name__ == "__main__":
    write_all()
    print(f"schema {SCHEMA_VERSION}: {len(FIELDS)} fields -> {SCHEMA_DIR}")
