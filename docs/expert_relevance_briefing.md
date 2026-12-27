# Expert Relevance Review — Briefing & Rubric (Phase 2 §5b)

**Thank you.** You are the domain expert in this loop — the system searches and cites, you decide what is actually relevant. Your labels become the ground truth for retrieval quality in the thesis.

## What you will do

- **20 questions** (8 similar-incident searches over NASA ASRS reports, 6 FAA guidance/regulation searches, 6 regulation questions), each with the **top-5 search results** the system returned.
- For each result, choose one label: **relevant / partly relevant / not relevant**, plus an optional one-line comment.
- That is 100 judgments per expert; expect **45–60 minutes**. Stop when tired — better 60 careful labels than 100 rushed ones.
- The result set is in the table `main.asrs.expert_labeling_export` (one row per result, with a text preview). Record your labels in `main.asrs.expert_relevance_labels` (a spreadsheet works too; we will load it).

## How the results were produced

Hybrid search (semantic + keyword) over two indexes: ASRS incident reports (Index A) and FAA reference documents — Advisory Circulars, AMT handbooks, 14 CFR, Airworthiness Directives (Index B). The engine does not know the “right” answer; you are judging it.

## Rubric — one label per result

| Label | Similar-case results (ASRS reports) | Guidance/regulation results (FAA docs) |
|---|---|---|
| **relevant** | Same failure mode, maintenance error, or safety issue as the question — genuinely comparable, even on a different aircraft | Directly addresses the question — the right rule, procedure, or guidance topic |
| **partly relevant** | Same system or broad topic, but a different failure mode or context | Right document family but wrong section/scope, or only background context |
| **not relevant** | No meaningful connection to the question | No meaningful connection to the question |

**Judging tips**

- Judge the result **against the question**, not against what you would have answered — the question is what was asked.
- Judge the result **on its own merits**; do not infer “it must be good because the search engine returned it.”
- ASRS reports are self-reported; a report counts as similar if the situation matches, not if the outcome was equally serious.
- When torn between two labels, choose the **lower** one (conservative).
- Use the comment field for anything that surprised you — wrong aircraft type, wrong CFR part, near-miss, etc. Comments are the most useful part for fixing the system.

## What happens with your labels

- **Precision@5** per question type (how many of the top-5 deserve to be there).
- If two experts review the same questions: **Cohen's kappa** inter-rater agreement, reported alongside precision.
- Results feed the Phase 2 write-up and decide whether retrieval parameters change before the agent is built.

---

## Appendix — AI Playground tool-selection test (Phase 2 §5c)

A second, shorter check (~15 min): in the AI Playground, attach a model plus the four agent tools (`search_similar_reports`, `search_guidance`, `get_report`, `asrs_report_counts`) and try the prompts below. For each, record **which tool was called and whether it was the right choice**:

| # | Prompt | Expected tool |
|---|---|---|
| 1 | A mechanic found metal shavings in the engine oil filter during routine inspection — are there similar past reports? | search_similar_reports |
| 2 | Find similar cases for a B757-200 brake overheating event on landing rollout. | search_similar_reports (with aircraft_model) |
| 3 | What does FAA guidance say about required inspection items after a hard landing? | search_guidance |
| 4 | How should maintenance discrepancies be documented before return to service? | search_guidance |
| 5 | How many ASRS reports mention brake problems? | asrs_report_counts (keyword) |
| 6 | How many reports are there for the B757-200? | asrs_report_counts (aircraft_model) |
| 7 | Show me the full details of report 800606. | get_report |
| 8 | Get the anomalies listed for report 768624. | get_report |
| 9 | Find reports about hydraulic leaks on 757s and show me the top one in full. | search_similar_reports → get_report (chain) |
| 10 | What problems do mechanics report most often? | asrs_report_counts (primary_problem) |

Record results (prompt / tool called / right or wrong / note) — a simple table in the review notes is enough; they go into the Phase 2 write-up.
