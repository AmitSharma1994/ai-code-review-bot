# Deployment Guide

## 1. Local (docker-compose)

```bash
cp .env.example .env       # fill in secrets
docker compose up -d --build
# API:        http://localhost:8080
# Dashboard:  http://localhost:8080/dashboard
# Flower:     http://localhost:5555
```

Services started: `api`, `worker`, `redis`, `flower`.

## 2. Kubernetes

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl -n code-review-bot create secret generic review-bot-secrets \
  --from-literal=GROQ_API_KEY=$GROQ_API_KEY \
  --from-literal=GITHUB_TOKEN=$GITHUB_TOKEN \
  --from-literal=SMTP_PASSWORD=$SMTP_PASSWORD \
  --from-literal=SLACK_WEBHOOK_URL=$SLACK_WEBHOOK_URL
kubectl apply -f k8s/redis.yaml
kubectl apply -f k8s/deployment-api.yaml
kubectl apply -f k8s/deployment-worker.yaml
kubectl apply -f k8s/service.yaml
```

Workers can be scaled horizontally:

```bash
kubectl -n code-review-bot scale deploy/review-bot-worker --replicas=8
```

## 3. CI/CD (GitHub Actions)

Two pipelines are provided in `.github/workflows/`:

- `ci.yml` — lint + tests + Docker build on every PR.
- `code-review-bot.yml` — reusable workflow that triggers the bot on PR events
  in **another** repo (drop it into a Java repo's `.github/workflows/`).

## 4. Environment variables (essentials)

| Variable | Required | Description |
|----------|:--------:|-------------|
| `GROQ_API_KEY` | yes | Groq API key |
| `GROQ_MODEL` | no | default `llama-3.3-70b-versatile` |
| `GITHUB_TOKEN` | yes | GitHub PAT with `repo` scope |
| `REDIS_URL` | yes | e.g. `redis://redis:6379/0` |
| `SMTP_HOST/PORT/USER/PASSWORD` | when emailing | SMTP relay |
| `SLACK_WEBHOOK_URL` | optional | Slack incoming webhook |
| `JIRA_URL/USER/TOKEN/PROJECT` | optional | Jira |
| `SONARQUBE_URL/TOKEN` | optional | SonarQube |
| `WORK_DIR` | no | default `/var/lib/review-bot/work` |
| `MAX_CONCURRENT_FILES` | no | default `4` |
| `HUMAN_APPROVAL_MODE` | no | `true` to skip auto-commit |

See `.env.example` for the full list.

## 5. Hardening

- Run worker as non-root (`Dockerfile` does this).
- Mount a `tmpfs` or PVC at `/var/lib/review-bot/work`.
- Use Kubernetes `NetworkPolicy` to restrict egress to Groq + GitHub + SMTP only.
- Rotate `GROQ_API_KEY` and `GITHUB_TOKEN` via your secret manager (AWS SM, Vault, K8s External Secrets).
- Enable `AUDIT_LOG_SINK=s3://...` for tamper-evident audit storage.
