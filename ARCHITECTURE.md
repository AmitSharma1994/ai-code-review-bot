# Architecture

## High-level

```mermaid
flowchart LR
    U[User / GitHub Webhook / CI] -->|POST /reviews| API[FastAPI]
    API --> Q[(Redis Queue)]
    Q --> W1[Celery Worker]
    Q --> W2[Celery Worker]
    Q --> W3[Celery Worker]

    subgraph Pipeline [Review Pipeline]
        direction TB
        S1[1. Clone repo] --> S2[2. Discover Java files]
        S2 --> S3[3. AST parse + chunk]
        S3 --> S4[4. AI review - Groq]
        S4 --> S5[5. AI auto-fix - Groq]
        S5 --> S6[6. Re-review]
        S6 --> S7[7. Maven/Gradle build & test]
        S7 --> S8[8. Static analysis]
        S8 --> S9[9. Risk + Reports]
        S9 --> S10[10. Commit, push, open PR]
        S10 --> S11[11. Notify - Email/Slack/Jira]
    end

    W1 --> Pipeline
    Pipeline --> GH[(GitHub)]
    Pipeline --> SMTP[(SMTP)]
    Pipeline --> SLK[(Slack)]
    Pipeline --> JIRA[(Jira)]
    Pipeline --> SQ[(SonarQube)]
    Pipeline --> AUDIT[(Audit log)]
```

## Async review flow (per file)

```mermaid
sequenceDiagram
    participant Orchestrator
    participant Parser as javalang Parser
    participant Chunker
    participant Groq
    participant Fixer
    participant Tests as Maven/Gradle

    Orchestrator->>Parser: parse(file)
    Parser-->>Orchestrator: AST + symbols
    Orchestrator->>Chunker: split(content)
    Chunker-->>Orchestrator: chunks[]
    loop chunks
        Orchestrator->>Groq: review(chunk, system+user prompt, JSON schema)
        Groq-->>Orchestrator: issues[]
    end
    Orchestrator->>Fixer: fix(file, issues)
    Fixer->>Groq: generate patch (JSON)
    Groq-->>Fixer: fixed code
    Fixer-->>Orchestrator: fixed file
    Orchestrator->>Groq: re-review(fixed)
    Groq-->>Orchestrator: residual issues
    Orchestrator->>Tests: mvn test / gradle test
    Tests-->>Orchestrator: pass/fail
```

## Modules

| Module | Responsibility |
|--------|----------------|
| `api/` | FastAPI HTTP surface (REST), webhook receiver |
| `core/` | Config, logging, retries, exceptions |
| `llm/` | Groq client, prompt registry, AST-aware chunker |
| `analyzers/` | AI review, Java parser, static analysis, duplicate detection |
| `fixers/` | AI auto-fixer with safety checks |
| `runners/` | Maven, Gradle, lint subprocess runners |
| `git_ops/` | GitPython repo manager + PyGithub PR creator |
| `reports/` | Markdown + HTML report builder, risk analyzer, diff generator |
| `notifications/` | Email, Slack, Jira |
| `integrations/` | SonarQube ingestion |
| `orchestrator/` | Pipeline & stages, runs the 11-step flow |
| `workers/` | Celery tasks |

## Key design decisions

1. **AST-aware chunking** — using `javalang`, files are split on class/method boundaries to keep
   semantic context inside each Groq call. Falls back to line-based windows if parsing fails.
2. **Structured JSON output** — every Groq call uses a strict response schema (`response_format = json_object`)
   so the orchestrator never has to scrape Markdown.
3. **Retry & rate limits** — `tenacity` with exponential backoff + jitter on 429 / 5xx; concurrent
   semaphore bounds parallelism per worker.
4. **Build gating** — auto-fix is only committed if Maven/Gradle build & tests pass; otherwise
   the pipeline rolls back the file changes.
5. **Confidence scoring** — Groq returns a `confidence` field per fix; below threshold the fix
   is parked for human review (`human_approval_mode`).
6. **Audit log** — every stage writes a JSONL audit record; full provenance is attached to PR body.
7. **Idempotent / incremental** — review state is keyed by `repo@sha`; re-runs only review
   changed files (`git diff` since last successful review).

## Risk model

`Risk = severity_weight * confidence * exposure_factor`

| severity | weight |
|----------|-------:|
| CRITICAL | 10 |
| HIGH     | 6 |
| MEDIUM   | 3 |
| LOW      | 1 |
| INFO     | 0.2 |

Aggregated per file & repo into the report.
