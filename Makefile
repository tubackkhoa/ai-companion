# Bilingual AI Companion — developer commands. Run `make help`.
SHELL := /bin/bash
BACKEND := backend
UV := cd $(BACKEND) && uv run
# Inference extra: MLX/Metal on Apple Silicon, faster-whisper elsewhere (CUDA if an NVIDIA GPU is present, else CPU).
ifeq ($(shell uname -s)-$(shell uname -m),Darwin-arm64)
INFERENCE_EXTRA ?= inference-mlx
else
INFERENCE_EXTRA ?= inference-cuda
endif

.DEFAULT_GOAL := help
.PHONY: help env install infra infra-down infra-native infra-native-down infra-native-status migrate \
        dev start api worker inference agent console web test test-unit test-integration test-e2e test-voice \
        test-live test-web lint fmt

help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-22s\033[0m %s\n",$$1,$$2}'

env: ## Create .env with generated secrets (never overwrites)
	@scripts/gen-env.sh

install: ## Install backend + frontend deps (inference: MLX on Apple Silicon, faster-whisper on Linux)
	cd $(BACKEND) && uv sync --extra voice --extra $(INFERENCE_EXTRA) --extra dev
	cd frontend && pnpm install

# ── infrastructure ────────────────────────────────────────────────────────────
infra: ## Start Postgres+pgvector, Redis, LiveKit in Docker
	docker compose up -d --wait

infra-down: ## Stop Docker infrastructure
	docker compose down

infra-native: ## Start Postgres+pgvector, Redis, LiveKit natively (no Docker; see README)
	@scripts/native-infra.sh up

infra-native-down: ## Stop native infrastructure
	@scripts/native-infra.sh down

infra-native-status: ## Show native infrastructure status
	@scripts/native-infra.sh status

migrate: ## Apply DB migrations (app DB and test DB)
	$(UV) alembic upgrade head
	$(UV) env ALEMBIC_DATABASE_URL="$$(grep -E '^TEST_DATABASE_URL=' ../.env | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$$//')" alembic upgrade head

# ── processes ────────────────────────────────────────────────────────────────
# `-e /dev/null`: each process reads .env itself; honcho's parser drops spaces inside values ("Trúc Ly").
dev: ## Run inference, api, worker, voice agent and web together (honcho, auto-reload)
	uv run --project $(BACKEND) honcho -e /dev/null -f Procfile.dev start

start: ## Same processes for a server: no reload, production Next.js build (less memory)
	cd frontend && pnpm build
	uv run --project $(BACKEND) honcho -e /dev/null -f Procfile.prod start

api: ## FastAPI on :8000
	$(UV) uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir app

worker: ## Background jobs (memory extraction, turn analysis)
	$(UV) arq app.workers.settings.WorkerSettings

inference: ## Local STT/TTS/embedding server on :8100
	$(UV) python -m inference.server

agent: ## LiveKit voice agent worker
	$(UV) python -m voice_agent.agent start

console: ## Talk to the agent in the terminal (mic/speakers; no LiveKit server or browser)
	$(UV) python -m voice_agent.agent console

web: ## Next.js frontend on :3000
	cd frontend && pnpm dev

# ── quality ──────────────────────────────────────────────────────────────────
test: test-unit test-integration ## Unit + integration tests (needs infra)

test-unit: ## Fast tests, no services
	$(UV) pytest -m "not integration and not voice and not live and not e2e" -q

test-integration: ## API/DB/memory tests against the test DB (needs infra)
	$(UV) pytest -m "integration and not e2e and not live" -q

test-voice: ## STT/TTS accuracy tests (needs `make inference`)
	$(UV) pytest -m voice -q -s

test-e2e: ## Real LiveKit voice sessions (needs infra + `make inference`)
	$(UV) pytest -m e2e -q -s tests/e2e

test-live: ## Live DeepSeek tests (needs DEEPSEEK_API_KEY)
	$(UV) pytest -m live -q -s

test-web: ## Frontend typecheck, lint and unit tests
	cd frontend && pnpm typecheck && pnpm lint && pnpm test

lint: ## Ruff
	$(UV) ruff check .

fmt: ## Format
	$(UV) ruff check --fix .
