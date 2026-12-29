# Phase 2 Writeup — Retrieval Layer (NASA Aviation Safety Agent)

*Status: engineering complete 2026-12-29 on the v2 corpus (AD fleet-filter fix, ACs/handbooks indexed via PyMuPDF fallback, regulation slice redrafted, evaluation re-run — §4). Notebooks `06_reference_docs_download`, `06_parse_reference`, `07_index`, `08_retrieval_eval`, `09_tools` — committed to `main` (GitHub mirror `Mosizamani/nasa_avaition_safety_agent`). Human gates (§5) still open.*

Phase 2 made both corpora searchable and measured retrieval quality with numbers before any agent exists. Everything lives in `main.asrs`.

## 1. Corpus scope

**Corpus A — ASRS incident reports** (`main.asrs.report_documents`, 7,600 docs): full `doc_text` per report (narrative + synopsis + callback sections, incl. 34 populated Callback 2 sections), event dates 1997-11-01 → 2026-03-01. Built in Phase 1 (`03_documents`).

**Corpus B — FAA reference passages** (`main.asrs.reference_chunks`, **19,955 chunks / 1,480 docs**):

* **14 CFR (eCFR XML)** — 2,125 chunks across Parts 1, 5, 21, 23, 25, 33, 39, 43, 65, 91, 119, 121, 135, 145. Per-part eCFR XML; section tags give clean chunk boundaries.
* **Airworthiness Directives (Federal Register API + FR PDFs)** — 13,274 chunks (13,256 `.txt` + 18 `pdf_local`). Download filter fixed 2026-12-28: match the **manufacturer** in the title (Boeing, McDonnell Douglas, Airbus) and then check the **full** AD text for fleet models (737/757/767/777, A319/A320/A321, DC-9-8x/MD-8x/MD-90) — FR titles name the manufacturer, not the model, and FR-issue PDFs can bundle multiple ADs beyond the first 20k chars. Non-fleet PDF ADs were retired to `_out_of_fleet/` (kept, not deleted); every exclusion is explained by catalog `status`.
* **ACs and handbooks — indexed via PyMuPDF fallback** (2026-12-28): `ai_parse_document` is workspace-blocked, so PDFs are parsed locally with `pymupdf` and cached in `main.asrs.reference_parsed_elements` (keyed on `(local_path, parser)` — no file is parsed twice). 2,486 AC + 2,070 handbook chunks, `source_format='pdf_local'`.

Catalog: `main.asrs.reference_doc_catalog` — 3,729 rows / 3,699 distinct `doc_id`; statuses (`downloaded`, `exists`, `cancelled`, `out_of_fleet`) explain every exclusion.

## 2. Parsing & chunking choices

* **Heading-based chunker chosen over `ai_prep_search` (Beta)**: ai_prep_search's 20-page sample produced chunks of 140–4,406 tokens vs. the 500–1,000 target. Our chunker targets ~750 tokens (TARGET_CHARS 3,000 = flush point, MAX_CHARS 4,500 = hard ceiling, OVERLAP_CHARS 300), keeps section headings with content, never splits mid-paragraph or mid-table.
* **Cap fix v2 (2026-12-29)** — flush the buffer *before* appending an oversized piece instead of splitting oversized elements (only 13 elements corpus-wide exceeded 4,500 chars, so the v1 split never fired). Observed v2 sizes: `pdf_local` p95 ≤ 1,203 / max 1,375 tokens (5,498 chars); AD `.txt` avg 649 / p95 789 / max 1,200; CFR `.xml` avg 407 tokens.
* Writes are per-document `MERGE` (delete + insert per `doc_id`), so a failed doc no longer wipes good chunks; parsed elements are cached so no PDF is parsed twice.
* Every `chunk_text` is prefixed `[Source: title | chapter | section | Pages x–y]` so retrieved passages are self-describing for the agent and judges.
* Change Data Feed enabled on `reference_chunks`.
* `chunk_id` collision bug fixed 2026-12-19 (see commit 2781f00).

## 3. Index configuration

* **Endpoint**: `asrs_vs_endpoint` — STANDARD, state ONLINE (id `2c4a3963-4741-4b27-ab91-bcaa825b91ea`).
* **Embedding model**: `databricks-gte-large-en` (served by the workspace).
* **Index A** `main.asrs.report_documents_index`: Delta Sync, pk `acn`, embeds `doc_text`; synced filter columns `event_date`, `aircraft_model`, `flight_phase`, `anomaly_list`, `component`, `primary_problem`, `reporter_role`. 7,600 rows, `ONLINE_NO_PENDING_UPDATE`, count == source.
* **Index B** `main.asrs.reference_chunks_index`: Delta Sync, pk `chunk_id`, embeds `chunk_text`; synced `doc_id`, `doc_type`, `section_path`, `doc_status`, page columns. 19,955 rows, `ONLINE_NO_PENDING_UPDATE`, count == source (re-synced and confirmed 2026-12-29).
* **Reranker**: `databricks_reranker` not enabled for this workspace → all evaluation is ANN vs HYBRID (08 degrades gracefully and picks the RR config up if the feature is ever enabled).

## 4. Retrieval evaluation

Eval set `main.asrs.eval_retrieval` — **80 queries (v2, 2026-12-29)**, all distinct, 0 malformed, all `expert_checked=false` (LLM-drafted by `system.ai.meta-llama-3-3-70b-instruct`, temperature 0.2; `source_ref` keeps provenance; 10-column schema includes `reviewed_by` / `reviewed_at` / `review_note` for the §5 review):

* 30 similar-cases (5 × 6 largest `primary_problem` categories, seed 42, paraphrased — not copied — from held-out reports)
* 30 guidance (20 CFR/AD from the v1 set, seed 43 + 10 new AC/handbook queries, seed 46, added once PDFs were indexed)
* 20 regulation (redrafted 2026-12-29 from **substantive rule sections only**: ≥800 chars body text, no definitions / `[Reserved]` / applicability-only chunks, parts 43/65/91/121/135/145, rn ≤ 4 per part, seed 45; a 6+-consecutive-word copy filter rejected 0 drafts)

**Results, k=10, gte-large-en** (single-relevant-id labels: Recall@10 / MRR / nDCG@10) — v2 corpus, v1 baseline in parentheses:

| Query type | ANN | HYBRID |
| --- | --- | --- |
| similar_cases | 0.467 / 0.322 / 0.358 (unchanged) | 0.500 / 0.461 / 0.471 (unchanged) |
| guidance | 0.433 / 0.365 / 0.382 (was 0.250 / 0.212 / 0.222) | 0.467 / 0.338 / 0.370 (was 0.300 / 0.173 / 0.204) |
| regulation | 0.200 / 0.100 / 0.124 (was 0.000) | 0.150 / 0.100 / 0.113 (was 0.000) |
| **overall (80 q)** | **0.388 / 0.283 / 0.309** (was 0.271 / 0.199 / 0.217) | **0.400 / 0.325 / 0.344** (was 0.300 / 0.247 / 0.260) |

**Winning config: HYBRID, k=10** (nDCG@10 0.344 vs 0.309) — better on every overall metric. The v1 regulation 0.000 was **eval construction, not an index failure**: after the §3 redraft the slice reaches 0.150–0.200 Recall@10. Both v2 configs logged to MLflow experiment `/Users/mzamaniturk@sandiego.edu/nasa_asrs_retrieval_eval` (runs `ANN_k10_gte-large-en`, `HYBRID_k10_gte-large-en`, tag `corpus_version=v2_ads_fixed_pdf_local`) with per-type metrics and per-query artifacts; rank-50 probe: no slice below Recall@10 = 0.05, so no deeper probe was needed.

Supporting §4 findings: ANN/HYBRID divergence is worst on acronyms (MEL, RII, AD) and very short queries ("fuel leak"); part numbers effectively need HYBRID; SQL `vector_search` filters only support equality/IN (no `!=` — IN allowlist used for `doc_status`).

## 5. Expert agreement (20-query check) — PENDING

The human gates are **not yet done** and the numbers above should be read as LLM-labeled baselines:

* all 80 queries await human review (`expert_checked=false`); the expert loop (1–2 maintenance inspectors / A&P mechanics judging top-5 results for 20 questions) has not started — those labels seed Phase 4. The export is ready: 20 questions (8 similar-case, 6 guidance, 6 regulation) × top-5 HYBRID = 100 judgments in `main.asrs.expert_labeling_export`; labels land in `main.asrs.expert_relevance_labels`.
* ~~the regulation slice must be redrafted before its 0.0 is meaningful~~ — **done 2026-12-29**: redrafted from substantive rule sections and now scores 0.150–0.200 Recall@10 (§4).

## 6. Agent tools (`09_tools`, Unity Catalog functions in `main.asrs`)

| Function | Purpose | Verification |
| --- | --- | --- |
| `search_similar_reports(query, aircraft_model, flight_phase, date_from, date_to, num_results)` | similar cases, HYBRID on Index A | filters return only matching rows; 8/8 smoke tests |
| `search_guidance(query, doc_type, num_results)` | CFR/AD/AC/handbook passages, HYBRID on Index B | doc_type + cancelled-exclusion verified |
| `get_report(acn)` | full report from `reports_silver` | exactly 1 row for a real ACN, 0 for unknown |
| `asrs_report_counts(dimension, keyword, aircraft_model, min_date, max_date)` | counts by component / anomaly / phase / year / primary_problem / total | totals match direct SQL exactly (B757-200 491, anomaly 420, keyword brake 172) |

Every function, parameter, and output column carries an agent-facing COMMENT (verified in `main.information_schema.routines`) — this is what an LLM agent reads to pick tools. The **AI Playground tool-selection test** (attach a model, confirm it picks the right tool) remains a manual step — instructions in 09_tools §6 Notes.

## 7. Tracing (Phase 4 ready)

Traced python wrappers over the UC functions (UC SQL functions cannot emit spans): `search_similar_reports_traced` / `search_guidance_traced` as `RETRIEVER` spans returning `{id, text, metadata}` documents, `get_report_traced` as `TOOL`, `find_similar_cases` as a `CHAIN`. Verified 6 traces / 6 RETRIEVER spans / 30 retrieved ACN+chunk ids in experiment `/Users/mzamaniturk@sandiego.edu/nasa_asrs_tracing`, including the nested Phase 4 shape `CHAIN > RETRIEVER > TOOL` that the groundedness / retrieval judges consume.

## 8. Known weaknesses

1. ~~Regulation slice scores 0.0~~ **resolved 2026-12-29** — redrafted from substantive rule sections; now 0.150–0.200 Recall@10 (§4).
2. **Reranker workspace-blocked** — re-run the 08 comparison when enabled.
3. **Single-relevance labels** lower-bound recall; similar-case recall measures self-retrieval, not cluster quality.
4. **SQL `vector_search` has no `filters` argument** on this runtime — tools filter post-search on synced columns with a fixed 100-row over-fetch, so very narrow filters can return fewer than `num_results` rows (raise `num_results`); `flight_phase` matches ASRS values exactly, including combined ones like `Parked; Taxi`.
5. **Hybrid RRF scores** rank within one query but are not comparable across queries.
6. **ACs/handbooks indexed via PyMuPDF fallback** — `ai_parse_document` is still blocked; flip `USE_AI_PARSE=True` when access returns (the element cache is keyed on `(local_path, parser)`, so both parsers' outputs coexist).
7. Open human gates: §5 review of the 80 v2 queries, the expert relevance loop, the AI Playground tool-selection test, and Phase 1's `enrichment_review_30` (04_enrich §5d). 06's parse/check/eval runs now work on serverless — no classic-cluster run needed.

## 9. Reproducibility & operations

* All Phase 2 notebooks are committed and pushed to `main`; repo verified clean after each commit.
* **Re-parse job: deferred (optional item)**. 06's download requires a classic cluster with outbound internet plus manual downloads, so an end-to-end 06→07 job is not currently schedulable; both indexes use triggered Delta Sync, so they re-sync automatically whenever the source tables change — a job is only needed once 06's environment prerequisites are solved.
* Engineering lessons (Databricks `CREATE OR REPLACE FUNCTION ... RETURNS TABLE` syntax; qualify TVF parameters with the function name to avoid column shadowing; `vector_search`/`LIMIT` foldability in function bodies; MLflow `TraceInfo.timestamp_ms`) are recorded in 09_tools notes cells and the project memory.