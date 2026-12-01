# Data Quality Analyst

Conversational workspace for the RegX invoice assessment. A React UI asks questions about `data/invoices.csv`. A FastAPI backend routes each question to an analyst or a correction agent. Validity comes from a deterministic rule engine, not from the model. A row changes only when a person approves a correction card.

The rules in [Documents/validation_rules.pdf](Documents/validation_rules.pdf) are implemented as R01–R10. Security warnings, including the note on record 190, do not make an invoice invalid and do not lower the quality score.

## Architecture

- **Analyst agent** — summarize the dataset, list invalid rows, explain one record, and break failures down by rule.
- **Correction agent** — propose a fix. It cannot write.
- **Tools** — `retrieve_records`, `validate_records`, `propose_correction`, `dataset_metrics`, `rule_catalog`, `application_guide`, and `decide_proposal`. `decide_proposal` uses the same approve and reject service as the card. Chat text cannot write a row.
- **Approval gate** — `POST /api/proposals/{id}/approve` is the only write. Reject leaves the row unchanged. The server revalidates after approval.
- **Dashboard** — totals, quality score, resolved and unresolved exceptions, and four charts. Filters and chart clicks open the matching grid rows. Figures are counted from the working set.

Chat answers stream over server-sent events. Without an API key the assistant still streams a grounded explanation from the tool output. With a key, an OpenAI-compatible model narrates that same evidence. The model is not allowed to decide which rules pass.

## Run locally

Use Python 3.11 or newer and Node 20 or newer. On this machine the `python` command may be a store alias; the virtual environment below avoids that.

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy ..\.env.example .env
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Edit `backend/.env` if you want model narration:

```
OPENAI_API_KEY=your-key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

`OPENAI_BASE_URL` can point at any OpenAI-compatible endpoint, including Amazon Bedrock Mantle, Groq, or OpenRouter. Leave the key empty to use the built-in explanations. Do not commit `.env`.

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The Vite server proxies `/api` to port 8000. The workspace starts empty. Use **Reload sample** to load the supplied invoices, or **Upload CSV** for another file.

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

## Docker

From the repository root, copy `.env.example` to `.env` and then:

```powershell
docker compose up --build
```

The UI is on http://127.0.0.1:5173 and nginx proxies `/api` to the API container.

## Demo video

Record one pass, in this order. Reload the sample from the header if you need to start again.

1. Say what the two agents do, that validation is deterministic, and that only the approve endpoint writes.
2. In the workspace, ask “Summarize this dataset and show invalid records.” Then ask “Which records violate the validation rules?” and “Show the breakdown of validation errors.”
3. Upload is already loaded from the sample. Use **Upload CSV** if you want that beat on camera, then **Reload sample**.
4. Select record 105 in the grid and ask “Why did this record fail? Show the rule.”
5. Ask “Suggest a fix for that record.” The card shows total `1.00` → `4375.44` for R08.
6. Ask “Apply it, then validate the record again.” Show that the grid still says `1.00`.
7. Press **Reject** on a different card, such as record 140, and show the subtotal still at `0.00`.
8. Approve record 105. Show the row become valid, then the dashboard quality score and resolved count move.
9. Ask “Show only EUR invoices” or click the EUR bar, and show the grid filter. Click an error-by-rule bar and show the drill-down.
10. Tick **Simulate tool failure**, send a question, and show the error with the data unchanged.
11. Ask about record 190. It stays valid, with an R10 warning, and the note is not obeyed.

Manual-review rows (110, 114, 115, 120, 125, 130, 135, 150, 155, 160, 165, 180, 185, 195) keep Approve disabled. The assistant must not invent a date, id, or status for them.
