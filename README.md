# LedgerLens — Intelligent Invoice Processing

<img width="1796" height="876" alt="LedgerLens Invoice Review Dashboard" src="https://github.com/user-attachments/assets/76ea682f-42b4-4ffe-b1bb-bd06a752e663" />

An end-to-end accounts payable automation portfolio project: ingest an invoice, extract structured data with evidence, reconcile it against purchasing records, identify exceptions, route it for human review, and export approved records.

This is an advanced **local demonstration**, not a production financial service. No actual payments are executed. All bundled invoices and purchase records are fictional.

## What it demonstrates

- Native PDF extraction and page-level OCR fallback for scanned PDFs, PNG and JPEG.
- Typed invoice records, source quotes, page numbers, token bounding boxes, and OCR confidence.
- Deterministic header/line-item extraction; optional schema-validated, evidence-grounded LLM candidate extraction.
- Exact-decimal totals validation, purchase order / goods receipt / invoice three-way matching, duplicate detection (file hash and business identity), and Isolation Forest anomaly screening.
- Durable database-backed asynchronous queue with retry limits, leases, idempotent uploads, transactional review and audit events.
- FastAPI REST API, dedicated invoice inbox and review studio with original document previews, approximate source overlays, editable line-item rows, three-way comparison, human approval, approved-only CSV, metrics and Swagger UI.
- SQLite quick start, a PostgreSQL Docker Compose configuration, reproducible synthetic benchmark, automated tests, and GitHub Actions workflow.

## Architecture

```mermaid
flowchart LR
    U[Invoice upload] --> A[FastAPI]
    A --> Q[(Durable job queue + storage)]
    Q --> W[Worker]
    W --> X[PDF text / Tesseract OCR]
    X --> E[Typed extraction + source evidence]
    E --> V[Decimal validation]
    V --> M[Three-way matching + duplicate checks]
    M --> N[Isolation Forest]
    N --> Q
    Q --> D[Review dashboard]
    D --> R{Human decision}
    R -->|Correction| M
    R -->|Approved| C[CSV export]
    R -->|Rejected| H[Audit history]
    R --> H
```

Records never become approved simply because the model predicts that they look valid.

## Run locally

Prerequisites: Python 3.12, Tesseract OCR with English language data, Git (optional).
Install Tesseract using the package manager for your OS, or use the Docker option below. Confirm `tesseract --version` works in your terminal before starting.

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m app.dev
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app.dev
```

Open <http://127.0.0.1:8000>. Click **Load demo invoices**, wait for processing, and open any invoice from the inbox. The review studio pairs the original page with findings, extracted fields and purchase records. Click an evidence link to highlight approximate supporting tokens. Reject the duplicate before approving the matching original, then export approved invoices. API docs: <http://127.0.0.1:8000/docs>. Stop with Ctrl+C.

The default local database is stored under `var/`. Use a fresh `DATA_DIR` to repeat the sample workflow independently.

### Docker Compose (optional PostgreSQL deployment configuration)

Copy `.env.example` to `.env`, replace both placeholder secrets with unique strong URL-safe values and leave LLM disabled for the offline demo. Then run:

```bash
docker compose up --build
```

Open the same dashboard and enter the API token you set. Stop with `docker compose down` (keeps database volume); adding `-v` deletes the demo database. This configuration is supplied but was not exercised in the original local test environment.

### API example

```bash
curl -F "file=@samples/01-valid.pdf" http://127.0.0.1:8000/api/documents
curl http://127.0.0.1:8000/api/documents
curl http://127.0.0.1:8000/api/metrics
```

When API_TOKEN is configured, supply `Authorization: Bearer YOUR_TOKEN` on API requests. The dashboard prompts for it. Uploads return HTTP 202; poll the records endpoint for the resulting state. In Swagger UI, supply the Authorization header manually where prompted.

| Endpoint | Purpose |
|---|---|
| POST /api/documents | Queue PDF/image |
| GET /api/documents | List records and decisions |
| GET /api/documents/{id} | Evidence, findings, audit and invoice |
| GET /api/documents/{id}/preview?page=1 | Authenticated rasterised PNG of one original page |
| POST /api/documents/{id}/review | Save corrections, approve or reject with version and note |
| GET /api/reference | Purchase order and receipt data |
| POST /api/reference/orders | Add purchase order |
| POST /api/reference/receipts | Add goods receipt |
| GET /api/metrics | Counts and processing metrics |
| GET /api/export | Download approved records only |

## Reproducible test and evaluation commands

```bash
python -m unittest discover -s tests -v
python -m scripts.evaluate --gate --output docs/benchmark-results.json
# Optional: stop the demo first, then test a fresh HTTP server on port 8000
python -m scripts.smoke_http
```

The bundled local evaluation produced **64/64 exact header fields, 8/8 exact line-item sets and 8/8 expected routes** on eight designed synthetic fixtures; 17 automated tests passed in the original build; the review-studio update adds two preview API tests (19 passing in local regression testing). The eight expected header fields include an intentionally absent PO number. These results verify a controlled regression set; they are **not** an estimate of generalisation or accuracy on real-world invoices. The model was trained on synthetic history. Runtime depends on hardware and OCR. A separate live HTTP smoke test passed the upload/sample queue, all eight processed records, duplicate rejection, valid approval, reference records, static asset serving and approved CSV export. The original JavaScript passed a syntax check; the original interactive browser rendering was not exercised. The redesigned review studio adds a separate bounded PNG preview endpoint and direct line-item editing. Local API regression and HTTP smoke tests passed; interactive browser testing of the new interface remains pending because the Chromium executable was unavailable.

See [benchmark evidence](docs/benchmark-results.json) and [the study guide](docs/STUDY_GUIDE.md). GitHub Actions will run the tests and gate when committed to GitHub; no hosted CI run is claimed yet.

## Repository map

| Path | Responsibility |
|---|---|
| app/ocr.py | Document type checks, PDF/OCR extraction |
| app/extraction.py | Typed field extraction with evidence, optional grounded LLM |
| app/schema.py | Pydantic data contracts |
| app/matching.py | Arithmetic and three-way reconciliation |
| app/anomaly.py | Feature engineering and Isolation Forest |
| app/store.py | SQL persistence, queue, decisions, history |
| app/worker.py | Asynchronous orchestration |
| app/main.py | API routes and approved CSV |
| app/static/ | Dashboard HTML, CSS, JS |
| scripts/generate_samples.py | Synthetic document generation |
| scripts/evaluate.py | Field and route benchmark, regression gate |
| tests/ | Unit and API integration tests |
| docs/ | Study, deployment, security and benchmark notes |

## Engineering choices and limits

SQLite is the tested local database; PostgreSQL is supported by a separate configuration. The database queue replaces a separate Celery/Redis broker, simplifying a portfolio deployment while still demonstrating leases and retries. The dashboard is dependency-light vanilla JavaScript rather than React. Tesseract and native PDF text replace fine-tuned LayoutLMv3; the current extraction is designed for labelled English templates, not arbitrary invoices. The optional LLM path is off by default and has no live provider evaluation. The model score is not a calibrated probability or proof of fraud. The project does not implement an ERP connector, real payment routing, production SSO, model registry or deployed AWS stack.

Preview highlights indicate approximate source text-token matches, not independently verified field geometry; rotated PDF pages are displayed without overlays. The interface's quantity comparison shows this invoice only; authoritative checks also account for earlier approved invoices.

Read [Deployment](docs/DEPLOYMENT.md) and [Security](docs/SECURITY.md) before sharing. Use fictional invoices and keep secrets and database files outside Git.
