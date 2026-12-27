# Phase 2 Writeup — Retrieval Layer (NASA Aviation Safety Agent)

*Status: complete 2026-12-27. Notebooks `06_reference_docs_download`, `06_parse_reference`, `07_index`, `08_retrieval_eval`, `09_tools` — all committed and pushed to `main` (GitHub mirror `Mosizamani/nasa_avaition_safety_agent`).*

Phase 2 made both corpora searchable and measured retrieval quality with numbers before any agent exists. Everything lives in `main.asrs`.

## 1. Corpus scope

**Corpus A — ASRS incident reports** (`main.asrs.report_documents`, 7,600 docs): full `doc_text` per report (narrative + synopsis + callback sections, incl. 34 populated Callback 2 sections), event dates 1997-11-01 → 2026-03-01. Built in Phase 1 (`03_documents`).

**Corpus B — FAA reference passages** (`main.asrs.reference_chunks`, 3,245 chunks, all `doc_status='downloaded'`):

* **14 CFR (eCFR XML)** — 2,125 chunks across Parts 1, 21, 23, 25, 33, 43, 45, 91, 119, 121, 135, 145. The 2024 CFR PDF was replaced with current per-part eCFR XML; section tags give clean chunk boundaries.
* **Airworthiness Directives (Federal Register API)** — 1,120 chunks, filtered to the top reported aircraft families (B737, B757, B767, B777, A320, A319, MD-80).
* **ACs / handbooks deferred**: `ai_parse_document` is workspace-blocked (same class of block as the reranker), so ACs and the three FAA handbooks (FAA-H-8083-30B family) are cataloged but not parsed or indexed.

Catalog: `main.asrs.reference_doc_catalog` (14 rows, 14 distinct `doc_id`, aligned to 06's canonical schema; 1 cancelled AC excluded from search).

## 2. Parsing & chunking choices

* **Heading-based chunker chosen over `ai_prep_search` (Beta)**: ai_prep_search's 20-page sample produced chunks of 140–4,406 tokens vs. the 500–1,000 target. Our chunker targets ~750 tokens (3,000 chars hard cap / 4,500 soft / 300 overlap), keeps section headings with content, never splits mid-paragraph or mid-table.
* Observed averages ~850–1,188 tokens per document. Known outlier: AC 43.13-1B max 8,055 tokens (a single large table element, never split — acceptable at baseline).
* Every `chunk_text` is prefixed `[Source: title | chapter | section | Pages x–y]` so retrieved passages are self-describing for the agent and judges.
* Change Data Feed enabled on `reference_chunks`.
* `chunk_id` collision bug fixed 2026-12-19 (see commit 2781f00).

## 3. Index configuration

* **Endpoint**: `asrs_vs_endpoint` — STANDARD, state ONLINE (id `2c4a3963-4741-4b27-ab91-bcaa825b91ea`).
* **Embedding model**: `databricks-gte-large-en` (served by the workspace).
* **Index A** `main.asrs.report_documents_index`: Delta Sync, pk `acn`, embeds `doc_text`; synced filter columns `event_date`, `aircraft_model`, `flight_phase`, `anomaly_list`, `component`, `primary_problem`, `reporter_role`. 7,600 rows, `ONLINE_NO_PENDING_UPDATE`, count == source.
* **Index B** `main.asrs.reference_chunks_index`: Delta Sync, pk `chunk_id`, embeds `chunk_text`; synced `doc_id`, `doc_type`, `section_path`, `doc_status`, page columns. 3,245 rows, `ONLINE_NO_PENDING_UPDATE`, count == source.
* **Reranker**: `databricks_reranker` not enabled for this workspace → all evaluation is ANN vs HYBRID (08 degrades gracefully and picks the RR config up if the feature is ever enabled).

## 4. Retrieval evaluation

Eval set `main.asrs.eval_retrieval` — 70 queries, all distinct, 0 malformed, all `expert_checked=false` (LLM-drafted by `system.ai.meta-llama-3-3-70b-instruct`, temperature 0.2; `source_ref` keeps provenance for human review):

* 30 similar-cases (5 × 6 largest `primary_problem` categories, seed 42, paraphrased — not copied — from held-out reports)
* 20 guidance (10 CFR one-per-part + 10 AD one-per-directive, seed 43)
* 20 regulation (rn≤2 per CFR part, seed 44)

**Results, k=10, gte-large-en** (single-relevant-id labels: Recall@10 / MRR / nDCG@10):

| Query type | ANN | HYBRID |
| --- | --- | --- |
| similar_cases | 0.467 / 0.322 / 0.358 | 0.500 / 0.461 / 0.471 |
| guidance | 0.250 / 0.212 / 0.222 | 0.300 / 0.173 / 0.204 |
| regulation | 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / 0.000 |
| **overall (70 q)** | **0.271 / 0.199 / 0.217** | **0.300 / 0.247 / 0.260** |

**Winning config: HYBRID, k=10** — better on every overall metric, decisively on similar_cases (MRR +43%). Guidance is mixed (HYBRID Recall@10 better, ANN MRR/nDCG marginally better). Both configs logged to MLflow experiment `/Users/mzamaniturk@sandiego.edu/nasa_asrs_retrieval_eval` (runs `ANN_k10_gte-large-en`, `HYBRID_k10_gte-large-en`) with per-type metrics and per-query artifacts.

Supporting §4 findings: ANN/HYBRID divergence is worst on acronyms (MEL, RII, AD) and very short queries ("fuel leak"); part numbers effectively need HYBRID; SQL `vector_search` filters only support equality/IN (no `!=` — IN allowlist used for `doc_status`).

## 5. Expert agreement (20-query check) — PENDING

The human gates are **not yet done** and the numbers above should be read as LLM-labeled baselines:

* all 70 queries await human review (`expert_checked=false`); the expert loop (1–2 maintenance inspectors / A&P mechanics judging top-5 results for ~20 queries) has not started — those labels seed Phase 4.
* the regulation slice (§4 table) is an eval-construction artifact, not an index failure: a rank-50 probe showed the labeled chunk outside the top-50 and 2 of 5 probed sources were Part 1 § 1.1 definitions lists; the slice must be redrafted from substantive rule sections before its 0.0 is meaningful.

## 6. Agent tools (`09_tools`, Unity Catalog functions in `main.asrs`)

| Function | Purpose | Verification |
| --- | --- | --- |
| `search_similar_reports(query, aircraft_model, flight_phase, date_from, date_to, num_results)` | similar cases, HYBRID on Index A | filters return only matching rows; 8/8 smoke tests |
| `search_guidance(query, doc_type, num_results)` | CFR/AD passages, HYBRID on Index B | doc_type + cancelled-exclusion verified |
| `get_report(acn)` | full report from `reports_silver` | exactly 1 row for a real ACN, 0 for unknown |
| `asrs_report_counts(dimension, keyword, aircraft_model, min_date, max_date)` | counts by component / anomaly / phase / year / primary_problem / total | totals match direct SQL exactly (B757-200 491, anomaly 420, keyword brake 172) |

Every function, parameter, and output column carries an agent-facing COMMENT (verified in `main.information_schema.routines`) — this is what an LLM agent reads to pick tools. The **AI Playground tool-selection test** (attach a model, confirm it picks the right tool) remains a manual step — instructions in 09_tools §6 Notes.

## 7. Tracing (Phase 4 ready)

Traced python wrappers over the UC functions (UC SQL functions cannot emit spans): `search_similar_reports_traced` / `search_guidance_traced` as `RETRIEVER` spans returning `{id, text, metadata}` documents, `get_report_traced` as `TOOL`, `find_similar_cases` as a `CHAIN`. Verified 6 traces / 6 RETRIEVER spans / 30 retrieved ACN+chunk ids in experiment `/Users/mzamaniturk@sandiego.edu/nasa_asrs_tracing`, including the nested Phase 4 shape `CHAIN > RETRIEVER > TOOL` that the groundedness / retrieval judges consume.

## 8. Known weaknesses

1. **Regulation eval slice scores 0.0** for eval-construction reasons (§5) — redraft before quoting regulation numbers.
2. **Reranker workspace-blocked** — re-run the 08 comparison when enabled.
3. **Single-relevance labels** lower-bound recall; similar-case recall measures self-retrieval, not cluster quality.
4. **SQL `vector_search` has no `filters` argument** on this runtime — tools filter post-search on synced columns with a fixed 100-row over-fetch, so very narrow filters can return fewer than `num_results` rows (raise `num_results`); `flight_phase` matches ASRS values exactly, including combined ones like `Parked; Taxi`.
5. **Hybrid RRF scores** rank within one query but are not comparable across queries.
6. **ACs/handbooks not in the index** (`ai_parse_document` blocked) — guidance coverage is CFR + ADs only.
7. Open human gates: §5 review of 70 queries, expert loop, AI Playground tool-selection test, and 06's final run on a classic cluster with outbound internet.

## 9. Reproducibility & operations

* All Phase 2 notebooks are committed and pushed to `main`; repo verified clean after each commit.
* **Re-parse job: deferred (optional item)**. 06's download requires a classic cluster with outbound internet plus manual downloads, so an end-to-end 06→07 job is not currently schedulable; both indexes use triggered Delta Sync, so they re-sync automatically whenever the source tables change — a job is only needed once 06's environment prerequisites are solved.
* Engineering lessons (Databricks `CREATE OR REPLACE FUNCTION ... RETURNS TABLE` syntax; qualify TVF parameters with the function name to avoid column shadowing; `vector_search`/`LIMIT` foldability in function bodies; MLflow `TraceInfo.timestamp_ms`) are recorded in 09_tools notes cells and the project memory.