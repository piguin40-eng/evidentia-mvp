# Personal mobile chat repair — 2026-12-12

Target ONLY `srv-d96n1958nd3s73c273i0`, https://evidentia-ytra.onrender.com.
Base live commit b0388eaeb0560c3cacebe72123060abdb9d8f605.
Do not merge into main or redeploy other applications as part of this repair.

## State
- Candidate prepared, NOT live. Render browser session requires login.
- Grounded retrieval rejects manifests and unrelated neighbours; removes hardcoded dental answer routing.
- GPT-4.1 snapshot generates answers from retrieved content, citations and short conversation history.
- Production generative activation still requires key configuration and isolated deployment.
- Model output is not clinical validation; source transcriptions may contain errors and performance must be checked for real questions.

## Budget
User authorized maximum EUR5/month for this app. Persistent SQLite ledger `data/ai-budget.sqlite` uses atomic reservations before calling OpenAI. Fixed model and rates, no automatic retries. Timeout/error retains the reservation. Settles on confirmed usage only; framing/UTF8 upper bound used for input tokens. All completion tokens reserved in advance.
Official snapshot rates checked 2026-12-12: GPT-4.1 $2/M input, $8/M output. Accounting uses EUR1.50 per USD for a conservative exchange/tax margin, not a live FX guarantee. Unrelated API account use and hosting not covered. Review if provider prices or taxes change. Do not delete ledger.

QA charges/reservations are kept separately at ../evidentia-chat-qa-budget.sqlite. Before production activation initialize the ledger with a conservative EUR0.05 QA charge for December (verify QA ledger has not grown beyond that first):
- EVIDENTIA_AI_INITIAL_MONTH=2026-12
- EVIDENTIA_AI_INITIAL_NANOEUR=50000000
The bootstrap row is idempotent and only affects that month.

## Deployment after authenticated Render access
1. Change ONLY target service branch to fix/personal-chat-20261212; preserve disk, plan and credentials. Confirm exact service.
2. Save env EVIDENTIA_ENABLE_OPENAI_CHAT=true and OPENAI_MODEL=gpt-4.1-2025-04-14 plus QA bootstrap. Never deploy old code with a key enabled.
3. Deploy candidate and verify live commit and health.
4. Configure API key server-side through protected authenticated app config or Render Dashboard, never chat/tool output. Existing app `POST /api/ai/client-config` persists key mode0600. Set provider openai, externalAiEnabled true. The inference path forces the fixed budgeted model regardless of client preferences.
5. Verify /api/ai/status active/model/budget. Browser questions, follow-up, and mobile viewport. Confirm real model answer, no generic template, visible sources.
6. Confirm no-source, auth, provider failure and exhausted-cap responses; budget exhaustion can be tested locally without exhausting the real budget.
7. On rollback disable generative mode before reverting code to avoid unmetered old path. Preserve ledger and private data.

Tests: python3 -m unittest discover -p 'test_*.py'; node --check app.js; py_compile server.py budgeted_ai.py grounded_chat.py.
