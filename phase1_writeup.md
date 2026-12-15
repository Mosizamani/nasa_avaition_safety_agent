# Phase 1 Write-up — Data Layer for the NASA Aviation Safety Agent

This document records the key data decisions behind Phase 1 and the reasoning for each, as input for the methods section of the final write-up. Phase 1 turns the raw ASRS database export into governed Delta tables in Unity Catalog, ready for AI Search and retrieval (Phase 2).

**Data**: NASA ASRS database export (CSV, 7,637 reports × 126 raw columns), stored at `/Volumes/main/default/asrs_db/ASRS_db.csv`.

**Pipeline**: `01_ingest` → `02_clean` → `03_documents` (+ optional `04_enrich` AI tagging, gated on manual review; `05_reference_docs` builds the solutions corpus). All tables live in `main.asrs`.

## 1. Two-row header fix

The raw CSV has a two-row header: a group row (`Aircraft 1`, `Person 1`, …, with baked-in `.N` suffixes) and a field row (`Make Model Name`, `Flight Phase`, …). Reading it naively as a single header silently misnames or duplicates columns. We read with `header=[0, 1]` and flattened each pair to a single `group__field` snake_case name (e.g. `aircraft_1__make_model_name`), yielding 126 unique, self-describing names, recorded in `main.asrs.column_dictionary` (old name, group, field, new name, null %). A correct read gives **7,637 data rows** — an earlier count of 7,638 was off by one because it included the field row as data.

## 2. Bronze: raw and untouched

`main.asrs.reports_bronze` (7,637 × 128) keeps all 126 raw columns as STRING — no casts, no imputation — plus `_ingested_at` and `_source_file` for lineage. Spark (not pandas) reads the CSV (`multiLine=true`, `escape='"'`) because narratives contain embedded commas and line breaks; header rows are dropped deterministically by their first-cell values (blank / `ACN`), a rule that matches no data row. Writes use `mode=overwrite`, so the whole pipeline can be re-run from the raw CSV at any time.

## 3. Silver: no-fabrication cleaning

`main.asrs.reports_silver` (7,600 × 87) applies a **no-fabrication rule**: nothing the pipeline writes may look like reporter-provided data when it is not.

* **Column selection**: columns >90% null were dropped (76), except three protected free-text columns kept regardless of sparseness (`report_2__callback` 99.5%, `report_2__narrative` 92.9%, `report_1__callback` 92.3%) — a report that is 99% empty still contains a real narrative worth retrieving.
* **Categorical gaps** → the explicit sentinel `"Not Reported"` — never an invented value. An earlier operator-mode fill for aircraft make/model was removed for this reason.
* **Text fields** (Synopsis, Narratives, Callback) stay NULL when absent — never blank-filled, never paraphrased.
* Eight boolean `*_is_missing` flags on key fields let the agent distinguish "unknown" from a real value.
* **Types**: `event_date` parsed with `try_to_date` (ASRS dates are month-resolution `YYYYMM` → first of month; one year-only `YYYY` → Jan 1); `distance` → DOUBLE, `crew_size` → INT. Defensive `try_cast`/CASE guards are used because ANSI mode throws on malformed casts — the sentinel `"Not Reported"` must never break a cast.
* **Multi-value fields**: ASRS uses `;` separators (e.g. Anomaly); these are split into `*_list ARRAY<STRING>` columns (e.g. `anomaly_list`) so filters stay exact.

## 4. Deduplication on ACN

ACN (the report number) is non-null but **not unique** in the raw data: 37 ACNs appear twice (74 rows; only 4 are exact full-row duplicates). Inspection showed the non-identical pairs are multiple analyst-assessment rows for the *same* report, differing only in `;`-separated assessment/person fields. Silver keeps **one row per ACN** with the UNION of distinct values of the differing multi-value fields (no information loss — verified on ACN 867087: bronze's 4 anomaly values == silver's `anomaly_list` of 4) and `first()` for identical columns. The 37 dropped rows remain recoverable in bronze. `acn` is the primary key (BIGINT NOT NULL) and Change Data Feed is on (required for the Phase 2 Delta Sync index).

## 5. Documents table

`main.asrs.report_documents` (7,600 × 9) holds one retrieval-ready row per report: `acn`, a structured `doc_text` block (ACN, date, aircraft, flight phase, component, anomalies, primary problem, Synopsis, Narratives, Callback, Callback 2), and filter fields (`event_date`, `aircraft_model`, `flight_phase`, `anomaly_list`, `component`, `primary_problem`, `reporter_role`). Free-text sections are omitted when not reported — never fabricated. `doc_text` lengths: p50 1,468 / p95 3,959 / max 12,648 chars (~367 / ~990 / ~3,162 tokens). Since p95 ≤ ~1,000 tokens, no chunking is needed — one report fits a retrieval document. CDF is on.

## 6. AI enrichment (sample, gated)

A 200-row sample (seed 42) was tagged with `ai_classify`: human vs. mechanical factor, maintenance-related (Y/N), severity (low/medium/high/critical), each with confidence and rationale. Model output lives in a **separate `_ai`-suffixed table** (`main.asrs.enrichment_sample_ai`), joined by ACN, so model-generated fields never mix with reporter-provided ones. Observed sample distributions: human factor 166 / mechanical 28 / both 6; maintenance-related 192/8 (the dataset is maintenance-skewed); severity low 18 / medium 79 / high 63 / critical 40. Severity confidence was <0.7 on 152/200 rows — flagged as the weak tag for the required manual review before any full-table run.

## 7. Solutions corpus

Seven FAA/GPO PDFs (~489 MB) were HEAD-verified and downloaded into `/Volumes/main/asrs/reference_docs/`: AMT Handbooks (General — FAA-H-8083-30B, Airframe, Powerplant; all 2023 editions), AC 43.13-1B w/ Change 1, AC 43.9-1G, AC 43-204 (cancelled — kept, status recorded), and 14 CFR Vol. 1, Parts 1-59 (2024; later superseded by current eCFR XML in Phase 2). `main.asrs.reference_doc_catalog` (14 rows) records source, date, URL, local copy, and status, plus reference-only always-current eCFR links (Parts 43/65/91/121/135/145) and the FAA AD database. Dates are never fabricated — unknown stays NULL. Parsing and indexing happen in Phase 2.

## 8. Data quality gate

All checks pass (results in `main.asrs.data_quality_summary`; EDA summary in `main.asrs.eda_summary`): raw = bronze = 7,637 ≥ silver = 7,600 with the difference being exactly the 37 duplicate-assessment rows; ACN unique and non-null in silver and documents; 0% null/empty `doc_text`; 0.0% of docs without a Narrative section; 10 randomly sampled `doc_text` rows readable, structured, and free of fabricated content; 0 duplicate full rows in silver.
