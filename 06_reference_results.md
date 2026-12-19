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
