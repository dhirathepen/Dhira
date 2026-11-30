# Dhira

Dhira is a personal writing site with a CMS admin panel. The existing frontend in
[`frontend/`](frontend) remains the source of the site's HTML, CSS, JavaScript,
images, animations, and browser behavior. Flask handles the existing `/api/*`
contracts; Supabase Postgres and private Supabase Storage hold application data;
Vercel serves the static site and runs the Python function.

`app/` contains the Flask backend, with `api/index.py` as the Vercel function
entrypoint. `frontend/` is the canonical static source; `scripts/` contains
administrative, import, reset, and deployment-build utilities. In particular,
`scripts/prepare_vercel.py` copies the unchanged frontend into generated
`public/` output—it is not a second frontend. The remaining `backend/` folder
is not an application: it holds the legacy SQLite source used by the importer
and a private local environment file. Legacy Node code is preserved in the
`legacy-backend-snapshot` tag.

## Requirements

- Python 3.11 or newer (Vercel is pinned to Python 3.12)
- A Supabase project for local use and deployment
- Supabase CLI for applying migrations
- Vercel CLI for local Vercel routing and deployment

## Local setup

1. Create a Supabase project.
2. Set up Python and create local configuration:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   Copy-Item .env.example .env
   python -m pip install -r requirements-dev.txt
   ```

   Fill in the required Supabase and security values in `.env` as described in
   [Environment variables](#environment-variables).
3. Apply the migrations to the project:

   ```powershell
   supabase link --project-ref "your-project-ref"
   supabase db push
   ```

4. To carry over the existing SQLite content, preview and then run the importer:

   ```powershell
   python scripts\migrate_data.py --dry-run
   python scripts\migrate_data.py
   ```

   The importer reads SQLite in read-only mode, preserves row IDs, and uploads
   image bytes to the private Storage bucket. It is safe to rerun for the same
   source data. Review the counts before importing. If the ignored local
   `backend/data/dhira.sqlite` file is unavailable, restore the source database
   or backup and set `SOURCE_SQLITE_PATH` to its location.

5. To preview the complete site locally, generate the static tree and start
   Vercel's local router:

   ```powershell
   python scripts\prepare_vercel.py
   npx vercel dev --local
   ```

   Open `http://localhost:3000/`, `/admin`, or `/api/health`. For API-only
   development, run Flask directly with
   `flask --app api.index:app run --host 127.0.0.1 --port 5000`; Flask does not
   serve the frontend.

The database migrations seed the default categories, book, and author profile.
If you are not importing an existing admin account, create one with:

```powershell
python scripts\manage_admin.py --username "your-username"
```

The command prompts for a password without echoing it. Use `--reset-password`
to reset an existing account and revoke its sessions. Alternatively, set
`ADMIN_PASSWORD` temporarily in the process environment; remove it afterward.

To restore the site's seeded content while keeping administrators, messages,
sessions, and tags:

```powershell
python scripts\reset_content.py
```

The command requires typing `RESET`; `--yes` skips that confirmation for
deliberate automation. It also removes the associated image objects from
Supabase Storage. Take a Supabase backup before using it.

## Tests

```powershell
python -m pytest -q
```

The route tests use a mocked Supabase client and do not require a live project.
The SQLite importer can be checked without credentials using `--dry-run`.
Live schema, Storage, and migration verification requires a dedicated Supabase
test project; do not point integration tests or imports at production data
without a backup and explicit approval.

An opt-in integration test exercises the seeded categories API and private
Storage bucket against a **local** Supabase instance only:

```powershell
supabase start
supabase db reset
$env:RUN_SUPABASE_INTEGRATION = "1"
$env:SUPABASE_TEST_URL = "http://127.0.0.1:54321"
$env:SUPABASE_TEST_SERVICE_ROLE_KEY = "<local service-role key>"
python -m pytest -m integration -q
```

The test rejects non-loopback URLs to avoid accidentally mutating a hosted
project. It removes its uniquely named test object after verifying download.

## Environment variables

Set server-only values in local `.env` or the Vercel project settings. Never put
`SUPABASE_SERVICE_ROLE_KEY` in frontend files or client-visible configuration.

| Variable | Required | Purpose |
|---|---:|---|
| `SUPABASE_URL` | Yes | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Server-only key used by Flask and import/admin scripts |
| `SUPABASE_ANON_KEY` | No | Public Supabase key; currently not used by the Flask app |
| `SUPABASE_STORAGE_BUCKET` | No | Private image bucket; defaults to `site-images` |
| `IP_HASH_SECRET` | Yes | HMAC key for privacy-preserving IP fingerprints and migrate-token fallback |
| `MIGRATE_TOKEN` | Recommended | Separate token for the compatibility `/api/migrate` route |
| `CRON_SECRET` | Yes in Vercel | Protects `/api/cron/cleanup-sessions`; Vercel Cron sends it as a bearer token |
| `ALLOWED_ORIGINS` | No | Comma-separated additional browser origins; same-origin works when empty |
| `COOKIE_SECURE` | No | Secure cookie flag; defaults on in production |
| `SESSION_COOKIE_NAME` | No | Defaults to `dhira_sid` |
| `SESSION_TTL_DAYS` | No | Defaults to 7 |
| `MAX_UPLOAD_MB` | No | Image upload limit; defaults to 8 |
| `FLASK_ENV` | No | Use `development` locally; Vercel sets production mode automatically |
| `TRUST_PROXY` | No | Trusted proxy hop count; defaults to 1 for Vercel |
| `SOURCE_SQLITE_PATH` | Import only | Source database path; defaults to `backend/data/dhira.sqlite` |
| `ADMIN_USERNAME` | Admin script only | Optional username for `scripts/manage_admin.py` |
| `ADMIN_PASSWORD` | Admin script only | Optional temporary password; prefer the hidden prompt |
| `RUN_SUPABASE_INTEGRATION` | Integration tests only | Set to `1` to opt in to local Supabase integration tests |
| `SUPABASE_TEST_URL` | Integration tests only | Must point to local Supabase (`127.0.0.1`, `localhost`, or `::1`) |
| `SUPABASE_TEST_SERVICE_ROLE_KEY` | Integration tests only | Local Supabase service-role key; never use a production key |

`.env.example` contains placeholders only. Use separate random values for
`IP_HASH_SECRET`, `MIGRATE_TOKEN`, and `CRON_SECRET`.

## Vercel deployment

1. Apply Supabase migrations and import the SQLite data before switching traffic.
2. Import the repository into Vercel with the repository root as the project
   root and the **Other** framework preset. The build command copies
   `frontend/` byte-for-byte into `public/`; Vercel serves those files as static
   assets. `/api/*` rewrites to the Flask function in `api/index.py`.
3. Add the required server-side variables from the table above in the Vercel
   dashboard for each deployment environment. Leave `ALLOWED_ORIGINS` empty
   unless the browser is intentionally hosted on another origin.
4. Deploy. The daily Vercel Cron invokes
   `/api/cron/cleanup-sessions`; set `CRON_SECRET` so the endpoint can verify
   the scheduled request.

`vercel.json` configures the Python function, static build output, routes,
static cache headers, and daily cleanup at 00:00 UTC. The service-role key
must only be configured as a Vercel server environment variable and must never
be copied to `public/`.

## Data migration and operations

Apply the SQL files in `supabase/migrations/` in order with Supabase CLI. The
data importer requires the schema and private `site-images` bucket to exist
first. It migrates admins, sessions, content, message records, and image
metadata/bytes; verify its dry-run row counts before execution. The importer
does not delete source records.

The legacy Node backend source, its obsolete smoke tests, and deployment
manifests have been removed from the working tree; the original snapshot
remains available in the `legacy-backend-snapshot` git tag. Keep the local
SQLite source database and backups until the Supabase data migration is
verified.

## Security and storage

- Admin sessions keep the `dhira_sid` cookie and store only token hashes in
  Postgres. CSRF uses the existing double-submit cookie/header contract.
- Password hashes remain compatible with Node's stored scrypt format.
- Rate-limit counters are persisted and updated atomically in Postgres.
- Images are validated by file signature and stored in private Supabase
  Storage; `/api/images/:id` preserves the existing API URL and ETag behavior.
- Database tables use RLS; the server uses the service-role key and the
  frontend does not receive it.

## Migration verification status

Flask route tests pass locally, but a live Supabase project and Vercel
deployment have not yet been available for integration or end-to-end
verification. Production parity remains unverified until those checks are run.
