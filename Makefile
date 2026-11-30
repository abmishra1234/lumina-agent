.PHONY: up down dev test lint build fmt
up:        ## build and run the production stack on http://localhost:8080
	@test -f .env || cp .env.example .env
	docker compose up --build -d
down:
	docker compose down
dev:       ## hot-reload stack
	@test -f .env || cp .env.example .env
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
test:      ## backend tests + frontend typecheck
	cd backend && python -m pytest -q
	cd frontend && npm run typecheck
lint:
	cd backend && ruff check app tests
build:
	docker compose build
