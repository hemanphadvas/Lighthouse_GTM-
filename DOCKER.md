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

## Session contract

Django serves the Angular shell and the API on one origin. GET /api/session/ sets a CSRF cookie and returns the signed-in email or 401. Send the current csrftoken cookie as X-CSRFToken on every POST. POST /api/signup/ and /api/login/ take JSON with email and password and establish a session. POST /api/logout/ clears it. /app/ requires a valid session.

Database sessions provide immediate logout revocation without browser-managed bearer or refresh tokens. The HttpOnly session cookie lasts seven days by default. Authentication logs contain event names and internal user IDs where available. Duplicate signup returns 409 and can reveal account existence.

Before public deployment disable debug, configure DJANGO_HOSTS, TLS, static hosting, private secrets and a least-privilege database role. Schedule clearsessions. Replace the per-process IP throttle with shared rate limiting and configure trusted proxy handling. Password recovery and email verification are outside this iteration.
