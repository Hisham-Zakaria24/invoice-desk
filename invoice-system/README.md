# Invoice Desk: Smart Invoice Processing System

Upload an invoice (PDF/PNG/JPEG), let AI read the fields, validate them, and route the invoice through a
role-based approval chain with a tamper-evident audit trail.

## Architecture

```mermaid
flowchart LR
  U[React app] -->|JWT| API[FastAPI]
  API --> DB[(PostgreSQL)]
  API -->|enqueue| R[(Redis)]
  R --> W[Celery worker]
  W -->|extract| X{{Claude API or OCR+regex}}
  W --> DB
  B[Celery beat, hourly] --> R
  W -->|email| M[SMTP]
```

**Invoice lifecycle**

```
UPLOADED -> PROCESSING -> EXTRACTED -> NEEDS_REVIEW (low confidence / any validation flag)
                              |              |
                              v              v
                    PENDING_MANAGER -> PENDING_FINANCE -> PENDING_ADMIN -> APPROVED -> PAID
                              \_____________ REJECTED -> RESUBMITTED -> (back to the chain)
```

The chain length depends on the amount (editable by an admin): default is up to 10,000 = Manager,
up to 1,00,000 = Manager + Finance, above = Manager + Finance + Admin. Amounts in other currencies are converted with `FX_RATES`.

## Run it

```bash
cp .env.example .env          # set SECRET_KEY, optionally ANTHROPIC_API_KEY
docker compose up --build
```

* App: http://localhost:5173
* API docs: http://localhost:8000/docs
* First login: `FIRST_ADMIN_EMAIL` / `FIRST_ADMIN_PASSWORD` from `.env` (default `admin@example.com` / `Admin@12345`).
* Demo users: `docker compose exec api python -m app.seed` creates manager@, finance@, uploader@, uploader2@example.com (password `Demo@12345`).

Without `ANTHROPIC_API_KEY`, extraction uses pdfplumber / Tesseract OCR plus regex (lower confidence, so more
invoices go to review). With it, Claude reads the document directly.

### Local development without Docker

```bash
# backend (needs PostgreSQL; set CELERY_EAGER=true to skip Redis and run tasks inline)
cd backend && pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg2://invoice:invoice@localhost:5432/invoice CELERY_EAGER=true UPLOAD_DIR=./uploads
uvicorn app.main:app --reload
# frontend
cd frontend && npm install && npm run dev
```

## What makes it production-minded

| Area | What is implemented |
|---|---|
| Duplicates | SHA-256 file hash (unique), plus a partial unique index on (vendor, invoice number); duplicates are flagged and must be rejected |
| Validation | Required fields, subtotal + tax = total, GSTIN format **and check digit**, date sanity, credit-note signs, currency known |
| Approvals | Amount-based chain, row-level locking (no double approval), no self-approval, no approving twice, manager delegation when out of office, 48h reminders |
| Audit | Every action logged; table is append-only via a DB trigger; rows are hash-chained and verifiable from Admin > Audit log |
| Security | bcrypt, JWT, login lockout, magic-byte upload check, size limit, random stored filenames, CSV/Excel formula-injection guard, extraction prompt treats documents as untrusted data |
| Reliability | Celery with retries (2s/4s/8s), then FAILED with a manual retry button; heuristic fallback when Claude is unavailable |

## Tests

```bash
cd backend && pytest
```

The unit tests cover the state machine, validation rules, GSTIN checksum, approval chain and permissions,
text extraction parsing, and audit-chain tamper detection.

## Roadmap ideas

Alembic migrations, S3 storage (swap `services/storage.py`), line-item extraction, three-way PO matching,
payment-run batches, Slack notifications, per-vendor bank detail change alerts.
