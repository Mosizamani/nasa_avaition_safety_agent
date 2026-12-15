# NASA Aviation Safety Agent

Turns raw NASA ASRS (Aviation Safety Reporting System) data into clean, governed Unity Catalog Delta tables, ready for an LLM-based aviation safety agent (Phase 2: AI Search / RAG over the reports).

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
  06_reference_docs_download →  expanded Phase 2 corpus (classic-cluster run)
  06_parse_reference →  chunked corpus for retrieval (PDF + eCFR XML + AD text)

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
| `06_parse_reference` | Parse and chunk the corpus for retrieval (PDFs via `ai_parse_document`, eCFR XML by section, AD text by paragraph; CDF on) | `main.asrs.reference_chunks` |

The original exploration notebook (`nasa_avaition_safety_agent`) is kept as history; the interim cleaned export lives at `/Volumes/main/default/asrs_db/ASRS_db_subset.csv`.

## Design docs

* [Architecture](docs/architecture.md) — system overview, pipeline diagram, components and status
* [Human-in-the-loop design](docs/human_in_the_loop.md) — decision / development / monitoring loops, grounding rules, escalation triggers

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