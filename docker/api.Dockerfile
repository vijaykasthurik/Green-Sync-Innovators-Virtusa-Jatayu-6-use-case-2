# API image for Cloud Run (single uvicorn process with embedded supervisor).
FROM node:22.12-bookworm-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Types are generated in CI/dev and committed (src/api/schema.d.ts); build only.
RUN npx vite build

FROM python:3.11.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    XDG_DATA_HOME=/home/app/.cache \
    API_HOST=0.0.0.0

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

WORKDIR /app
COPY docker/requirements.lock ./docker/requirements.lock
RUN pip install --no-cache-dir -r docker/requirements.lock \
    --extra-index-url https://download.pytorch.org/whl/cpu

COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY scripts ./scripts
COPY data ./data
COPY tests/fixtures ./tests/fixtures
COPY tests/__init__.py ./tests/__init__.py
COPY docker/start.py ./docker/start.py
COPY --from=web /app/web/dist ./web/dist

RUN pip install --no-cache-dir --no-deps -e . \
    && mkdir -p /app/storage /home/app/.cache \
    && chown -R app:app /app /home/app

USER app

# Pre-download python-doctr OCR weights (CPU-only fallback) and ocria-nano weights.
# Do not fail the build if ocria-nano check reports unavailable (falls back to RapidOCR).
RUN python -c "from doctr.models import ocr_predictor; ocr_predictor(pretrained=True)" || true
RUN lit models pull ocria-nano@1.5.0 || true
RUN python -c "from src.docintel.ocr.ocria import check_ocria_weights; print('ocria_check:', check_ocria_weights())" || true

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import os,urllib.request,sys; p=os.environ.get('PORT') or os.environ.get('API_PORT') or '8080'; sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health').status==200 else 1)"
CMD ["python", "docker/start.py"]
