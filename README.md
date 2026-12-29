# NASA Aviation Safety Agent

Turns raw NASA ASRS (Aviation Safety Reporting System) data into clean, governed Unity Catalog Delta tables and a measured retrieval layer, ready for an LLM-based aviation safety agent (Phase 1: data; Phase 2: AI Search / RAG over reports and FAA guidance, with retrieval evaluation — complete 2026-12-29; Phase 3: agent — readiness and model choice complete 2026-12-29).

Task plans are kept outside the repo.

## Data flow

```
/Volumes/main/default/asrs_db/ASRS_db.csv   (raw ASRS export, two-row header)
        │
        ▼
  01_ingest   →  main.asrs.reports_bronze        (raw, untouched, flattened names)
        │            main.asrs.column_dictionary   (old name → group__field mapping)
        ▼
  02_clean    →  main.asrs.reports_silver         (cleaned, no fabricated values, ACN PK, CDF on)
        ▼
  03_documents → main.asrs.report_documents       (one row per report, doc_text for retrieval, CDF on)

  04_enrich   →  gated AI tags for a manual review sample
  05_reference_docs →  historical Phase 1 reference seed (self-stops)
  06_reference_docs_download →  expanded Phase 2 corpus (fleet-filtered ADs; classic cluster or serverless with internet)
  06_parse_reference →  chunked corpus for retrieval (PDF via PyMuPDF local fallback + eCFR XML + AD text)
  07_index           →  AI Search indexes (A: ASRS reports, B: reference chunks), Delta Sync
  08_retrieval_eval  →  query experiments + retrieval evaluation (ANN vs HYBRID, MLflow)
  09_tools           →  UC agent functions + MLflow tracing

  00_eda      →  exploratory analysis of reports_silver (CSV fallback while building)
```

## Notebooks

| Notebook | Purpose | Writes |
| --- | --- | --- |
| `00_eda` | EDA on the cleaned data (falls back to the interim CSV subset) | – |
| `01_ingest` | Fix the two-row header (`group__field` snake_case), verify ACN uniqueness, load raw bronze | `main.asrs.reports_bronze`, `main.asrs.column_dictionary` |
| `02_clean` | Recompute nulls on correct headers, no-fabrication imputation, typed columns, array fields, dedupe on ACN | `main.asrs.reports_silver` |
| `03_documents` | Build structured `doc_text` per report + filter fields; no chunking needed at observed lengths | `main.asrs.report_documents` |
| `04_enrich` | Sample-only AI enrichment; full run gated on manual review | `main.asrs.enrichment_sample_ai` |
| `05_reference_docs` | Historical Phase 1 reference seed — self-stops with a note pointing to 06 | `main.asrs.reference_doc_catalog` |
| `06_reference_docs_download` | Phase 2 corpus expansion: maintenance ACs, focused ADs, current eCFR XML | `main.asrs.reference_doc_catalog` + volume files |
| `06_parse_reference` | Parse and chunk the corpus for retrieval (PDFs via PyMuPDF local fallback — `ai_parse_document` is workspace-blocked; eCFR XML by section, AD text by paragraph; element cache + per-document MERGE; CDF on) | `main.asrs.reference_chunks`, `main.asrs.reference_parsed_elements` |
| `07_index` | Build the two AI Search indexes (Delta Sync) over ASRS reports and reference chunks | `main.asrs.report_documents_index`, `main.asrs.reference_chunks_index` |
| `08_retrieval_eval` | Smoke-test queries (ANN vs HYBRID vs reranker), filter tests, 80-query v2 eval set + Recall/MRR/nDCG, MLflow runs (HYBRID nDCG@10 0.344), expert-labeling export | `main.asrs.eval_retrieval`, `main.asrs.expert_labeling_export` |
| `09_tools` | Four UC agent functions (`search_similar_reports`, `search_guidance`, `get_report`, `asrs_report_counts`) + MLflow tracing wrappers | UC functions in `main.asrs` |
| `10_readiness_check` | Phase 3 readiness: chat-model tool-calling probe (7/8 models return real `tool_calls`), mini agent loop vs the real UC functions on the frozen T1–T10 set, three-model comparison (agent model chosen: `databricks-qwen35-122b-a10b`) | `main.asrs.readiness_tool_choice`, `main.asrs.eval_agent`, `main.asrs.agent_runs` |

The original exploration notebook (`nasa_avaition_safety_agent`) is kept as history; the interim cleaned export lives at `/Volumes/main/default/asrs_db/ASRS_db_subset.csv`.

## Design docs

* [Architecture](docs/architecture.md) — system overview, pipeline diagram, components and status
* [Human-in-the-loop design](docs/human_in_the_loop.md) — decision / development / monitoring loops, grounding rules, escalation triggers
* [Phase 2 writeup](phase2_writeup.md) — corpus scope, parsing/chunking choices, index config, eval results, known weaknesses
* [Phase 3 writeup](phase3_writeup.md) — model choice and readiness evidence (in progress)

## Key data decisions

* The raw CSV has a **two-row header** (group row + field row); it must be flattened to `group__field` names. The original notebook's >90%-null column drops were decided on misread columns and are not reused.
* **No-fabrication rule:** categorical fields get `"Not Reported"`; text fields (Synopsis, Narratives, Callback) stay null; the operator-mode aircraft-model fill from the original notebook is dropped because it invents facts.
* `*_is_missing` boolean flags distinguish "unknown" from a real value for the agent.
* ACN (report number) is the primary key everywhere.
* Change Data Feed is on for silver and documents tables (required for a Delta Sync vector index).

## Storage locations

* Raw CSV + interim subset: `/Volumes/main/default/asrs_db/`
* Reference docs corpus: `/Volumes/main/asrs/reference_docs/` (Phase 1 seed plus Phase 2 subfolders)
* All tables: Unity Catalog schema `main.asrs`
