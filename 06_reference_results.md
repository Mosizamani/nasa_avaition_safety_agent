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

## Full parse — first run 2026-12-27 (evening, uncommitted)

Executed on serverless via the processing cell (verbatim) with the PyMuPDF local parser + `reference_parsed_elements` cache. One write bug found and fixed en route: Delta rejects subqueries in MERGE's `WHEN NOT MATCHED BY SOURCE ... THEN DELETE` condition (`DELTA_UNSUPPORTED_SUBQUERY`), so the per-doc cleanup now runs as a plain `DELETE` before a simple upsert MERGE (cell patched).

| Evidence | Result |
|---|---|
| Chunks / documents written | **19,717 / 1,493** |
| advisory_circular (pdf_local) | 2,323 chunks / 33 docs |
| airworthiness_directive — txt | 13,256 chunks / 1,427 docs |
| airworthiness_directive — pdf_local | 111 chunks / 16 docs |
| cfr (xml) | 2,125 chunks / 14 docs (unchanged) |
| handbook (pdf_local) | 1,902 chunks / 3 docs |
| Check 2 — chunk_id unique | PASS (19,717 = 19,717) |
| Check 4 — every indexable doc has chunks | PASS (0 rows) |
| Check 1 — nothing excluded indexed | **FAIL — 13 rows** (see below) |
| Chunk sizes | txt avg 649 / p95 789 / max 1,200 tok; xml avg 407 / p95 795; pdf_local avg ~1,089 / p95 ~1,350 / max 2,396 tok (**cap exceeded**, see below) |
| Index B sync | pending (3,245 indexed of 19,717 source rows at last check; DELTA_SYNC triggered) |

### Open item A — PDF-fallback ADs skipped the fleet check (check 1: 13 rows)

When the FR raw text 404'd, the downloader saved the official PDF without applying the fleet check, so 14 non-fleet ADs have `downloaded`/`exists` PDF rows (11 also have a correct `out_of_fleet` txt row; 3 are legacy 2000-era rows). Root cause fixed in the AD cell — the PDF fallback now extracts the PDF text (PyMuPDF) and applies the same `MODEL_PATTERNS` check, deleting the file and recording `out_of_fleet` on no match.

Dry-run fleet check of all 16 PDF-fallback ADs (deletion of the 14 held for user confirmation — Auto Mode):

| Verdict | ADs |
|---|---|
| KEEP (fleet) | FR 00-5330 (A319/A320/A321), FR 2016-30048 (757/767) |
| RETIRE (non-fleet) | FR 00-5331, FR 00-5332, FR 00-6159, FR 2016-30020, FR 2016-30032, FR 2016-30053, FR 2016-30116, FR 2016-30117, FR 2016-30280, FR 2016-30411, FR 2016-30842, FR 2016-31239, FR 2016-31693, FR 2016-31868 |

### Open item B — pdf_local chunks exceeded the 4,500-char cap

The PDF chunker appended whole elements without splitting, so a single large text block pushed chunks past the ceiling (p95 ~5,400 chars, max ~9,600). Fixed in the chunking cell: oversized elements are now split into `MAX_CHARS` pieces with `OVERLAP_CHARS` stride (same strategy as `pack_paragraphs`), flushing at the cap.

**Pending re-run** (after the item-A retirement is confirmed): re-run the processing cell — PDF elements are already cached, so the re-chunk is fast — then re-run checks 1–4 and confirm Index B sync.

## Full parse — v2 corpus final 2026-12-28 (retirement + cap fix v2 + re-run)

### Item A resolved — fleet check on PDF-fallback ADs

Before retiring, each of the 14 candidates was listed with FR number, title, extracted-text length and full-text model matches (`MODEL_PATTERNS` scanned over the *entire* extracted text, not just the downloader's head-20k window):

- **Kept (fleet-relevant, 3 of 16):** FR 00-5330 (A319/A321); FR 2016-30048 — the FR issue PDF bundles the Boeing 767-200/-300 AD (757/767 service bulletins) alongside the Airbus Helicopters rule named in its title; FR 00-5331 — the PDF bundles the A300/A300-600 rule from its title *plus* the fleet A319/A321 AD 2000-05-08 (RAT actuator) beyond the 20k-char check window. Both bundles are documented in the catalog `note`.
- **Retired (13):** FR 00-5332, 00-6159, 2016-30020, 2016-30032, 2016-30053, 2016-30116, 2016-30117, 2016-30280, 2016-30411, 2016-30842, 2016-31239, 2016-31693, 2016-31868 — zero fleet-model matches anywhere in their full extracted text (covered models: A330/A340, A300/A310, B787, Airbus helicopters, C-212/C-295). Their PDFs were **moved, not deleted**, to `/Volumes/main/asrs/reference_docs/_out_of_fleet/` (no `.json` sidecars existed); catalog rows set to `out_of_fleet` with the new path in `local_path` and the reason in `note`; their 93 chunks removed.
- Resolved 2026-12-28: the stale duplicate txt-path rows for FR 00-5330 and FR 2016-30048 (left over from the failed raw-text downloads; the .txt files were never saved) were deleted after explicit user confirmation — one fleet PDF row per AD remains. Check 1 now returns 0 rows; the catalog is 3,729 rows / 3,699 distinct doc_ids.

### Item B resolved — chunk cap fix v2

The 2026-12-27 v1 fix only split *elements* larger than 4,500 chars — just 13 elements corpus-wide — so whole-element appends still overshot the buffer cap (the first re-run reproduced p95 ~5,400 / max ~8,792 chars with 2,527 chunks over). v2 (patched into the chunking cell, unit-tested) flushes the buffer **before** appending a piece that would cross `MAX_CHARS`; a `buffer_len > OVERLAP_CHARS` guard skips the pure 300-char overlap carry so no carry-only chunk is emitted. Chunk bodies now stay at ≤ `MAX_CHARS + OVERLAP_CHARS` (4,800 chars).

### Final v2 corpus

Re-chunked from the cached parse elements (no re-parse; PyMuPDF local, $0 AI-function cost).

| Evidence | Result |
|---|---|
| Chunks / documents | **19,955 / 1,480** |
| advisory_circular (pdf_local) | 2,486 chunks |
| airworthiness_directive — txt | 13,256 chunks |
| airworthiness_directive — pdf_local | 18 chunks (3 fleet PDF ADs) |
| cfr (xml) | 2,125 chunks |
| handbook (pdf_local) | 2,070 chunks |
| Check 1 — nothing excluded indexed | PASS (0 rows) after deleting the 2 stale txt-path rows (user-confirmed) |
| Check 2 — chunk_id unique | PASS (19,955 = 19,955) |
| Check 3 — chunk sizes | pdf_local avg 1,007–1,027 / p95 ≤ 1,203 / max 1,375 tok (5,498 chars; 5 chunks marginally over 5,100 from prefix + overlap carry); txt avg 649 / p95 789 / max 1,200 tok; xml avg 407 tok (by design) |
| Check 4 — every indexable doc has chunks | PASS (0 rows) |
| Spot-read | handbooks, ACs and FR 00-5331 sampled clean — structured prefixes, section paths, page ranges, no fabricated text |
| Index B sync | manually triggered with `sync_index()` (the index had been stuck at 3,245 rows since the 2026-12-27 write); re-embedding in progress at ~90–100 rows/min (~3 h for the remaining ~16.3k), final count to be confirmed |

All retirement operations are reversible: the moved PDFs sit under `_out_of_fleet/` and statuses/chunks can be restored by flipping the catalog rows and re-running the processing cell.
