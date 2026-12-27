# 06 reference-document download evidence

## Verified baseline — 2026-12-15

The Phase 1 legacy catalog was aligned to 06's canonical schema without a download run:

- `main.asrs.reference_doc_catalog`: **14 rows**, 14 distinct `doc_id` values.
- Seven `exists` rows retain local files; seven `reference-only` rows remain web sources.
- One expected `cancelled` row: AC 43-204. Six `reference-only` eCFR rows and the AD database have no `downloaded_at`; this is not a failure.
- All 14 source URLs are populated; no download has been performed by 06.

Canonical columns: `doc_type`, `doc_id`, `title`, `version_or_date`, `source_url`, `local_path`, `status`, `note`, `downloaded_at`.

## Final run — 2026-12-15

Download run of `06_reference_docs_download` on a classic cluster with internet access (final evidence cell output):

| Evidence | Result |
|---|---|
| Run finished at (UTC) | 2026-12-15T23:50:21Z |
| Catalog rows / distinct doc IDs | 249 / 230 |
| Local / reference-only / cancelled rows | 240 / 9 / 1 |
| Rows requiring manual follow-up | 3 |
| Manual downloads | none recorded |

Reference-only, `exists`, and `downloaded` statuses do not require manual follow-up. Only `failed`, `not_found` and similar attention statuses are listed below. 249 rows vs 230 distinct `doc_id` is expected: multi-part PDFs (e.g. `AC_43.13-1B_part2.pdf`) share one `doc_id`.

Status counts by `doc_type` (catalog persist cell):

| doc_type | status | rows |
|---|---|---|
| advisory_circular | downloaded | 49 |
| advisory_circular | exists | 2 |
| advisory_circular | cancelled | 1 |
| advisory_circular | not_found | 2 |
| airworthiness_directive | downloaded | 169 |
| airworthiness_directive | failed | 1 |
| cfr | downloaded | 14 |
| handbook | exists | 3 |
| regulation | reference-only | 6 |
| regulation | superseded | 1 |
| database | reference-only | 1 |

Rows requiring manual follow-up:

| doc_type | doc_id | title | status | note |
|---|---|---|---|---|
| advisory_circular | AC 00-45 | Aviation Weather Services | not_found | — |
| advisory_circular | AC 00-6 | Aviation Weather | not_found | — |
| airworthiness_directive | FR 00-5330 | Airworthiness Directives; Airbus Model A319 and A321 Series Airplanes | failed | 404 Client Error on Federal Register raw-text URL |

## Parse and chunk evidence — 2026-12-19

`06_parse_reference` re-run after the `overwriteSchema` fix. Chunks by `source_format` (step-9 check 3; the four check queries now live as SQL cells "Check 1–4" in the notebook):

| source_format | doc_type | docs | n_chunks | avg tokens | p95 tokens | max tokens |
|---|---|---|---|---|---|---|
| txt | airworthiness_directive | 169 | 1,120 | 660 | 804 | 1,168 |
| xml | cfr | 14 | 2,125 | 407 | 795 | 853 |
| pdf | — | 0 | 0 | — | — | — |

Total: **3,245 chunks across 183 documents**. XML chunks average below the ~500-token target because each CFR section (`DIV8 TYPE="SECTION"`) is kept as one chunk and sections are never split mid-paragraph; TXT chunks sit inside the 500–1,125 token target band.

### Step-9 checks (run 2026-12-19)

| Check | Result |
|---|---|
| 1. Nothing superseded / reference-only indexed | PASS — 0 rows |
| 2. `chunk_id` unique | PASS — 3,245 rows = 3,245 distinct IDs |
| 3. Chunk sizes per `source_format` | PASS — table above; txt within target, xml below target by design |
| 4. Every local document produced chunks | 56 rows (37 documents) — explained below |

Check 4's 56 rows are the 55 catalog rows covering 36 PDF documents (all ACs incl. cancelled AC 43-204 by design, the three AMT handbooks, and the two legacy PDFs) plus FR 00-5330 (failed download, empty file). Every PDF parse failed with `PERMISSION_DENIED: Access to this model is disabled for your workspace` on `ai_parse_document` — an account-level model-access setting, not a code issue. Once workspace AI-function model access is granted, re-run the processing cell in `06_parse_reference` to fill in the PDF chunks and re-run these checks.

Change Data Feed: `delta.enableChangeDataFeed = true` (verified via `SHOW TBLPROPERTIES`).

### Parse cost (AI_FUNCTIONS — ai_parse_document; LIST PRICE, not contract price)

| usage day | SKU | usage | est. cost USD |
|---|---|---|---|
| 2026-12-15 | PREMIUM_SERVERLESS_REAL_TIME_INFERENCE_US_EAST_OHIO | 184.31 | 12.9015 |
| 2026-12-16 | PREMIUM_SERVERLESS_REAL_TIME_INFERENCE_US_EAST_OHIO | 175.76 | 12.3030 |

Total ≈ **$25.20** (list price) for the 2026-12-15 full PDF parse; the 12-16 row is the same run's billing lag. The 2026-12-19 re-run added $0 in AI_FUNCTIONS: every PDF parse was blocked at the permission check, and the XML and TXT routes parse locally. The committed cost cell only looks back 2 days, so it returns no rows today; the table above comes from the same query with the window extended to 2026-12-14.

## AD filter failure — confirmed 2026-12-27 (finish-list §1a)

Probe over the 170 `airworthiness_directive` rows (maker extracted from the Federal Register title):

```sql
SELECT regexp_extract(title, 'Directives; (.*?)( Model| Airplanes|$)', 1) AS maker, count(*) AS n
FROM main.asrs.reference_doc_catalog
WHERE doc_type = 'airworthiness_directive'
GROUP BY 1 ORDER BY 2 DESC
```

| maker (from AD title) | rows |
|---|---|
| Airbus | 164 |
| Eurocopter France | 2 |
| BFGoodrich Main Brake Assemblies as Installed on Airbus | 1 |
| Airbus A318, A319, A320, and A321 Series | 1 |
| Boeing 737-600, -700, -700C, and -800 Series | 1 |
| Airbus A318, A319, A320, A321 Series | 1 |

**The 2026-12-15 model-name filter was broken:** Federal Register AD titles name the *manufacturer*, not the model, so `AD_TITLE_FILTER` values like "Boeing 737" almost never match. Result: 169/170 downloaded ADs are Airbus-family; the B757-heavy report corpus had essentially no Boeing ADs, plus two stray Eurocopter ADs that slipped in on substring matches.

**Fixes applied 2026-12-27 (finish-list §1b–1f):**

- §1b `AD_TITLE_FILTER` now matches manufacturers: `The Boeing Company`, `McDonnell Douglas`, `Airbus`.
- §1c the AD text is checked after download (`ad_matches_fleet`, first 20,000 chars): `MODEL_PATTERNS = \b(737|757|767|777|A319|A320|A321|DC-9-8\d|MD-8\d|MD-90)\b`. Non-fleet ADs keep a catalog row with `status='out_of_fleet'` but the file is deleted, so every exclusion is explained in the catalog. Previously downloaded non-fleet ADs (Eurocopter, BFGoodrich) are swept the same way.
- §1d matched models are recorded in the catalog `note` as `models=737;757`, so Phase 3 can filter ADs by aircraft.
- §1e FR 00-5330 falls back to its official `pdf_url` when the raw-text URL 404s; if both fail the row is `status='skipped'`, `note='404 on raw text'`.
- §1f AC 00-6 and AC 00-45 were dropped from `ADVISORY_CIRCULARS` (both replaced by the Aviation Weather Handbook FAA-H-8083-28; weather is low priority for maintenance). Their catalog rows are retired to `status='dropped'` with the reason in `note`.

Internet access from a serverless session was verified against the Federal Register API before the re-run (HTTP 200; ~130–175 manufacturer-matched ADs per sample year).

## AD re-download — final run 2026-12-27 (fleet filter active)

Executed on serverless compute (the notebook's cell code verbatim; its classic-cluster attachment is dead). The pass completed after two interrupted resumes — the run is idempotent, existing files are re-verified locally instead of re-downloaded.

| Evidence | Result |
|---|---|
| Run finished at (UTC) | 2026-12-27T19:49:36Z (final pass) |
| Manufacturer-matched ADs processed (2000–2026) | 3,636 |
| Fleet-matched ADs kept locally | **1,443** (1,430 `exists` + 13 `downloaded`, incl. PDF fallbacks where the FR raw text 404s) |
| Out-of-fleet ADs rejected (file deleted, row kept, `models=` / out-of-fleet note) | 2,208 |
| Legacy non-fleet ADs retired by the fleet sweep | 2 |
| Catalog rows / distinct doc IDs | **3,731 / 3,699** (was 249 / 230) |
| Local / reference-only / cancelled | 3,722 / 9 / 1 |
| Rows requiring manual follow-up | **0** (was 3) |

Status counts by `doc_type` (catalog persist cell, after retirements):

| doc_type | status | rows |
|---|---|---|
| advisory_circular | downloaded | 49 |
| advisory_circular | exists | 2 |
| advisory_circular | cancelled | 1 |
| advisory_circular | dropped | 2 |
| airworthiness_directive | downloaded | 13 |
| airworthiness_directive | exists | 1,430 |
| airworthiness_directive | out_of_fleet | 2,208 |
| airworthiness_directive | skipped | 1 |
| cfr | downloaded | 14 |
| handbook | exists | 3 |
| regulation | reference-only | 6 |
| regulation | superseded | 1 |
| database | reference-only | 1 |

The three former attention rows are resolved by design: AC 00-6 / AC 00-45 are `dropped` (replaced by the Aviation Weather Handbook, FAA-H-8083-28) and FR 00-5330 is `skipped` (`404 on raw text`).
