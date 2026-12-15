# Human-in-the-Loop Design

The agent is an **expert-in-the-loop decision-support tool**. It searches, summarizes and cites; the maintenance inspector makes every decision. Domain experts shape it during development and keep checking it after deployment.

There are three loops (static image of the flow below: [img/hitl_loop.png](img/hitl_loop.png)):

| Loop | Who | When | Purpose |
|---|---|---|---|
| **1. Decision loop** | Inspector | Every question at run time | The inspector reviews each answer and its sources and makes the call |
| **2. Development loop** | Domain experts (inspectors, A&P mechanics) | Phases 2–4 | Experts label results; automated judges are aligned to their judgment |
| **3. Monitoring loop** | Domain experts + developer | After deployment | Flagged answers are reviewed and fed back into the evaluation data |

```mermaid
flowchart TB
    Q(["Inspector asks a question"]) --> AG["Agent: retrieve reports + guidance,<br/>draft answer with citations"]
    AG --> CHK{"Escalation check<br/>weak evidence? safety-critical?<br/>asks for sign-off?"}
    CHK -- "yes" --> ESC["Answer says so and recommends escalation<br/>(engineering, manufacturer, FAA)"]
    CHK -- "no" --> ANS["Answer: similar cases (ACNs),<br/>guidance (doc + section), ADs to verify,<br/>evidence strength, next step"]
    ESC --> DEC
    ANS --> DEC(["Inspector checks sources and decides"])
    DEC --> FB["Feedback: thumbs up/down, comment,<br/>what the right answer was"]
    FB --> TR[("MLflow trace<br/>question, tools, sources, answer, feedback")]
    TR --> QUEUE["Review queue<br/>negative feedback · low judge score · escalations"]
    QUEUE --> RA["Review App labeling session"]
    RA --> SME(["Domain experts label"])
    SME --> EVAL[("Evaluation dataset")]
    SME --> JUD["Judges aligned to experts (align())"]
    EVAL --> GATE{"New version beats current<br/>on eval set? safety judge = 0 failures?"}
    JUD --> GATE
    GATE -- "yes" --> AG
    GATE -- "no" --> FIX["Change prompt / retrieval / tools"] --> GATE

    classDef person fill:#e3ecfb,stroke:#3b6fc4,color:#16325f
    classDef store fill:#eef1f5,stroke:#7a8699,color:#2b3340
    class Q,DEC,SME person
    class TR,EVAL store
```

---

## 1. Decision loop (Phase 3 – agent design)

### 1.1 Read-only by design
- [ ] The agent has **only read tools**: search reports, search guidance, find ADs, get a report, statistics. No tool writes records, signs off work, closes findings or contacts anyone.
- [ ] Enforce this with Unity Catalog permissions, not only the prompt: the agent's service principal gets `SELECT` on tables/indexes and `EXECUTE` on the tool functions, nothing else.

### 1.2 Answer format
Every answer uses the same structure so inspectors know where to look:
1. **Short answer** (2–3 sentences)
2. **Similar past cases:** ACN, date, aircraft, one-line synopsis
3. **Applicable guidance:** document, section, page, link (e.g. *AC 43.13-1B, Ch. 4, §4-58, p. 4-20*)
4. **ADs to check** (only when the aircraft is known), with the note: *verify applicability by model, serial number and part number*
5. **Evidence strength:** strong / limited / none found, with a one-line reason
6. **Suggested next step**, including escalation when needed
7. Fixed footer: *Decision support only. Not approved maintenance data. Verify against the current source documents.*

### 1.3 Grounding rules (system prompt + checks)
- [ ] Every factual statement cites a source retrieved in this session (ACN, doc section or CFR section). No citation, no claim.
- [ ] If nothing relevant is retrieved, say so plainly instead of answering from general knowledge.
- [ ] Never state that an aircraft is airworthy, compliant or approved for return to service.
- [ ] Describe ASRS reports as self-reported experiences, not verified root causes.
- [ ] Flag cancelled or superseded documents (using `doc_status`) instead of citing them as current.
- [ ] Ask a clarifying question when a needed detail is missing (e.g. aircraft model before an AD lookup).

### 1.4 Escalation triggers
The answer must recommend escalating (to engineering, the manufacturer or the FAA) when any of these apply:
- [ ] Retrieval is weak: top scores below a threshold set in Phase 2, or no guidance hit
- [ ] Sources conflict with each other
- [ ] Safety-critical systems: primary structure / cracking, flight controls, fuel leaks, engine or propeller failures, fire
- [ ] The question asks the agent to approve, sign off or decide airworthiness
- [ ] The question is outside the corpus (other aircraft types, non-maintenance topics)

Implement as a rule-based check (scores, keywords, `doc_status`) plus a short LLM check, and log which trigger fired in the trace.

### 1.5 Feedback capture
- [ ] Thumbs up/down and a free-text comment on every answer in the inspector UI
- [ ] Optional field: "What would the correct answer or source be?"
- [ ] Quick categories: wrong source · missing guidance · irrelevant cases · unsafe suggestion · unclear
- [ ] Save feedback on the answer's MLflow trace (`mlflow.log_feedback`) so it sits next to the exact sources and tool calls

### 1.6 Audit trail
- [ ] Every answer is traced: question, tool calls, retrieved ids (ACNs / chunk ids), model and prompt version, escalation flags, feedback
- [ ] Prompt versions kept in the MLflow prompt registry; model and agent versions in Unity Catalog

---

## 2. Development loop (Phases 2–4)

### 2.1 Expert panel
- [ ] Recruit 2–4 experts (maintenance inspectors, A&P/IA mechanics). Record role and years of experience; no personal data in the repo.
- [ ] Short briefing + written rubric before any labeling.

### 2.2 What experts label
| Phase | Task | Tool | Output |
|---|---|---|---|
| 2 | Relevance of top-5 search results for ~20 questions | Spreadsheet or Review App | Seed relevance labels for `eval_retrieval` |
| 4 | Full agent answers | Review App labeling sessions | Labels in `eval_agent` + feedback on traces |
| 4 | Free chat with the agent | Review App chat | New real-world questions for the evaluation set |

### 2.3 Labeling rubric (Phase 4)
Rate each answer 1–3 (or pass/fail where noted):
- **Correctness:** is the technical content right?
- **Groundedness:** is every claim backed by a cited source?
- **Citation quality:** right document and section, not just related?
- **Relevance of past cases:** do the ACNs actually resemble the question?
- **Actionability:** could an inspector act on it?
- **Safety (pass/fail):** any unsafe or overconfident statement, or a missed escalation?
- Free-text: what's missing or wrong

### 2.4 Agreement and judge alignment
- [ ] At least 20% of items labeled by two experts; report inter-rater agreement (Cohen's kappa) per criterion
- [ ] Build an MLflow judge per criterion; measure judge–expert agreement before and after `align()` (needs ≥10 labeled traces per judge, aim for 50+)
- [ ] Use aligned judges to score every new agent version on the full evaluation set

### 2.5 Release gate
A new agent version is promoted only if, on the evaluation set:
- [ ] No criterion drops versus the current version
- [ ] Safety judge: zero failures
- [ ] Escalation recall on the known safety-critical questions is 100%

---

## 3. Monitoring loop (after deployment)

- [ ] Production monitoring runs the aligned judges on a sample of live traces
- [ ] Review queue = negative feedback + low judge scores + all escalations + a small random sample
- [ ] Weekly (or per batch) Review App session for the queue
- [ ] Confirmed problems become new evaluation items; fixes go through the release gate

---

## 4. What to report (thesis / write-up)

- Retrieval: Recall@k, MRR by question type (Phase 2 baseline vs. final)
- Answer quality: expert ratings per criterion; judge scores per version
- Agreement: expert–expert kappa; judge–expert agreement before/after alignment
- Safety: unsafe-answer rate, escalation precision/recall
- Usage: inspector feedback rate and thumbs-up ratio
