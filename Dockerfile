# syntax=docker/dockerfile:1.7
FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# OS deps: git is required for cloning, java + maven for running builds
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        curl \
        ca-certificates \
        openjdk-17-jdk-headless \
        maven \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .

# Non-root
RUN useradd -m -u 1000 bot && chown -R bot /app
USER bot

EXPOSE 8080

CMD ["uvicorn", "code_review_bot.api.app:app", "--host", "0.0.0.0", "--port", "8080"]
