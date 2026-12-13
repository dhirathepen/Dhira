# Dhira

Dhira is a personal writing site with a CMS frontend. `frontend/` contains the
site assets, while `app/` and `api/` contain the Flask API.

## Database configuration

The application connects to Supabase using its HTTPS project URL and a
server-side service-role key. Copy `.env.example` to `.env` for local use.
`SUPABASE_SERVICE_ROLE_KEY` must never be exposed to the browser or committed.

Required environment variable names:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `IP_HASH_SECRET`

Optional: `ALLOWED_ORIGINS` (comma-separated browser origins), `FLASK_ENV`,
`COOKIE_SECURE`, `SESSION_COOKIE_NAME`, `SESSION_TTL_DAYS`, `MAX_UPLOAD_MB`,
`STORAGE_BUCKET`, and `TRUST_PROXY`.

`.env` and `vercel.env` are ignored by Git. `.env.example` contains names only.

## Vercel deployment checklist

1. Open **Project → Settings → Environment Variables** and add
   `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `IP_HASH_SECRET` for
   **Production**. Add `ALLOWED_ORIGINS` when the frontend uses a separate
   origin.
2. Set `SUPABASE_URL` to the HTTPS project URL ending in `.supabase.co`. Set
   `SUPABASE_SERVICE_ROLE_KEY` to the project's server-side service-role key.
3. Run `supabase/migrations/0003_rate_limit.sql` in the Supabase SQL Editor.
4. Redeploy after setting variables, then open `/api/health` to check that the
   environment is present and Supabase is reachable. The endpoint returns
   booleans for environment status and never returns variable values.

## Local development

Install dependencies and run the Flask application:

```powershell
python -m pip install -r requirements.txt
flask --app api.index:app run --host 127.0.0.1 --port 5000
```

The frontend is served by Vercel's static build configuration. Run
`python scripts/prepare_vercel.py` to prepare its generated `public/` tree.
