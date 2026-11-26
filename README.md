# Winery AI Analyst: Chat With Your Winery Data

An owner console for a fictional winery. The owner asks about club members, products, orders and shipments in plain English; AI turns the question into SQL over a live database, streams back the answer and shows live charts and data tables. Demo data only.

**Live demo:** https://demo.bytcra.com/winery/

## What is in this repo

| Path | What it is |
| ---- | ---------- |
| `index.html` | Landing page with the two demo options |
| `winery-admin/` | Owner Console: chat, data tables and a revenue chart (plain HTML, CSS and JavaScript) |
| `winery-user/` | Customer Portal: placeholder page, coming soon |
| `winery-backend/` | The API that answers the chat (FastAPI and Postgres) |

## How it works

```
question --> LLM writes SQL --> validated: one statement, SELECT only
                                    |
                                    v
        read-only transaction + row-level security for this session + row cap
                                    |
                                    v
             rows --> LLM writes the answer --> streamed to the page (SSE)
```

Each visitor gets a fresh session seeded with its own sample winery data. Row-level security ties every table to that session, so one visitor can never read another visitor's rows, even if the model is tricked into trying.

## Security

The model is treated as untrusted. Generated SQL is parsed and must be a single `SELECT`, runs in a read-only transaction with a timeout and a row cap, and the API connects as a role that cannot bypass row-level security. Endpoints sit behind an API key and per-IP daily limits. Details: [winery-backend/README.md](winery-backend/README.md) and [winery-backend/SECURITY.md](winery-backend/SECURITY.md).

## Stack

- **Front end:** plain HTML, CSS and JavaScript, no build step
- **Backend:** Python 3.12, FastAPI, Pydantic, Postgres with row-level security, asyncpg, sqlglot
- **LLM:** Google Gemini, or Claude via the Claude Agent SDK
- **Streaming:** Server-Sent Events

## Hosting

1. **Pages:** static files served by nginx on an Oracle Cloud (OCI) Ubuntu server, behind Cloudflare, at https://demo.bytcra.com/winery/. GitHub Pages also publishes them from this repo's `main` branch.
2. **API:** the backend runs under uvicorn as a systemd service bound to localhost on the same Oracle Cloud server, behind nginx and Cloudflare, at `https://demo-api.bytcra.com/winery`. Its Postgres database runs on the same server.

## Deployment

1. **Pages on demo.bytcra.com:** changed files are copied to the server's web root over SSH, then their SHA-256 checksums are compared with the repo copies.
2. **GitHub Pages:** each push to `main` runs GitHub's `pages-build-deployment` workflow, which republishes the pages.
3. **API:** the server runs the backend from a git checkout of this repo. To deploy, pull `main` there, install any changed requirements into the backend's virtualenv (see [winery-backend/README.md](winery-backend/README.md)), and restart the backend's systemd service. The service reads the checkout's commit when it starts, so `GET /version` on the API shows what is live.
4. **Settings:** a `.env` file next to the backend on the server. Git ignores it, so it stays out of the repo.

## Run it locally

1. Start the backend: follow [winery-backend/README.md](winery-backend/README.md).
2. Serve the repo folder with any static file server and open `winery-admin/` with your local API and key in the address, for example `winery-admin/?api=http://localhost:8000&key=<your-local-key>`. The `api` value is accepted only for `localhost` or `127.0.0.1`. Without it the page calls the hosted API at `https://demo-api.bytcra.com/winery`.
3. If the page's origin differs from the API's, add it to `ALLOWED_ORIGINS` in the backend `.env`.

## License

MIT. See [winery-backend/LICENSE](winery-backend/LICENSE).

---

Built by [Bytcra](https://bytcra.com)
