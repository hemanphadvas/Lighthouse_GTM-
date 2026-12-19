# Deploy Lighthouse GTM to Railway

Use one web service and one PostgreSQL service in the same Railway project and environment. The root Dockerfile builds the Angular UI, compresses its assets and serves it alongside the Django API through Gunicorn and WhiteNoise. No separate frontend build, CORS setup or FastAPI service is required.

## Using Supabase instead of Railway PostgreSQL

Skip adding PostgreSQL to the Railway project. In Supabase, open **Connect** and copy the **Session pooler** connection string (port 5432). Replace `[YOUR-PASSWORD]` with the database password and paste the whole string as `DATABASE_URL` in the web service's variables. Do not use the direct connection: it is IPv6-only. The app turns on SSL for any `*.supabase.com` or `*.supabase.co` host. If you use the transaction pooler (port 6543), the app disables server-side cursors for you.

## First deployment

1. Add PostgreSQL to the project. Keep its persistent volume. A new database starts empty. Local users and projects stay on your computer.
2. Add the GitHub repository as the web service. Select the branch containing `railway.json`, with the repository root as the build context. Leave the build and start command overrides empty. If Railway offers to import Compose, use the Dockerfile web service instead. Compose is for local development.
3. In the web service's Variables tab, reference the Postgres service and add a dedicated Django secret. If your database service has another name, use that name in the reference.

   | Variable | Value |
   | --- | --- |
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` using the private database address |
   | `DJANGO_SECRET_KEY` | A new random value, kept stable across deploys |
   | `ADMIN_DASHBOARD_PASSWORD` | Admin dashboard password; set it to the chosen private value |
   | `GTM_MOCK` | `1` for a demo, or `0` with a live API key |
   | `GEMINI_API_KEY` | Optional Gemini key; at least one provider key is needed for live generation |
   | `OPENAI_API_KEY` | Optional OpenAI failover key |
   | `GROQ_API_KEY` | Optional Groq inference failover key |
   | `XAI_API_KEY` | Optional Grok failover key |
   | `OPENROUTER_API_KEY` | Optional OpenRouter failover key |
   | `LLM_PROVIDER_ORDER` | Optional order, e.g. `gemini,groq,openrouter,openai,grok` |
   | `GEMINI_MODEL` | Optional override for `gemini-3.5-flash-lite` |
   | `OPENAI_MODEL` | Optional override for `gpt-4o-mini` |
   | `GROQ_MODEL` | Optional override for `openai/gpt-oss-20b` |
   | `XAI_MODEL` | Optional override for `grok-4.7` |
   | `OPENROUTER_MODEL` | Optional override for `openrouter/free` |

   Generate a secret locally with `python -c "import secrets; print(secrets.token_urlsafe(64))"`. Paste only the output into Railway. Never commit secrets. If you already linked `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGPASSWORD`, those work without `DATABASE_URL`. URL parameters take precedence. Keep any SSL settings supplied by the provider.

   The gateway logs a safe provider/model failure and tries the next configured key/model/provider on errors or timeouts. If all eligible configured choices fail, the API reports that all LLM providers failed. Use comma-separated `*_API_KEYS` and `*_MODELS` variables to configure additional keys and model fallback order. Competitor research uses Gemini Search first and can fall back to OpenRouter web search.

4. Under web service networking, generate a public domain. Use Railway's assigned `PORT` for routing. The app reads `RAILWAY_PUBLIC_DOMAIN` automatically. For extra domains, set `DJANGO_HOSTS` to the exact comma-separated hostnames without schemes. The default UI and API share an origin. Only configure `DJANGO_CSRF_TRUSTED_ORIGINS` for additional trusted HTTPS origins, including the scheme.
5. Apply the changes. Railway runs `python manage.py migrate --noinput` before deploying, then requests `/healthz/`. Verify the deployment logs, open `/login/` over HTTPS and register a new account. The app shows the active model or a demo label.

## Operations

- A 503 from `/healthz/` indicates an unavailable database or missing project table. Check the database reference, networking and migration logs. A 400 on the app usually indicates a missing hostname. Keep debug disabled.
- The web process uses one worker and four threads by default. The current login and generation limits are per process. Before opening live generation to public registration, configure provider spending limits and shared throttling. Public signups could consume your Gemini quota.
- Keep the database private, restrict its application role, configure backups and schedule `python manage.py clearsessions`. Before schema changes, back up important data. Rolling back a web image does not roll back migrations.
- HTTPS is terminated by Railway. The app trusts its forwarded protocol and client IP on Railway. HSTS covers the current host only. The internal readiness endpoint is exempt from HTTPS redirects and returns no account details.

Railway references include [configuration as code](https://docs.railway.com/config-as-code/reference), [PostgreSQL](https://docs.railway.com/databases/postgresql), [variables](https://docs.railway.com/variables) and [health checks](https://docs.railway.com/deployments/healthchecks).
