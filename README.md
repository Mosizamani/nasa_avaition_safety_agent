# NASA Aviation Safety Agent

Turns raw NASA ASRS (Aviation Safety Reporting System) data into clean, governed Unity Catalog Delta tables, ready for an LLM-based aviation safety agent (Phase 2: AI Search / RAG over the reports).

The full Phase 1 task list lives in [NASA-todo-phase1.md](NASA-todo-phase1.md).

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
                 main.asrs.report_chunks           (only if doc_text is too long)

  00_eda      →  exploratory analysis of reports_silver (CSV fallback while building)

Phase 2 (future): Delta Sync vector index over report_documents/chunks → agent over the narratives.
```

## Notebooks

| Notebook | Purpose | Writes |
| --- | --- | --- |
| `00_eda` | EDA on the cleaned data (falls back to the interim CSV subset) | – |
| `01_ingest` | Fix the two-row header (`group__field` snake_case), verify ACN uniqueness, load raw bronze | `main.asrs.reports_bronze`, `main.asrs.column_dictionary` |
| `02_clean` | Recompute nulls on correct headers, no-fabrication imputation, typed columns, array fields, dedupe on ACN | `main.asrs.reports_silver` |
| `03_documents` | Build structured `doc_text` per report + filter fields, chunking decision | `main.asrs.report_documents` (+ `report_chunks`) |

The original exploration notebook (`nasa_avaition_safety_agent`) is kept as history; the interim cleaned export lives at `/Volumes/main/default/asrs_db/ASRS_db_subset.csv`.

## Key data decisions

* The raw CSV has a **two-row header** (group row + field row); it must be flattened to `group__field` names. The original notebook's >90%-null column drops were decided on misread columns and are not reused.
* **No-fabrication rule:** categorical fields get `"Not Reported"`; text fields (Synopsis, Narratives, Callback) stay null; the operator-mode aircraft-model fill from the original notebook is dropped because it invents facts.
* `*_is_missing` boolean flags distinguish "unknown" from a real value for the agent.
* ACN (report number) is the primary key everywhere.
* Change Data Feed is on for silver and documents tables (required for a Delta Sync vector index).

## Storage locations

* Raw CSV + interim subset: `/Volumes/main/default/asrs_db/`
* Reference docs corpus (Phase 1 §6, to be collected): `/Volumes/main/asrs/reference_docs/`
* All tables: Unity Catalog schema `main.asrs`