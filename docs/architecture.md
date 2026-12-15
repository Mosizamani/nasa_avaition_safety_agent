# Architecture – NASA Aviation Safety Agent

An expert-in-the-loop decision-support agent for aviation maintenance inspectors, built on Databricks. It finds similar past incidents in NASA ASRS reports and points to the FAA guidance that applies (handbooks, Advisory Circulars, 14 CFR, Airworthiness Directives). The inspector makes every final decision.

Status legend: ✅ done · 🟡 in progress · ⬜ planned

## System overview

Static image: [img/architecture.png](img/architecture.png)

```mermaid
flowchart TB
    INSP(["Maintenance inspector"])
    SME(["Domain experts<br/>inspectors · A&P mechanics"])

    subgraph SRC["Sources"]
        direction LR
        ASRS[("NASA ASRS export<br/>ASRS_db.csv")]
        FAA[("FAA reference docs<br/>AMT Handbooks · ACs · 14 CFR · ADs")]
    end

    subgraph P1["Phase 1 – Data layer · Unity Catalog main.asrs"]
        direction LR
        BR["01_ingest<br/>reports_bronze<br/>7,637 raw rows"] --> SV["02_clean<br/>reports_silver<br/>7,600 rows · ACN PK · CDF"] --> DOC["03_documents<br/>report_documents<br/>doc_text + filters"]
        SV --> ENR["04_enrich<br/>enrichment_sample_ai<br/>review-gated _ai tags"]
        REFV[("05_reference_docs<br/>reference_docs volume<br/>reference_doc_catalog")]
    end

    subgraph P2["Phase 2 – Retrieval layer"]
        direction LR
        PARSE["06_parse_reference<br/>ai_parse_document<br/>→ reference_chunks"] --> IDX[("07_index · AI Search<br/>A: ASRS reports<br/>B: Handbooks · ACs · CFR<br/>C: ADs by make/model")] --> TOOLS["09_tools · UC functions<br/>search_similar_reports · search_guidance<br/>find_ads · get_report · report_stats"]
        IDX --> REVAL["08_retrieval_eval<br/>Recall@k · MRR<br/>first expert relevance labels"]
    end

    subgraph P3["Phase 3 – Agent"]
        direction LR
        APP["Inspector UI<br/>Databricks Apps<br/>citations + feedback buttons"] <--> AG["Agent orchestrator<br/>grounding rules · escalation checks<br/>read-only tools"] <--> LLM["LLM<br/>Databricks Model Serving"]
    end

    subgraph P4["Phase 4 – Evaluation & expert loop · MLflow 3"]
        direction LR
        TR[("MLflow traces<br/>+ inspector feedback")] --> MON["Monitoring<br/>+ review queue"] --> RA["Review App<br/>expert labeling"] --> EVD[("Eval datasets<br/>eval_retrieval · eval_agent")] --> JUD["Judges aligned<br/>to experts · align()"] --> GATE{"Release gate"}
    end

    SRC --> P1
    P1 -- "report_documents · reference docs" --> P2
    P2 -- "tools" --> P3
    INSP <-- "question / answer" --> P3
    P3 -- "every answer traced" --> P4
    SME <-- "labels & ratings" --> P4
    P4 -- "approved changes to prompt, retrieval, tools" --> P3

    classDef done fill:#d8f0dc,stroke:#2e7d32,color:#1b3d20
    classDef wip fill:#fff4cc,stroke:#b8860b,color:#4d3800
    classDef planned fill:#eef1f5,stroke:#7a8699,color:#2b3340
    classDef person fill:#e3ecfb,stroke:#3b6fc4,color:#16325f
    class ASRS,BR,SV,DOC done
    class FAA,ENR,REFV wip
    class PARSE,IDX,TOOLS,REVAL,APP,AG,LLM,TR,MON,RA,EVD,JUD,GATE planned
    class INSP,SME person
```

## Components

| Layer | Component | Databricks feature | Notebook / object | Status |
|---|---|---|---|---|
| Data | Bronze, silver, documents tables | Delta Lake, Unity Catalog, Change Data Feed | `01`–`03`, `main.asrs.*` | ✅ |
| Data | AI tags (human vs. mechanical, maintenance, severity) | `ai_classify` | `04_enrich` | 🟡 hand review pending |
| Data | Reference corpus + catalog | UC volume | `05_reference_docs` | 🟡 expanding |
| Retrieval | PDF parsing and chunking | `ai_parse_document`, `ai_prep_search` | `06_parse_reference` | ⬜ |
| Retrieval | Search indexes (reports, guidance, ADs) | AI Search (formerly Vector Search), Delta Sync, hybrid + reranker | `07_index` | ⬜ |
| Retrieval | Retrieval evaluation | MLflow experiments | `08_retrieval_eval` | ⬜ |
| Retrieval | Agent tools | UC functions, `vector_search()` | `09_tools` | ⬜ |
| Agent | Orchestrator + LLM | Model Serving, Agent Framework, MLflow tracing | Phase 3 | ⬜ |
| Agent | Inspector UI | Databricks Apps | Phase 3 | ⬜ |
| Evaluation | Judges, expert labeling, judge alignment, monitoring | MLflow 3 GenAI evaluation, Review App, `align()` | Phase 4 | ⬜ |

## Design principles

1. **No fabrication.** Missing data stays "Not Reported" or null, and the agent cites only sources it actually retrieved.
2. **Decision support, not decision making.** The agent reads and suggests; inspectors decide. See [human_in_the_loop.md](human_in_the_loop.md).
3. **Separate sources stay separate.** Reporter data, model-generated `_ai` fields and FAA guidance are kept in separate tables and indexes, so every statement can be traced to where it came from.
4. **Everything is traced and governed.** Unity Catalog permissions on all data and tools; MLflow traces on every answer.
5. **Measure before and after each change.** Retrieval and agent changes are compared on the same evaluation sets, with expert-aligned judges.
