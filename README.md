# LeadFlow: AI Lead Automation for a Service Business

LeadFlow takes in leads from a web form or webhook, checks and stores them, uses AI to score and prioritize each one, drafts a personal reply, runs a follow-up email sequence, and reports results. It alerts an admin on Telegram when something fails.

The business is simulated: "Great Lakes Comfort HVAC", a residential heating and cooling company. All emails go to a local test inbox (Mailpit), and the app refuses to send through real mail servers.

## How a lead moves through the system

```mermaid
flowchart LR
    F[Web form / webhook] -->|POST /leads| V[Validate + dedupe]
    V --> DB[(PostgreSQL)]
    V -->|background| AI[AI scoring<br/>LM Studio or Claude]
    AI -->|fails?| R[Rules fallback]
    AI --> S[Schedule 3 follow-ups]
    R --> S
    N1[n8n · every 15 min] -->|POST /followups/run| M[Send due emails]
    M --> MP[Mailpit test inbox]
    M -->|failures| TG[Telegram alert]
    N2[n8n · daily 8:07 AM] -->|GET /reports/summary.txt| TG
    ST[Booked / won / lost] -->|PATCH status| X[Cancel pending emails]
```

## Features

| Area | What it does |
|---|---|
| Intake | Validates email, US phone (normalized) and service type; rejects bad input with clear 422 errors |
| Deduplication | The same email within 30 days returns the existing lead and logs the attempt |
| AI scoring | 0–100 score, hot/warm/cold priority, one-line reason and a drafted reply. Output is strict JSON and checked before use. |
| Resilience | If the AI is down or returns bad data, transparent keyword rules take over, so no lead gets stuck |
| Follow-ups | Step 1 goes out right away for hot leads, step 2 at 2 days, step 3 at 5 days. Booked, won or lost cancels the rest. |
| Audit trail | Every change goes into an `activities` table; every AI decision is stored in `ai_results` |
| Reporting | `/reports/summary` (JSON) and a plain-text version for Telegram, built only from database rows |
| Alerts | n8n sends a Telegram message when emails fail or LeadFlow is unreachable |
| Logging | JSON logs, one event per line |

## Tech stack

FastAPI · SQLAlchemy 2 · PostgreSQL 17 (Docker) · Pydantic · httpx · LM Studio (local Gemma) or the Claude API · n8n · Mailpit · pytest

## Run it

```bash
cp .env.example .env
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d                     # PostgreSQL + Mailpit
uvicorn app.main:app --port 8010         # API docs at http://localhost:8010/docs
```

Then import the two files in `n8n/` into n8n and select your Telegram credential. Open http://localhost:8025 to see the emails.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/leads` | Submit a lead (201 new, 200 duplicate) |
| GET | `/leads?status=` | List leads |
| GET | `/leads/{id}` | Lead detail with activity history and latest AI result |
| POST | `/leads/{id}/score` | Re-score on demand |
| PATCH | `/leads/{id}/status` | Update status (booked, won and lost stop follow-ups) |
| POST | `/followups/run` | Send due follow-ups (called by n8n) |
| GET | `/reports/summary` | Performance report |
| GET | `/health` | App and database check |

## Database

`leads`, `ai_results`, `followups`, `activities`. Tables are created at startup with SQLAlchemy. A production setup would use Alembic migrations (see Known limitations).

## Tests

```bash
python -m pytest -q
```

30 tests. They run on a throwaway SQLite database, AI calls are mocked, and email sending is stubbed. They cover validation, duplicates, AI parsing and fallback, follow-up scheduling and cancellation, failure recording, the SMTP safety guard and reports.

## Known limitations

- No database migrations yet (Alembic), so schema changes need a fresh database
- No authentication on the API; it is meant to run on localhost or behind a gateway
- Appointment scheduling is a status change, not a real calendar integration
- The local AI model is slower (about 10–30 seconds per lead) than a hosted API

## Next improvements

- Alembic migrations, plus an API key on write endpoints
- Real booking link (Cal.com or Google Calendar) in step 1 emails
- A/B test reply drafts and track reply rates
- GitHub Actions running the tests on every push
