# Web UI targets. The backend itself is unchanged; see docs/ui-prod-runbook.md.
# Windows: run from Git Bash (make from MSYS/Git for Windows) or call the commands directly.

ifeq ($(OS),Windows_NT)
PY ?= .venv/Scripts/python.exe
else
PY ?= .venv/bin/python
endif
NPM ?= npm
WEB := web
PW := NODE_PATH=$(CURDIR)/$(WEB)/node_modules $(WEB)/node_modules/.bin/playwright

.PHONY: install dev api web build types test test-api test-web test-backend e2e e2e-live perf lint docker-up docker-down

install:            ## Python deps incl. the [api] extra + web deps + browsers
	$(PY) -m pip install -e ".[dev,ocr,ocria,api]"
	cd $(WEB) && $(NPM) ci
	cd $(WEB) && npx playwright install chromium firefox

dev:                ## API + worker supervisor (8000) and Vite dev server (5173), insecure cookies for http
	API_SECURE_COOKIES=false $(PY) -m src.api.app & \
	cd $(WEB) && $(NPM) run dev

api:
	$(PY) -m src.api.app

types:              ## regenerate web/src/api/schema.d.ts from the API's OpenAPI document
	cd $(WEB) && $(NPM) run gen:api

build: types        ## production SPA build (served by the API from web/dist)
	cd $(WEB) && $(NPM) run build

lint:
	$(PY) -m ruff check src/api tests/test_api
	cd $(WEB) && $(NPM) run typecheck && $(NPM) run lint

test: test-api test-web

test-api:
	$(PY) -m pytest tests/test_api -q

test-web:
	cd $(WEB) && $(NPM) test

test-backend:       ## the existing backend suite, unchanged
	$(PY) -m pytest tests -q --ignore=tests/test_api

e2e: build          ## deterministic E2E over recorded runs (Chromium + Firefox)
	$(PW) test -c e2e/playwright.config.ts

e2e-live: build     ## one real end-to-end run through the UI (calls the AI service)
	E2E_LIVE=1 $(PW) test -c e2e/playwright.config.ts live.spec.ts --project=chromium

perf: build         ## frame-time profile: live screen with 200 requirements streaming (own browser)
	E2E_PERF=1 $(PW) test -c e2e/playwright.config.ts perf.spec.ts --project=chromium

docker-up:          ## writes a dev API_SESSION_SECRET to .env if none is set
	$(PY) scripts/ensure_dev_secret.py
	docker compose up --build -d

docker-down:
	docker compose down
