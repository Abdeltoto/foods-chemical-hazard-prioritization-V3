# Evidence record — data dictionary

Schema version 2.0.0. One row per extracted value. Every field is present;
absent information is written `NR` (Not Reported), never left empty or set to zero.
Original values (`*_raw`) and harmonized values are kept in separate fields.

| Field | Type | Mandatory (not NR) | Vocabulary | Description |
|---|---|---|---|---|
| `record_id` | string | yes |  | Unique identifier of the record |
| `doc_id` | string | yes |  | Document identifier from T1 (`documents.csv`, canonical document) |
| `year` | string | no |  | Publication year as reported (from T1) |
| `page` | integer | yes |  | 1-based PDF page where the passage appears |
| `source_type` | string | yes | source_type | Where the value was read: running text, ruled table, caption-anchored table region |
| `table_id` | string | no |  | `table_id` (T1) or `region_id` (T1b) when source_type is a table |
| `section` | string | no |  | Section heading of the passage (from T1) |
| `source_passage` | string | yes |  | Verbatim passage containing the value (≥ 15 characters) |
| `context_passage` | string | no |  | Verbatim supporting context: table caption, column header, footnote |
| `chemical_raw` | string | yes |  | Substance name exactly as written |
| `chemical_canonical` | string | no |  | Harmonized substance name (T3) |
| `cas` | string | no |  | CAS registry number, checksum-valid |
| `family` | string | no | family | Harmonized chemical family |
| `synonyms` | string | no |  | Pipe-separated synonyms (T3) |
| `regulatory_designation` | string | no |  | Regulatory designation as written (e.g. IARC Group 1, EU MRL) |
| `food_raw` | string | no |  | Food matrix exactly as written |
| `food_category` | string | no | food_category | Harmonized food category |
| `country` | string | no |  | Country or region as written |
| `processing_stage` | string | no | processing_stage | Food-processing stage when reported |
| `population_raw` | string | no |  | Population exactly as written |
| `population_category` | string | no | population_category | Harmonized population category |
| `variable` | string | yes | variable | What the value is |
| `statistic` | string | no | statistic | Summary statistic of the value |
| `value_raw` | string | no |  | Value exactly as written, e.g. `1.2 × 10−3`, `<LOD`, `Group 2B` |
| `value_qualifier` | string | no | value_qualifier | Qualifier written with the value |
| `value_numeric` | number_or_NR | no |  | Parsed number in the original unit |
| `unit_raw` | string | no |  | Unit exactly as written |
| `value_harmonized` | number_or_NR | no |  | Value converted to `unit_harmonized` |
| `unit_harmonized` | string | no |  | Canonical unit for the dimension (see units.py) |
| `harmonization_note` | string | no |  | How the conversion was done, or why it was not |
| `n_samples` | integer_or_NR | no |  | Number of samples analysed |
| `n_positive` | integer_or_NR | no |  | Number of samples above LOD/LOQ |
| `lod_raw` | string | no |  | Limit of detection with its unit, as written |
| `loq_raw` | string | no |  | Limit of quantification with its unit, as written |
| `nd_treatment` | string | no | nd_treatment | Handling of non-detects |
| `data_type` | string | yes | data_type | Measured, modelled or regulatory |
| `model` | string | no | model | Exposure model, when variable is EDI |
| `effect_raw` | string | no |  | Health effect / organ / classification text, as written |
| `ambiguity_flag` | boolean | yes |  | True if the record is ambiguous |
| `ambiguity_note` | string | no |  | Required when ambiguity_flag is true |
| `extraction_method` | string | yes | extraction_method | LLM, rule or manual |
| `extractor` | string | yes |  | Model name + version, rule id, or annotator |
| `extracted_at` | string | yes |  | ISO-8601 timestamp |
| `status` | string | yes | status | Lifecycle status (§16) |
| `verified_by` | string | no |  | Human verifier; required when status is verified or corrected |
| `verified_at` | string | no |  | ISO-8601 timestamp of verification |
| `schema_version` | string | yes |  | Version of this schema |

## Controlled vocabularies

- **source_type**: `text`, `table_ruled`, `table_region`
- **family**: `metal_element`, `mycotoxin`, `pesticide`, `veterinary_drug`, `persistent_organic_pollutant`, `pfas`, `food_contact_material`, `process_contaminant`, `natural_plant_toxin`, `marine_biotoxin`, `food_additive`, `nitrate_nitrite`, `radionuclide`, `microplastic`, `other`, `NR`
- **food_category**: `cereals`, `dairy`, `meat`, `fish_seafood`, `eggs`, `fruit`, `vegetables`, `legumes`, `nuts_seeds`, `oils_fats`, `sugar_confectionery`, `non_alcoholic_beverages`, `alcoholic_beverages`, `coffee_tea_cocoa`, `spices_herbs`, `infant_foods`, `drinking_water`, `food_supplements`, `composite_foods`, `total_diet`, `animal_feed`, `food_contact_material`, `other`, `NR`
- **processing_stage**: `raw`, `processed`, `cooked`, `ready_to_eat`, `packaged`, `as_consumed`, `other`, `NR`
- **population_category**: `general_population`, `adults`, `elderly`, `adolescents`, `children`, `toddlers`, `infants`, `pregnant_women`, `women_childbearing_age`, `high_consumers`, `occupational`, `animals`, `other`, `NR`
- **variable**: `concentration`, `occurrence_rate`, `ADI`, `TDI`, `TWI`, `PTWI`, `PTMI`, `ARfD`, `RfD`, `NOAEL`, `LOAEL`, `BMD`, `BMDL`, `POD`, `MRL`, `ML`, `EDI`, `consumption`, `body_weight`, `HQ`, `MOE`, `critical_effect`, `target_organ`, `carcinogenicity`, `genotoxicity`, `reproductive_toxicity`, `developmental_toxicity`, `neurotoxicity`, `immunotoxicity`, `organ_toxicity`
- **statistic**: `single`, `mean`, `median`, `P50`, `P90`, `P95`, `P97.5`, `P99`, `min`, `max`, `sd`, `NR`
- **value_qualifier**: `=`, `<`, `>`, `<=`, `>=`, `~`, `NR`
- **nd_treatment**: `lower_bound`, `middle_bound`, `upper_bound`, `excluded`, `other`, `NR`
- **data_type**: `measured`, `modelled`, `regulatory`
- **model**: `deterministic`, `probabilistic`, `NR`
- **extraction_method**: `llm`, `rule`, `manual`
- **status**: `extracted`, `verified`, `corrected`, `rejected`

## Variable groups

- Numeric: ADI, ARfD, BMD, BMDL, EDI, HQ, LOAEL, ML, MOE, MRL, NOAEL, POD, PTMI, PTWI, RfD, TDI, TWI, body_weight, concentration, consumption, occurrence_rate
- Qualitative (value in `effect_raw`): carcinogenicity, critical_effect, developmental_toxicity, genotoxicity, immunotoxicity, neurotoxicity, organ_toxicity, reproductive_toxicity, target_organ
