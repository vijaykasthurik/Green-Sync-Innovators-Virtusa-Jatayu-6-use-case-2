# PROMPT — Project setup

**Both tracks. Do this before step A1 or B1.**
Repo: https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

Part 1 is identical for both of you and must produce **identical** results, so that a bug
on one laptop reproduces on the other. Part 2 is the extra setup for your own track.

Whoever gets here first does Part 1 §§1–7 and pushes; the second person clones and skips
to §8. Agree who that is before you start, or you will both scaffold the same repo.

---

# PART 1 — Shared

## 1. Python 3.11, exactly

Not 3.12, not 3.10. PaddlePaddle and some OCR wheels lag behind the newest Python, and a
version difference between the two of you turns one person's bug into a ghost.

```bash
python3.11 --version        # expect: Python 3.11.x
```

If you do not have it:

| OS | Command |
|---|---|
| Ubuntu / WSL | `sudo apt install python3.11 python3.11-venv` |
| macOS | `brew install python@3.11` |
| Windows | install from python.org, tick **Add to PATH** |

On Windows, prefer **WSL2 + Ubuntu**. The OCR stack is far less trouble there, and the
commands in these files are the ones that will work.

## 2. Clone and create the virtual environment

```bash
git clone https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git
cd Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

python3.11 -m venv .venv
source .venv/bin/activate              # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Your prompt should now show `(.venv)`. **If it does not, stop and fix it.** Everything
after this installs into the wrong place otherwise.

> If you ever see *"externally-managed-environment"* from pip, you are installing outside
> the venv. Activate it. Do not reach for `--break-system-packages`; that fixes the symptom
> and leaves the real problem — packages landing on your system Python — in place.

## 3. `pyproject.toml`

One file, both tracks' dependencies. Adding a dependency later is a PR that says why.

```toml
[project]
name = "jatayu-uc2"
version = "0.1.0"
description = "Regulatory Circular to Live Rule Engine — Green Sync Innovators"
requires-python = ">=3.11,<3.12"
dependencies = [
  "pydantic>=2.6",
  "pydantic-settings>=2.2",
  "sqlalchemy>=2.0",
  "python-dotenv>=1.0",
  "httpx>=0.27",
  "tenacity>=8.2",
  # Track A
  "pymupdf>=1.24",
  "feedparser>=6.0",
  "beautifulsoup4>=4.12",
  "lxml>=5.0",
  "numpy>=1.26",
  "opencv-python-headless>=4.9",
  "rapidocr-onnxruntime>=1.3",
  # Track B
  "chat-api>=1.30",
  "streamlit>=1.35",
  "sentence-transformers>=3.0",
]

[project.optional-dependencies]
dev  = ["pytest>=8.0", "pytest-asyncio>=0.23", "ruff>=0.5", "pre-commit>=3.7"]
ocr  = ["paddlepaddle>=2.6", "paddleocr>=2.8"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["."]
include = ["src*"]

[tool.ruff]
line-length = 100
target-version = "py311"
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

PaddleOCR sits in an **optional** group on purpose. It is the single most likely thing to
fight your machine, and nothing else should wait for it.

```bash
pip install -e ".[dev]"
```

## 4. Folder scaffold

```bash
mkdir -p src/{contracts,ingestion,docintel/ocr,knowledge,agents/prompts,checks,orchestrator,audit,report,ui}
mkdir -p tests/{test_contracts,test_ingestion,test_docintel,test_agents,test_checks,test_orchestrator,eval}
mkdir -p tests/fixtures/{pdfs,registries,packs,gold}
mkdir -p config scripts storage docs

find src tests -type d -exec touch {}/__init__.py \;
```

Then copy the handoff documents into the repo so they are version-controlled with the code:

```bash
cp /path/to/your/unzipped/*.md docs/
cp -r /path/to/your/unzipped/diagrams docs/
cp /path/to/your/unzipped/Architecture_v4.pdf docs/
```

## 5. `.gitignore`

```gitignore
.venv/
__pycache__/
*.py[cod]
.env
storage/
*.db
*.sqlite
*.sqlite3
.pytest_cache/
.ruff_cache/
.DS_Store
.idea/
.vscode/
*.egg-info/
node_modules/
```

`.env` and `storage/` are the two that matter. One holds your API key, the other fills
with downloaded PDFs and cached OCR output.

## 6. `.env.example` and `.env`

Commit `.env.example`. Never commit `.env`.

```ini
# .env.example
SERVICE_B_API_KEY=service-b-key
SERVICE_B_BASE_URL=https://service-b.example/v1
LOCAL_SERVICE_BASE_URL=http://localhost:11434/v1

DATABASE_URL=sqlite:///storage/pipeline.db
STORAGE_DIR=./storage

LLM_CACHE=1
LLM_CACHE_DIR=./storage/llm_cache
OCR_CACHE_DIR=./storage/ocr_cache

LOG_LEVEL=INFO
```

```bash
cp .env.example .env     # then put your real key in .env
```

**If you ever commit a real key:** say so immediately, rotate it on service-b.example, and
do not simply delete it in a later commit — it stays in the history.

## 7. `config/settings.py`

One typed settings object. No `os.getenv` scattered through the code.

```python
# src/contracts/settings.py
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_b_api_key: str = ""
    service_b_base_url: str = "https://service-b.example/v1"
    local_service_base_url: str = "http://localhost:11434/v1"

    database_url: str = "sqlite:///storage/pipeline.db"
    storage_dir: Path = Path("./storage")

    llm_cache: bool = True
    llm_cache_dir: Path = Path("./storage/llm_cache")
    ocr_cache_dir: Path = Path("./storage/ocr_cache")

    log_level: str = "INFO"

settings = Settings()
```

## 8. Pre-commit, so nobody pushes broken formatting

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.5.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: end-of-file-fixer
      - id: trailing-whitespace
      - id: check-added-large-files
        args: [--maxkb=5000]
      - id: detect-private-key
```

```bash
pre-commit install
```

`detect-private-key` and the file-size cap are there for a reason: one stops a key
reaching GitHub, the other stops a 200 MB PDF.

## 9. Prove the setup works

```bash
cat > tests/test_setup.py <<'EOF'
import sys
def test_python_version():
    assert sys.version_info[:2] == (3, 11)

def test_imports():
    import pydantic, sqlalchemy, httpx          # noqa: F401
    assert pydantic.VERSION.startswith("2.")
EOF

pytest -q
ruff check src tests
```

Both green → setup is done.

## 10. First commit

```bash
git checkout -b chore/project-setup
git add pyproject.toml .gitignore .env.example .pre-commit-config.yaml \
        src tests config scripts docs
git status                      # read it. No .env, no storage/, no *.db
git commit -m "chore: project scaffold, tooling and settings"
git push -u origin chore/project-setup
gh pr create --fill
```

Branch protection on `main`: Settings → Branches → require a PR before merging, and
require one approval. Vijay sets this once.

---

# PART 2A — Susai only · Track A extras

## OCR engines

RapidOCR comes with the base install and needs nothing further. Verify it:

```bash
python - <<'EOF'
from rapidocr_onnxruntime import RapidOCR
print("rapidocr ok:", RapidOCR() is not None)
EOF
```

PaddleOCR is the one that may fight you. Try it, **timeboxed**:

```bash
pip install -e ".[ocr]"
python - <<'EOF'
from paddleocr import PaddleOCR
print("paddle ok")
EOF
```

If it will not install in about two hours, **stop**. Set `OCR_PRIMARY=rapidocr` in `.env`,
build the cascade with the engines behind a flag, and move on. You lose table-cell
structure until it installs; you lose the project if you spend three days on a wheel.
Note it in your PR so Maadu knows cells may be missing.

## Fixture PDFs

```bash
# the KVB MSME policy — 25 pages, page 25 is the image table
curl -L -o tests/fixtures/pdfs/kvb_msme_policy.pdf https://www.kvb.bank.in/docs/kvb-msme-policy.pdf
```

Also save, by hand through a browser:

- one short born-digital RBI circular → `tests/fixtures/pdfs/rbi_prepayment_charges.pdf`
- one fully scanned PDF → `tests/fixtures/pdfs/scanned_sample.pdf`

**Download the RBI PDFs through a browser and commit them.** The RBI site has shown a
CAPTCHA, and a demo that depends on fetching a document live is a demo that can fail in
front of judges.

Sanity-check what you got:

```bash
python - <<'EOF'
import pymupdf
d = pymupdf.open("tests/fixtures/pdfs/kvb_msme_policy.pdf")
print("pages:", d.page_count)
p = d[24]                                  # page 25, 0-indexed
print("chars on page 25:", len(p.get_text().strip()))
print("images on page 25:", len(p.get_image_info()))
EOF
```

Expect about **25 pages**, roughly **105 characters** on page 25, and **1 image**. If you
see something else, the file you downloaded is not the one these documents describe — say
so before you build thresholds on it.

---

# PART 2B — Maadu only · Track B extras

## Service B key

1. Create a free Service B Developer Program account at service-b.example. No card. Phone
   verification is required in supported countries.
2. Generate an API key, put it in `.env` as `SERVICE_B_API_KEY`.
3. **Make one real chat call now.** A new key can list models and still return 404 on
   chat. Finding that out later costs you a day.

```bash
python - <<'EOF'
from chat_api import ChatClient
from src.contracts.settings import settings

c = ChatClient(api_key=settings.service_b_api_key, base_url=settings.service_b_base_url)
print("models visible:", len(list(c.models.list())))     # listing is NOT proof

r = c.chat.completions.create(
    model="<paste-an-exact-id-from-service-b.example>",
    messages=[{"role": "user", "content": "Reply with exactly: ok"}],
    temperature=0, max_tokens=5,
)
print("chat works:", r.choices[0].message.content)       # this is proof
EOF
```

## Model IDs

Open service-b.example and **copy the exact id string** for each of your four slots into
`config/models.toml`. Never type one from memory — IDs get deprecated, and a wrong string
fails only at call time.

```toml
# config/models.toml
[a1]        # Extractor — strongest structured extraction
provider = "service-b"
model = "<exact-id>"
fallback = "<different-exact-id>"
temperature = 0.0

[a2]        # Blind verifier — MUST be a different family from a1
provider = "service-b"
model = "<different-family-exact-id>"
fallback = "<another-id>"
temperature = 0.0

[a5]        # Adjudicator — a reasoning model
provider = "service-b"
model = "<reasoning-model-id>"
fallback = "<another-id>"
temperature = 0.0

[mid]       # A3, A4, A6 share this slot
provider = "service-b"
model = "<mid-model-id>"
fallback = "<another-id>"
temperature = 0.0

[embed]     # local, never an API
provider = "local"
model = "embedding-model-a"
```

Rate limit: about **40 requests per minute, account-wide — not per model**. Set your
limiter to ~35 and leave headroom. More model slots do not buy throughput.

## Local embeddings

```bash
python - <<'EOF'
from sentence_transformers import SentenceTransformer
m = SentenceTransformer("embedding-model-a")
print("embedding dim:", len(m.encode("collateral free loan")))
EOF
```

First run downloads the model. Do it now, on a good connection, not mid-build.

Local service instead, if you prefer it or want a local chat fallback:

```bash
curl -fsSL https://local-service.example/install.sh | sh
local-service pull embedding-model-a
local-service pull model-j          # optional local chat fallback
```

## Prove the whole client path

Write `scripts/maadu_check_models.py` to call all four slots and print model id, latency
and token usage for each. Run it, and **paste the output into your setup PR** so the team
can see the key works. This is step B1's acceptance test; doing it at setup means B1 starts
from a known-good base.

---

# Checklist

Shared
- ☐ Python 3.11 confirmed
- ☐ venv active, prompt shows `(.venv)`
- ☐ `pyproject.toml` committed, `pip install -e ".[dev]"` clean
- ☐ folder scaffold + `__init__.py` files
- ☐ `.gitignore` committed
- ☐ `.env.example` committed, `.env` created and **not** committed
- ☐ `src/contracts/settings.py`
- ☐ pre-commit installed
- ☐ `pytest -q` green, `ruff check` clean
- ☐ setup PR merged, branch protection on `main`

Susai
- ☐ RapidOCR imports
- ☐ PaddleOCR imports, **or** `OCR_PRIMARY=rapidocr` set and the fallback noted in the PR
- ☐ three fixture PDFs committed
- ☐ KVB sanity check: ~25 pages, ~105 chars on page 25, 1 image

Maadu
- ☐ Service B key in `.env`
- ☐ **one real chat call succeeded** — listing models is not proof
- ☐ four exact model IDs + fallbacks in `config/models.toml`
- ☐ A1 and A2 are different families
- ☐ `temperature = 0.0` on every slot
- ☐ `embedding-model-a` downloaded and embedding locally
- ☐ `scripts/maadu_check_models.py` output pasted in the PR

Setup done → go to `PROMPT_<yourname>.md`, step A1 or B1.
