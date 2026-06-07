# Java AI Code Review Bot

An enterprise-grade, async, queue-based **Automated AI Code Review Bot for Java applications**, powered by **Groq LLM APIs**.

It clones a Java repository, performs deep AI-powered code review (bugs, security, performance, memory leaks, SOLID, threading, SQLi, secrets, …), auto-fixes issues, runs Maven/Gradle/static analysis, opens a Pull Request, and emails a full report.

---

## Highlights

- **Python 3.11+** backend (FastAPI + Celery + Redis)
- **Groq LLM** integration (`llama-3.3-70b-versatile`, `qwen2.5-coder-32b`, configurable)
- **Async parallel** Java file processing with retries, rate-limit handling, and structured JSON outputs
- **Java AST** awareness via `javalang` for safe chunking and symbol extraction
- **Auto-fix loop** with re-review, build & test gating
- **Maven / Gradle / Spring Boot / Multi-module** support
- **GitHub** integration: branch, commit, push, open PR
- **Email + Slack + Jira + SonarQube** notifications/integrations
- **Docker + Kubernetes** ready, **GitHub Actions** pipeline included
- **Web dashboard**, **audit log**, **rollback**, **human approval**, **incremental review**

See [ARCHITECTURE.md](ARCHITECTURE.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

---

## Quick start (local)

```bash
# 1. Clone & install
git clone <this-repo> code-review-bot && cd code-review-bot
python -m venv .venv && . .venv/Scripts/activate     # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configure
copy .env.example .env       # Linux/macOS: cp .env.example .env
# edit .env: GROQ_API_KEY, GITHUB_TOKEN, SMTP_*, REDIS_URL, etc.

# 3. Start Redis (or use docker-compose up -d redis)
# 4. Start API + worker
uvicorn code_review_bot.api.app:app --reload --port 8080
celery -A code_review_bot.workers.celery_app worker --loglevel=INFO --concurrency=4
```

### Trigger a review

```bash
curl -X POST http://localhost:8080/api/v1/reviews \
  -H "Content-Type: application/json" \
  -d '{
    "repo_url": "https://github.com/spring-projects/spring-petclinic.git",
    "branch": "main",
    "auto_fix": true,
    "open_pr": true,
    "notify_emails": ["dev@example.com"]
  }'
```

### Or via CLI

```bash
python -m code_review_bot.main run \
  --repo https://github.com/your-org/your-java-app.git \
  --branch main --auto-fix --open-pr
```

---

## Folder structure

```text
.
├── README.md                 # This file
├── ARCHITECTURE.md           # System & flow diagrams
├── DEPLOYMENT.md             # Docker / K8s / CI deployment guide
├── pyproject.toml
├── requirements.txt
├── .env.example
├── Dockerfile                # API image
├── Dockerfile.worker         # Celery worker image
├── docker-compose.yml
├── Makefile
├── config/
│   ├── default.yaml          # Bot configuration (models, thresholds, …)
│   └── prompts.yaml          # System & user prompts
├── src/code_review_bot/
│   ├── api/                  # FastAPI surface
│   ├── core/                 # config, logging, retry, exceptions
│   ├── llm/                  # Groq client, prompts, chunker
│   ├── analyzers/            # AI reviewer, Java parser, static, duplicates
│   ├── fixers/               # AI auto-fixer
│   ├── runners/              # Maven / Gradle / Lint runners
│   ├── git_ops/              # Repo + GitHub PR client
│   ├── reports/              # Report, risk, diff
│   ├── notifications/        # Email, Slack, Jira
│   ├── integrations/         # SonarQube
│   ├── orchestrator/         # End-to-end pipeline
│   ├── workers/              # Celery app & tasks
│   ├── models/               # Pydantic domain models
│   └── utils/                # Audit log, helpers
├── templates/                # Email & PR templates
├── examples/spring-boot-sample/  # Sample Java app w/ vulnerabilities
├── k8s/                      # Kubernetes manifests
├── .github/workflows/        # CI/CD
├── tests/                    # Unit + integration tests
└── dashboard/                # Lightweight web dashboard
```

---

## License

MIT
