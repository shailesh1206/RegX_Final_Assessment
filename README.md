# Data Quality Analyst

Conversational workspace for inspecting invoice data, explaining validation failures, and correcting rows safely. A React application asks questions about the working set. A FastAPI backend routes each question to an analyst agent or a correction agent. Validity comes from a deterministic rule engine. A row changes only after a person approves a correction card.

The rules in [validation_rules.pdf](validation_rules.pdf) are implemented as R01–R10. The supplied invoices are in [data/invoices.csv](data/invoices.csv). A security warning, including the note on record 190, does not make an invoice invalid and does not change the quality score.

## Architecture

- **Analyst agent** summarizes the dataset, lists invalid rows, explains a record, and breaks failures down by rule.
- **Correction agent** proposes a fix. It cannot write.
- **Tools** are `retrieve_records`, `validate_records`, `propose_correction`, `dataset_metrics`, `rule_catalog`, `application_guide`, and `decide_proposal`. `decide_proposal` uses the same approve and reject service as the card. Chat text cannot write a row.
- **Approval gate.** `POST /api/proposals/{id}/approve` is the only write. Reject leaves the row unchanged. The server revalidates after approval and rolls the write back if the row is still invalid.
- **Dashboard** shows totals, the quality score (valid / total × 100), and resolved and unresolved exceptions, with four charts. Filters and chart clicks open the matching grid rows. Every figure is counted from the working set.

Chat replies stream over server-sent events. With an empty API key, the assistant streams an explanation built from the tool output. With a key, an OpenAI-compatible model narrates that same evidence. Rule results come from the engine.

The design note is [DESIGN.md](DESIGN.md).

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer

## Run locally

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy ..\.env.example .env
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000. The workspace starts empty. Use **Reload sample** to load the supplied invoices, or **Upload CSV** for another file.

## Configuration

Copy `.env.example` to `backend/.env`. Leave the key blank to use the built-in explanations. Set it only when you want model narration:

```
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

`OPENAI_BASE_URL` accepts any OpenAI-compatible endpoint, including Amazon Bedrock Mantle, Groq, or OpenRouter. Do not commit `.env`.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

## Docker

From the repository root, copy `.env.example` to `.env`, then:

```powershell
docker compose up --build
```

The UI is on http://127.0.0.1:5173. Nginx proxies `/api` to the API container.
