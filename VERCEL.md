# Vercel deployment

The root directory is the repository root. Vercel uses `pyproject.toml` to build the Angular assets and collect Django static files. The Django WSGI application is `config.wsgi:application`. Keep the default Python entrypoint, build command and output settings. Do not configure Docker for this deployment.

## Project environment variables

In **Project → Settings → Environment Variables**, add these for both **Preview** and **Production**. Preview needs them too, or preview deployments will show the configuration page instead of starting the application.

| Name | Value |
| --- | --- |
| `DATABASE_URL` | `postgresql://postgres.hkkvnmirhwnqeyzwhgcz:<URL-ENCODED-DATABASE-PASSWORD>@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require` |
| `DJANGO_SECRET_KEY` | A randomly generated value that stays the same across deployments |
| `GEMINI_API_KEY` | A private Google AI Studio key for live generation |
| `GTM_MOCK` | `0` for live Gemini responses, or `1` for demo mode |
| `GEMINI_MODEL` | Optional. Defaults to `gemini-3.5-flash-lite` |

Use the Supabase **Session pooler** endpoint at port **5432**. Percent encode reserved characters in the database password when placing it in the URL. For example, encode `@` as `%40`. Never put the actual password or API key in this file or commit them to GitHub.

Generate a Django secret on your computer with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

The app reads Vercel's deployment host variables for `ALLOWED_HOSTS` and trusts its HTTPS proxy header. Its UI and API share one origin, so no CORS or separate CSRF origin setting is needed for the default deployment.

## Supabase database setup

The configured Supabase project is `hkkvnmirhwnqeyzwhgcz`. Django's accounts, sessions and project migrations have already been applied to that database. A new Preview deployment using this same project can sign in to the same data. Vercel does not run Django migrations automatically. For future schema changes, run `python manage.py migrate --noinput` against the target database from a trusted environment before deploying.

After changing a Vercel variable, redeploy the affected deployment. Check `/healthz/` to confirm database connectivity and that its application tables exist.

Vercel's Django setup is documented in its [Django deployment guide](https://vercel.com/docs/frameworks/full-stack/django). Supabase connection options are documented in its [PostgreSQL connection guide](https://supabase.com/docs/guides/database/connecting-to-postgres).
