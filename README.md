# TrialGuard AI

**Agentic Clinical Trial Change-Impact & Compliance Copilot**

Multiple specialised agents investigate a proposed documentation or process change,
retrieve evidence through *controlled* tools, produce *evidence-linked* findings, and
pass those findings through *deterministic Python validation* before an auditable
report is generated.

> **Scope and safety.** TrialGuard AI analyses uploaded software- and
> documentation-style clinical trial artefacts. It provides **no medical advice, no
> clinical recommendation, and no patient-specific determination**. Every sample
> document in `data/sample/` is synthetic and labelled *SYNTHETIC DEMO DATA — NOT FOR
> CLINICAL USE*.

---

## Table of contents

- [What this actually is](#what-this-actually-is)
- [Architecture](#architecture)
- [Agent workflow](#agent-workflow)
- [Why multi-agent](#why-multi-agent)
- [RAG architecture](#rag-architecture)
- [Tool architecture](#tool-architecture)
- [LLM provider architecture](#llm-provider-architecture)
- [Deterministic validation](#deterministic-validation)
- [Evaluation](#evaluation)
- [Observability](#observability)
- [Safety controls](#safety-controls)
- [Local setup](#local-setup)
- [Provider setup](#provider-setup)
- [Database setup](#database-setup)
- [Running tests](#running-tests)
- [Docker](#docker)
- [Railway deployment](#railway-deployment)
- [Project structure](#project-structure)
- [How this maps to an AI Platform Engineering role](#how-this-maps-to-an-ai-platform-engineering-role)

---

## What this actually is

The differentiator is **not** "an AI reads your documents."

It is that a proposed change is investigated by several specialised agents that can
only reach the data through an allowlisted tool surface, that every claim they make
must cite a retrievable chunk, and that a **deterministic Python layer — not a model —
decides whether each claim is allowed to be reported as confirmed.**

A concrete example from a real run against Google Vertex AI (`gemini-2.5-flash`) on
the sample corpus:

```
FINDINGS (23)
  [VALIDATED  ] CONFIRMED HIGH  analysis
      Pre-specified subgroup analyses are performed by age stratum, and any change
      to eligibility criteria requires the subgroup definitions to be reviewed.

  [UNSUPPORTED] UNCERTAIN HIGH  regulatory_compliance
      An amendment to the study protocol will be required to formally change the
      inclusion age range.
      ^ downgraded from INFERRED by deterministic validation
```

The second finding is *plausible and probably true* — and the system still refused to
report it as supported, because the model cited nothing that resolved to a stored
chunk. That refusal happens in Python, in `validation/deterministic.py`, and no
prompt can talk it out of the decision.

---

## Architecture

```mermaid
flowchart TB
    subgraph client["Browser — React 19 + TypeScript + Tailwind 4"]
        UI["Overview · Documents · New Analysis<br/>Execution dashboard · Report"]
    end

    subgraph api["FastAPI"]
        REST["REST API<br/>/api/documents · /api/analyses"]
        SSE["SSE stream<br/>/api/analyses/{id}/stream"]
    end

    subgraph core["Application core"]
        ORCH["Orchestrator<br/>asyncio DAG"]
        AGENTS["6 agents"]
        TOOLS["Tool registry<br/>+ per-agent allowlist"]
        VALID["Deterministic validation<br/>(pure Python)"]
        EVAL["Evaluation metrics"]
        OBS["Event bus + agent runs"]
    end

    subgraph providers["LLM provider abstraction"]
        VX["Vertex AI<br/>(default, ADC)"]
        AN["Anthropic"]
        OA["OpenAI"]
        MK["Mock<br/>(offline)"]
    end

    subgraph data["Storage"]
        PG[("PostgreSQL + pgvector")]
        SQ[("SQLite + numpy<br/>zero-infra fallback")]
        FS["Upload directory"]
    end

    UI --> REST
    UI -. live events .-> SSE
    REST --> ORCH
    ORCH --> AGENTS
    AGENTS --> TOOLS
    AGENTS --> providers
    TOOLS --> data
    ORCH --> VALID
    VALID --> EVAL
    ORCH --> OBS
    OBS --> SSE
    OBS --> data
```

**Stack**: Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy 2 (async) · PostgreSQL +
pgvector · asyncio · pytest — React 19 · TypeScript · Vite · Tailwind CSS 4.

---

## Agent workflow

```mermaid
flowchart TD
    START(["Proposed change"]) --> P["**Planner**<br/>structured investigation plan<br/>tools: get_document_metadata"]

    P --> E["**Document Evidence**<br/>finds supporting passages<br/>tools: search, get_chunk, metadata"]
    P --> I["**Impact Analyst**<br/>downstream consequences<br/>tools: search, get_chunk"]
    P --> R["**Risk & Compliance**<br/>process/compliance exposure<br/>tools: search, get_chunk"]

    E --> MERGE[" "]
    I --> MERGE
    R --> MERGE

    MERGE --> DET["**Deterministic validation**<br/>pure Python · no LLM<br/>resolves every citation"]
    DET --> V["**Evidence Validator**<br/>narrates the verdicts<br/>tools: validate_evidence, run_deterministic_check"]
    V --> F["**Final Reviewer**<br/>synthesis only — *no tools*"]
    F --> OUT(["Auditable report"])

    style MERGE fill:none,stroke:none
    style DET stroke-width:3px
```

The Evidence, Impact and Risk agents run **concurrently** under `asyncio.gather`.
That is real concurrency, not a presentational device: each issues its own retrieval
calls and none consumes another's output. Their evidence is merged and de-duplicated
by `chunk_id`.

*A note on the specification*: §10 of the brief shows Impact downstream of Evidence
and Risk in its diagram, while its prose states all three "can execute concurrently
after the Planner". This implementation follows the prose, because the three agents
genuinely have no data dependency on one another.

**Timings are measured, never asserted.** `sequential_estimate` is the sum of the
individual agent durations; `parallel_time_saved` is its difference against the
measured wall clock. If the agents ever failed to overlap, the UI would show a saving
of zero.

---

## Why multi-agent

A single prompt could produce a similar-looking report. It could not produce these
properties:

| Property | How the multi-agent design provides it |
|---|---|
| **Separation of duties** | The Planner cannot search; the Final Reviewer cannot retrieve. A claim cannot be invented and then self-justified in the same step. |
| **Independent corroboration** | Impact and Risk retrieve their own evidence. Agreement between them is evidence; disagreement is visible. |
| **A real control point** | Validation sits between production and reporting. With one agent there is no seam at which to insert a check. |
| **Bounded context per role** | Each agent retrieves only what its own task needs, rather than one prompt carrying the whole corpus. |
| **Attributable failure** | `agent_runs` records which agent failed, what it cost and what it had retrieved. A monolith fails as one opaque unit. |
| **Graceful degradation** | Non-critical agents can fail and the analysis still completes, marked `DEGRADED`. |

---

## RAG architecture

```mermaid
flowchart LR
    U["Upload<br/>PDF · DOCX · TXT · MD"] --> V["Validate<br/>extension + magic bytes + size"]
    V --> H["SHA-256"]
    H --> X["Extract<br/>pypdf / python-docx / text"]
    X --> C["Chunk<br/>section- and page-aware"]
    C --> EM["Embed<br/>Vertex / OpenAI / hash"]
    EM --> ST[("document_chunks<br/>+ embedding + model + dim")]

    Q["Agent query"] --> QE["Embed query"]
    QE --> S{"DATABASE_URL"}
    S -->|postgresql| PGV["pgvector<br/>cosine in-database"]
    S -->|sqlite| NPY["numpy cosine<br/>in Python"]
    PGV --> RES["chunk_id · document · page · section · score · text"]
    NPY --> RES
```

**Provenance is not decorative.** A chunk never spans a page boundary and never
spans a section boundary, so its page and section labels are always truthful. PDFs
carry real page numbers; DOCX, Markdown and plain text do not, so `page_number` stays
`NULL` and the UI renders **"Page unavailable"**. A page number is never invented.

**Embedding spaces are never mixed.** Each chunk stores the embedding model *and*
dimension it was built with, and retrieval filters on both. Two different embedders
can emit vectors of the same width whose geometries are unrelated — a 768-dimension
hash embedding and a 768-dimension Vertex embedding, for instance — and comparing
across them yields confident nonsense.

**Agents never receive whole documents.** `search_documents` returns truncated
snippets; an agent that needs the full passage must ask for it by id via
`get_document_chunk`. That is what keeps context usage bounded and cost predictable.

---

## Tool architecture

Five tools, each an ordinary typed Python function. The model chooses *which* tool to
call and with what arguments; it never supplies code, SQL, a shell command or a
filesystem path.

| Tool | Purpose |
|---|---|
| `search_documents(query, top_k)` | Semantic search; returns chunk id, document, page, section, score, text |
| `get_document_chunk(chunk_id)` | Full text of one chunk |
| `get_document_metadata(document_id?)` | Document properties, or the list of documents in scope |
| `validate_evidence(chunk_ids)` | Which cited ids resolve to stored chunks |
| `run_deterministic_check(finding_ids?)` | Runs the Python checks and returns the verdicts |

**Access is an allowlist, enforced at dispatch — not a convention.**

| Agent | Permitted tools |
|---|---|
| Planner | `get_document_metadata` |
| Document Evidence | `search_documents`, `get_document_chunk`, `get_document_metadata` |
| Impact Analyst | `search_documents`, `get_document_chunk` |
| Risk & Compliance | `search_documents`, `get_document_chunk` |
| Evidence Validator | `validate_evidence`, `run_deterministic_check`, `get_document_chunk` |
| **Final Reviewer** | **none** |

A request for a tool outside the allowlist returns an error result and emits a
`tool_denied` event — it is never executed. The Final Reviewer has no tools by
design: giving it retrieval would let it introduce evidence the validator never
checked.

---

## LLM provider architecture

```mermaid
flowchart TD
    A["Agents"] --> B["BaseLLMProvider<br/>generate · generate_structured · stream"]
    B --> F{"LLM_PROVIDER"}
    F --> V["VertexAIProvider"]
    F --> AN["AnthropicProvider"]
    F --> O["OpenAIProvider"]
    F --> M["MockLLMProvider"]

    V --> AV{"is_available()?"}
    AN --> AV
    O --> AV
    AV -->|no| M
```

Nothing above `app/llm/base.py` imports a vendor SDK. The rule that matters:

> **A provider is used only if `is_available()` returns true; otherwise the request
> falls back to the mock.** That is what lets a new user clone the repo and run the
> full app with an empty `.env` and no API keys.

`is_available()` reports **configured**, not **credentials valid** — a wrong key or a
blocked billing account fails loudly at call time rather than silently faking an
answer.

### The Mock provider is not a stub

It plays a different, role-appropriate part for each agent, and the retrieval agents
genuinely request `search_documents` on their first turn, then cite the chunk ids
that came back. The offline end-to-end test therefore exercises the tool loop, real
retrieval, citation resolution and validation — not just plumbing. Responses are a
pure function of (agent role, conversation), so they are byte-identical run to run.

### Structured output and robustness

Every agent must return JSON validating against its Pydantic schema; free text is
never accepted in its place. Two real-world behaviours are handled explicitly, both
observed from Gemini during development:

* a bare scalar where a list was specified → wrapped,
* a list of objects where a list of strings was specified → flattened, preserving the
  content.

Anything more seriously malformed triggers **exactly one repair turn** with the
validation error quoted back. One — an agent that cannot produce its own schema twice
is a failure, not something to keep paying for.

---

## Deterministic validation

`backend/app/validation/deterministic.py` contains **no LLM calls**. Every function is
pure: same findings plus same resolvable chunks always yields the same verdict.

```
check_required_fields()        check_evidence_exists()       check_document_reference()
check_citation_completeness()  check_supported_confidence()  calculate_grounding_score()
```

The rule that does the work:

> A finding may keep `CONFIRMED` only if it cites at least one chunk **and every
> chunk it cites resolves to a stored chunk.**

| Situation | Status | Classification |
|---|---|---|
| All citations resolve | `VALIDATED` | unchanged |
| Some citations resolve | `PARTIALLY_VALIDATED` | `CONFIRMED` → **`INFERRED`** |
| No citations, or none resolve | `UNSUPPORTED` | anything → **`UNCERTAIN`** |

```
grounding_score          = supported findings / total findings
citation_coverage        = findings citing anything / total findings
evidence_validation_rate = resolved citations / total citations
```

Zero findings yields `0.0`, not `1.0`. An analysis that produced nothing is not
perfectly grounded — it is empty, and the report says so via a `no_findings` flag.

The Evidence Validator *agent* exists to narrate these verdicts in readable prose. It
does not decide them, and the orchestrator recomputes them regardless of what it says.

---

## Evaluation

Computed for every completed analysis and surfaced in the UI and the API:

| Metric | Meaning |
|---|---|
| Grounding Score | supported findings / total findings |
| Citation Coverage | findings citing at least one chunk |
| Evidence Validation Rate | cited chunk ids that resolve |
| Unsupported Claim Count | findings whose citations resolved to nothing |
| Downgraded Findings | classifications the validator lowered |
| Agent Success Rate | agents completing successfully |
| Total Latency | measured wall clock |
| Parallel Time Saved | sequential estimate − wall clock |
| Estimated Cost | from a configurable pricing table, or **"Cost unavailable"** |

**These are engineering evaluation metrics, not claims of clinical validity.**

Cost comes from `backend/app/resources/pricing.yaml`, not from inline constants. A
provider/model pair absent from that table produces `null`, which the UI renders as
"Cost unavailable" — it never invents a number. The mock provider is priced at zero
because it genuinely makes no API calls.

---

## Observability

Every agent execution writes an `agent_runs` row: name, status, start, finish,
duration, provider, model, prompt/completion/total tokens, estimated cost, confidence,
retries, tool calls, and the structured output.

Every step emits an `agent_events` row **and** publishes to an in-process bus that the
SSE endpoint consumes, so the frontend receives real orchestration events at the
moment they occur. Event types:

```
execution_started · agent_started · tool_called · tool_completed · tool_denied
agent_retry · agent_completed · agent_failed · validation_completed
analysis_completed · analysis_failed
```

The execution dashboard renders a Gantt-style timeline drawn from the recorded
timestamps — overlapping bars are what real concurrency looks like — plus a
chronological progress log and expandable per-agent cards showing model, tokens,
duration, confidence, tools used, a short reasoning summary and the structured output.

**Hidden chain-of-thought is never requested, stored or displayed.** The
`reasoning_summary` field is a brief summary the agent writes specifically for
observability.

### Failure handling

* Each agent runs under `asyncio.wait_for` with a configurable timeout.
* LLM calls retry with exponential backoff and jitter, **bounded** by
  `LLM_MAX_RETRIES`. There is no unbounded retry path anywhere in the codebase.
* A failing tool returns an error result; the agent continues.
* A **non-critical** agent failing marks the analysis `DEGRADED` — it still produces a
  report.
* A **critical** agent failing marks it `FAILED` — and the full execution trace is
  retained, which is what makes the failure auditable.
* Tokens spent before a failure are still recorded; they were still spent.

---

## Safety controls

**Uploads** — extension allowlist; magic-byte verification of the actual bytes (a
binary renamed `.pdf` is rejected); size cap enforced on bytes read; filename
sanitised to a basename with separators stripped; **the stored path is built from a
generated UUID, never from client input**; the resolved path is asserted to remain
inside the upload directory. Nothing uploaded is ever executed, imported or shelled
out to.

**Secrets** — no key, token or credential appears in any API response; `/api/config`
returns only the active provider and model. Structured logging redacts any field
whose name looks secret-like. Vertex AI uses Application Default Credentials, so
there is no service-account JSON in the repository at all. `.gitignore` excludes
`.env`, `*.pem` and `*-service-account*.json`.

**Model output** — tools are explicit Python functions with typed parameters. No
model output is ever used to construct SQL, a shell command, or a filesystem path.
Retrieval is confined to the analysis's document scope regardless of what the model
asks for.

---

## Local setup

Prerequisites: Python 3.11+, Node 20+. A database server is *not* required to start.

```bash
git clone <your-repo-url> trialguard-ai
cd trialguard-ai
cp .env.example .env
```

**Backend**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e "backend[dev]"
```

**Frontend**

```bash
cd frontend && npm install && cd ..
```

**Fastest possible first run — no database, no API key:**

```bash
# in .env
MOCK_LLM_MODE=true
EMBEDDING_PROVIDER=hash
DATABASE_URL=sqlite+aiosqlite:///./trialguard.db
```

```bash
# generate the DOCX and PDF sample documents (the .md and .txt ship in the repo)
python scripts/make_sample_docs.py

# run the whole workflow from the command line
python scripts/demo_analysis.py
```

**Run the application**

```bash
# terminal 1
cd backend && uvicorn app.main:app --reload --port 8000

# terminal 2
cd frontend && npm run dev
```

Open <http://localhost:5173>. The Vite dev server proxies `/api` to the backend.

To serve everything from one origin the way production does:

```bash
cd frontend && npm run build && cd ..
cp -r frontend/dist backend/app/static
cd backend && uvicorn app.main:app --port 8000
# now open http://localhost:8000
```

---

## Provider setup

Selection is exclusively through `LLM_PROVIDER`. The default is `vertex_ai`.

### Google Vertex AI (default) — Application Default Credentials

**No service-account JSON key is required or supported for the default
configuration.**

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
gcloud services enable aiplatform.googleapis.com --project YOUR_PROJECT_ID
```

```bash
LLM_PROVIDER=vertex_ai
MOCK_LLM_MODE=false
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=us-central1
VERTEX_MODEL=gemini-2.5-flash
EMBEDDING_PROVIDER=vertex_ai
EMBEDDING_MODEL=text-embedding-005
EMBEDDING_DIM=768
```

Gemini 2.5 spends output tokens on internal reasoning before emitting text, which can
return an empty response under a small token ceiling. `VERTEX_THINKING_BUDGET=0`
(the default here) disables it for fast, predictable structured output; `-1` enables
dynamic thinking.

### Mock (offline, no API)

```bash
MOCK_LLM_MODE=true
EMBEDDING_PROVIDER=hash
```

Runs the complete six-agent workflow with no network access at all. The hash embedder
captures lexical overlap only — it is there so the pipeline is exercisable offline,
not as a substitute for a semantic model.

### Anthropic

```bash
LLM_PROVIDER=anthropic
MOCK_LLM_MODE=false
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-opus-5
# Anthropic has no embeddings API; pick another embedding backend:
EMBEDDING_PROVIDER=hash        # or vertex_ai / openai
```

### OpenAI

```bash
LLM_PROVIDER=openai
MOCK_LLM_MODE=false
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o-mini
EMBEDDING_PROVIDER=openai
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIM=1536
```

> Changing the embedding model changes the vector space. Re-upload your documents
> afterwards — retrieval deliberately ignores chunks from a different embedding
> configuration rather than comparing incompatible vectors.

---

## Database setup

### PostgreSQL + pgvector (production path)

```bash
docker compose up -d db
```

```bash
DATABASE_URL=postgresql+asyncpg://trialguard:trialguard@localhost:5432/trialguard
```

On startup the app enables the `vector` extension, creates the schema, and builds an
ivfflat cosine index. Similarity search runs **inside the database** with the `<=>`
operator; the corpus is never loaded into application memory.

### SQLite (zero-infrastructure fallback)

```bash
DATABASE_URL=sqlite+aiosqlite:///./trialguard.db
```

The same `BaseVectorStore` interface, with cosine similarity computed in Python via
numpy. Correct, but O(n) in corpus size — it exists so the test suite and an offline
demo need no database server. It is not the deployment target.

Schema creation is automatic for development. A production deployment would front
this with Alembic migrations.

---

## Running tests

```bash
cd backend && pytest -v
```

The suite runs entirely on SQLite with the mock provider and the hash embedder — **no
database server, no API key, no network**. `MOCK_LLM_MODE` is forced on in
`conftest.py` so no test can reach a real API by accident.

| Module | Covers |
|---|---|
| `test_providers.py` | Provider selection, availability fallback, mock behaviour, cost estimation |
| `test_rag.py` | Extraction, magic-byte checks, page/section provenance, chunking, retrieval |
| `test_validation.py` | Every deterministic check, downgrade rules, grounding/coverage arithmetic |
| `test_agents.py` | Structured output, tool allowlist enforcement, retries, failure handling |
| `test_orchestration.py` | Full mock end-to-end run, real concurrency, degradation, metrics |
| `test_api.py` | Endpoint validation, status codes, upload hardening, report endpoint |

Frontend checks:

```bash
cd frontend
npm run typecheck
npm run build
```

---

## Docker

Production is a **single application service**. The image builds the frontend in one
stage and serves it from FastAPI in the next, on a configurable `PORT`.

```bash
docker build -t trialguard-ai .
docker run --rm -p 8000:8000 \
  -e PORT=8000 \
  -e MOCK_LLM_MODE=true \
  -e EMBEDDING_PROVIDER=hash \
  -e DATABASE_URL="sqlite+aiosqlite:///./trialguard.db" \
  trialguard-ai
```

Full local stack with PostgreSQL + pgvector:

```bash
docker compose up --build
```

To use Vertex AI from inside the container, the compose file mounts your host ADC
directory read-only and you pass `GOOGLE_CLOUD_PROJECT`.

The container runs as an unprivileged user and declares a healthcheck against
`/api/health`.

---

## Railway deployment

**This project has not been deployed. The steps below are the procedure to follow
when you choose to deploy it.**

1. **Provision a database.** In your Railway project, add the *PostgreSQL* plugin,
   then enable pgvector by running against it once:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   (The application also attempts this at startup.)

2. **Create the service.** Add a service from your GitHub repository. `railway.toml`
   already selects the Dockerfile builder and sets the healthcheck path.

3. **Set variables** in the service's Variables tab:
   ```
   APP_ENV=production
   DATABASE_URL=${{Postgres.DATABASE_URL}}   # then change the scheme to postgresql+asyncpg://
   LLM_PROVIDER=mock            # or vertex_ai / anthropic / openai
   MOCK_LLM_MODE=true           # set false once a real provider is configured
   EMBEDDING_PROVIDER=hash
   EMBEDDING_DIM=768
   MAX_UPLOAD_SIZE_MB=25
   UPLOAD_DIR=/app/uploads
   ```
   Do **not** set `PORT` — Railway injects it.

4. **Attach a volume** mounted at `/app/uploads` so uploaded files survive redeploys.

5. **Deploy** and confirm `https://<your-service>.up.railway.app/api/health` returns
   `{"status":"ok"}`.

6. **For Vertex AI on Railway**: Application Default Credentials are not available in
   that environment, so either use Workload Identity Federation, or run with
   `LLM_PROVIDER=anthropic`/`openai` and set the corresponding key as a Railway
   secret. Never commit a credential.

---

## Project structure

```
trialguard-ai/
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                  FastAPI app, SPA mount, error handlers
│   │   ├── config.py                pydantic-settings — all env-driven
│   │   ├── logging_config.py        structlog JSON logging with secret redaction
│   │   ├── api/                     routes (health, documents, analyses) + mappers
│   │   ├── models/                  SQLAlchemy ORM + cross-dialect Vector type
│   │   ├── schemas/                 Pydantic: enums, agent outputs, API, validation
│   │   ├── database/                async engine/session, dev schema init
│   │   ├── llm/                     base, factory, vertex, anthropic, openai, mock,
│   │   │                            pricing, bounded retry
│   │   ├── embeddings/              base, vertex, openai, hashing, factory
│   │   ├── rag/                     extractors, chunker, vector_store, retriever
│   │   ├── tools/                   registry + allowlist, document & validation tools
│   │   ├── agents/                  base + the six agents
│   │   ├── orchestration/           orchestrator (asyncio DAG)
│   │   ├── validation/              deterministic.py  ← the control layer
│   │   ├── evaluation/              metrics.py
│   │   ├── observability/           events.py (DB log + live bus)
│   │   ├── services/                document_service, analysis_service
│   │   └── resources/pricing.yaml   configurable cost table
│   └── tests/                       6 modules, 113 tests
├── frontend/src/
│   ├── components/                  primitives, AgentCard, timeline, evidence cards
│   ├── pages/                       Overview, Documents, NewAnalysis, Analyses,
│   │                                AnalysisExecution, Report
│   ├── hooks/useAnalysisStream.ts   SSE subscription
│   ├── services/api.ts              typed API client
│   └── types/                       shared response types
├── data/sample/                     synthetic protocol, SAP, CRF spec (md/txt/pdf/docx)
├── scripts/                         make_sample_docs.py, demo_analysis.py
├── Dockerfile  docker-compose.yml  railway.toml  .env.example
```

---

## How this maps to an AI Platform Engineering role

**Agent orchestration.** An explicit `asyncio` DAG with a fan-out stage, per-agent
timeouts, declared criticality driving degraded-versus-failed semantics, and timings
measured from the wall clock rather than asserted.

**Tool use.** Typed Python functions with JSON-schema declarations, a registry, and a
per-agent allowlist enforced at dispatch. Denials are recorded as first-class events.
The capability boundary is code, not prompt text.

**RAG.** Format-aware extraction preserving real provenance, section- and page-safe
chunking, pgvector search in-database with a numpy fallback behind one interface, and
embedding-space isolation so incompatible vectors are never compared.

**Evaluation.** Grounding score, citation coverage, evidence validation rate,
unsupported-claim count, agent success rate, latency and cost — computed per analysis,
persisted, and exposed through the API. Honest edge cases: zero findings scores 0.0,
unknown pricing reports "Cost unavailable".

**Observability.** Per-agent execution records with token and cost attribution, a
sequenced event log, and a live SSE stream driven by real orchestration events rather
than a polling loop dressed up as streaming.

**Auditability.** A completed analysis can be reconstructed months later: the plan,
each agent's inputs and structured outputs, every tool call, every retrieved passage,
each validation verdict with the checks behind it, and the final report.

**Deterministic controls.** The system's central claim — that findings are grounded —
is enforced by pure Python that no prompt can influence, and is unit-tested in
isolation.

**Provider abstraction.** Four providers behind one interface, selected by a single
environment variable, with an availability check that degrades to a mock rather than
failing. Real SDK behaviours (no `temperature` on current Anthropic models, Gemini
thinking tokens, non-conforming JSON shapes) are handled explicitly rather than
assumed away.

**Production deployment.** Multi-stage Docker image, single service, configurable
port, unprivileged user, healthcheck, `docker compose` for local infrastructure, and
Railway configuration prepared but deliberately not applied.
