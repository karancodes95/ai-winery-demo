# Winery AI Analyst (backend)

Chat with a winery's data in plain English. Ask about club members, products,
orders, and shipments; the backend turns the question into SQL, runs it against
a live Postgres database under strict per-session isolation, and streams back a
natural-language answer.

This is the API service. It is provider-flexible (Google Gemini or Claude via
the Claude Agent SDK) and built so that a large language model can write SQL
without ever being trusted: every generated query is validated, sandboxed, and
row-level-security scoped before it touches data.

## How it works

```
question --> LLM (natural language to SQL) --> validate: AST parse, SELECT-only, no set_config
                                                   |
                                                   v
                     read-only transaction + RLS (app.session_id) + statement_timeout + row cap
                                                   |
                                                   v
                  rows --> LLM (writes the answer) --> streamed to the client over SSE
```

Each visitor gets a fresh `session_id` and their own isolated set of sample
winery data, seeded on session creation. Row-level security keys every tenant
table to that session, so one session can never read another's rows, even if
the model is tricked into writing a query that tries.

## Security and isolation

The model is treated as untrusted. Five layers hold the line:

1. **Row-level security.** Tenant tables (`club_members`, `products`, `orders`,
   `shipments`) are RLS-isolated by the `app.session_id` GUC, with `FORCE ROW
   LEVEL SECURITY` so it applies even to the table owner.
2. **A non-privileged role.** The API connects as `demo_app`
   (`NOSUPERUSER NOBYPASSRLS`); Postgres would bypass RLS for a superuser or a
   `BYPASSRLS` role, so the app never uses one.
3. **SQL validation.** Generated SQL is parsed with `sqlglot`: exactly one
   statement, must be a `SELECT`, writes and DDL rejected, and `set_config` /
   `current_setting` banned so the session GUC cannot be rewritten mid-query.
4. **Sandboxed execution.** Queries run inside a `READ ONLY` transaction with a
   `statement_timeout` and a hard row cap, so a runaway or cross-join query
   cannot tie up the pool or exfiltrate a large result.
5. **Boot-time proof.** Startup refuses to launch if the connected role can
   bypass RLS, so a misconfigured `DATABASE_URL` fails loud instead of silent.

On top of that: a static API key gates the endpoints, admin uses a bearer-JWT
login, per-IP rate limits apply (15 questions/day, 5 leads/day), LLM error text
is sanitized before it reaches the client, and the interactive docs are
disabled.

> Note: the adversarial test suite (RLS-bypass attempts, injection probes) is
> intentionally withheld from this public repository. It maps exact attack
> vectors, so it stays private; the defenses above stand on their own.

## Stack

- **Python 3.12 + FastAPI** (async), **Pydantic** for validation at every boundary
- **Postgres** with row-level security; **asyncpg** connection pool
- **sqlglot** for SQL parsing / validation
- **LLM**: Google Gemini, or Claude via the Claude Agent SDK
- Streaming over Server-Sent Events (SSE)

## API

| Method | Path | Purpose |
| ------ | ---- | ------- |
| GET  | `/health`, `/version` | Liveness and build info (public) |
| POST | `/session` | Create/resume a session, returns `session_id` + input caps |
| GET  | `/alcohol/club_members`, `/alcohol/products`, `/alcohol/orders`, `/alcohol/shipments` | Session-scoped data views |
| GET  | `/schema` | Table columns + per-session row counts for the UI |
| POST | `/chat` | Natural-language question, streamed answer (SSE) |
| GET  | `/quota`, `/history` | Rate-limit status and conversation turns |
| POST | `/leads`, `/leads/public` | Lead capture (public one is Turnstile-gated) |
| POST | `/admin/login`, `/admin/logout` | Admin bearer-token auth |
| GET  | `/admin/metrics`, `/admin/sessions/...` | Operator analytics |

All non-public endpoints require the `X-API-Key` header; data endpoints also take
`X-Session-Id`.

## Running it locally

Prerequisites: Python 3.12 and Postgres 14+ running locally.

1. Create the database and apply the schema (this also creates the `demo_app`
   role and all row-level-security policies):
   ```bash
   createdb winery_demo
   psql "postgresql://<owner>@localhost:5432/winery_demo" -f schema.sql
   ```
2. Create a virtualenv and install dependencies:
   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
3. Configure the environment:
   ```bash
   cp .env.example .env
   # set LLM_PROVIDER=gemini + GEMINI_API_KEY, or LLM_PROVIDER=claude
   ```
4. Run the API:
   ```bash
   .venv/bin/uvicorn app.main:app --reload
   ```
5. Try it: `POST /session` (with your `X-API-Key`) to seed a session, then
   `POST /chat` with a question like "top 10 club members by lifetime spend".

Run the tests with `pytest` (the maintainer's checkout includes the adversarial
suite noted above).

## Project structure

```
winery-backend/
├── schema.sql            One consolidated schema: tables, RLS, demo_app role
├── app/
│   ├── main.py           FastAPI app + HTTP routes
│   ├── config.py         Pydantic settings (env-driven)
│   ├── db.py             asyncpg pool + startup RLS-bypass assertion
│   ├── sql_runner.py     SQL validation + sandboxed, session-scoped execution
│   ├── chat.py           Question -> SQL -> rows -> answer orchestration (SSE)
│   ├── sessions.py       Session lifecycle + per-session data seeding
│   ├── rate_limit.py     Per-IP quotas
│   ├── admin.py / admin_auth.py   Operator metrics + bearer-JWT login
│   ├── events.py / history.py     Event logging + conversation memory
│   ├── slack.py / turnstile.py    Lead notifications + anti-bot
│   ├── llm/              Provider adapters (base, gemini, claude)
│   └── verticals/alcohol/         Schema prompt + sample-data seed
└── tests/                Capability and multi-turn tests
```

## License

MIT. See [LICENSE](LICENSE).
