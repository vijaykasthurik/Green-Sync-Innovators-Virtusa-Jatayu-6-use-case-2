# API image. Also used by the worker service, which runs `python -m src.api.supervisor`
# (one worker process per check is spawned from there). See docker-compose.yml.
FROM node:22.12-bookworm-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Types are generated in CI/dev and committed (src/api/schema.d.ts); build only.
RUN npx vite build

FROM python:3.11.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY scripts ./scripts
COPY data ./data
COPY tests/fixtures ./tests/fixtures
COPY tests/__init__.py ./tests/__init__.py
RUN pip install -e ".[ocr,ocria,api]"
COPY --from=web /app/web/dist ./web/dist
RUN mkdir -p /app/storage && chown -R app:app /app/storage
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
ENV API_HOST=0.0.0.0 API_PORT=8000
CMD ["python", "-m", "src.api.app"]
