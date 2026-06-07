.PHONY: install run-api run-worker test lint docker compose-up compose-down

install:
	pip install -r requirements.txt

run-api:
	uvicorn code_review_bot.api.app:app --reload --port 8080

run-worker:
	celery -A code_review_bot.workers.celery_app worker --loglevel=INFO --concurrency=4

test:
	PYTHONPATH=src pytest -q

lint:
	PYTHONPATH=src pylint src/code_review_bot || true

docker:
	docker build -t code-review-bot-api:latest -f Dockerfile .
	docker build -t code-review-bot-worker:latest -f Dockerfile.worker .

compose-up:
	docker compose up -d --build

compose-down:
	docker compose down -v
