# Lighthouse GTM

## Local development with Docker Desktop

Use Docker Desktop in Linux container mode and Python 3.12. From the repository root run the following command.

```powershell
python dev.py
```

The launcher builds Angular in a Node 22 image, starts PostgreSQL 17, waits for database readiness and runs Django migrations before starting the development server. Once ready, open http://127.0.0.1:8000/login/. Repeat the command after source changes. No local npm or pip installation is required.

PostgreSQL is the only application database. Django connects to db:5432 over the Compose network. Only the web service publishes a loopback port. The pgdata volume persists through container rebuilds and shutdowns. Keep .local/db-key and .local/django-key private and retain them with the volume.

If .local/pending-users.json exists, the launcher streams this private one-time export into PostgreSQL. The import preserves password hashes and account IDs, skips sessions and refuses to merge into a populated user table. After success the launcher removes the temporary export. Sign in again. The original database file remains offline outside the Docker build context.

```powershell
python dev.py ps
python dev.py logs --tail 100 web db
python dev.py exec db psql -U copilot -d copilot
python dev.py down
```

Do not use down -v unless you intend to delete the database volume. This Compose setup is for local development only.

## Gemini and demo mode

The integrated app defaults to the built-in demo responses when no key or mode is set. To use live generation, copy `.env.example` to `.env` if the file does not exist, add one or more provider keys and set `GTM_MOCK=0`. Supported providers are Gemini, OpenAI, Groq (`GROQ_API_KEY`), xAI Grok (`XAI_API_KEY`) and OpenRouter (`OPENROUTER_API_KEY`). Set `LLM_PROVIDER_ORDER` to control failover order; each provider can have comma-separated `*_API_KEYS` and model lists. To enable the private customer dashboard at `/admin/`, set `ADMIN_DASHBOARD_PASSWORD` in `.env`. Run `python dev.py` again to recreate the web service. Set `GTM_MOCK=1` to force demo mode. The app keeps the mode of each saved project. Start a fresh project after switching modes.

Website intake still makes public HTTP requests in demo mode. In live mode, relevant company information, extracted text, deck images, contact names and lead signals may be sent to Gemini. Only submit data you are authorized to share. The service stores parsed contacts and source references. It discards the uploaded files, image bytes and crawled page bodies after analysis.

## Project lifecycle

- Analyze a company using a pitch, website or deck. Decks support PDF and PPTX up to 25 MB. Up to eight low-text slides can contribute images.
- Use the project selector to reopen a saved analysis. Save progress to persist profile edits and answers before generation. A change marks an existing strategy as outdated. Regenerating replaces the strategy and clears dependent reports and sequences.
- Run optional competitor research. Upload a UTF-8 CSV or select fictional leads. Use [the bundled CSV](data/sample_leads.csv) as a column reference. Limit each project to 50 contacts including samples. Provide a sender name, email and postal address before drafting.
- Save or approve each sequence after editing. Approval enables JSON export only. The final PDF includes pending drafts as well. The app never sends mail.

The session-protected API lives under `/api/projects/`. GET lists owned projects. POST `analyze/` accepts multipart data. GET `<id>/` reopens a project. POST `<id>/<action>/` accepts the current revision for inputs, strategy, competitors, leads or review. A stale revision returns HTTP 409. Downloads use `<id>/download/` followed by `report.pdf/`, `strategy.md/` or `approved.json/`.

## Session contract

Django serves the Angular shell and the API on one origin. GET /api/session/ sets a CSRF cookie and returns the signed-in email or 401. Send the current csrftoken cookie as X-CSRFToken on every POST. POST /api/signup/ and /api/login/ take JSON with email and password and establish a session. POST /api/logout/ clears it. /app/ requires a valid session.

Database sessions provide immediate logout revocation without browser-managed bearer or refresh tokens. The HttpOnly session cookie lasts seven days by default. Authentication logs contain event names and internal user IDs where available. Duplicate signup returns 409 and can reveal account existence.

See [Railway deployment](RAILWAY.md) for the production container, TLS, secrets and database configuration. Schedule clearsessions and use shared rate limiting before scaling to multiple workers. Password recovery and email verification are outside this iteration.
