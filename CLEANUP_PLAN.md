# Repository cleanup inventory and plan

Inventory captured on 2026-11-30 on branch `migrate-to-flask-supabase`.
The inventory was prepared before cleanup; following the user's subsequent
instruction to implement, the tracked legacy backend and Node/Render manifests
were removed in commits `72c6d2e` and `59dfac9`. The
`legacy-backend-snapshot` tag remains. Git's `.git/` object database and
metadata are excluded from the inventory; do not alter git history or the
snapshot tag.

Tracked source/configuration files are listed individually. Ignored local
environment and generated directories are listed as directory items rather
than expanding their thousands of disposable package/interpreter files.

## KEEP

| Path | Reason |
|---|---|
| `CLEANUP_PLAN.md` | This inventory and cleanup-decision record. |
| `.env.example` | Placeholder-only configuration for the Flask/Supabase service. |
| `.gitignore` | Required project ignore rules, updated for Python, Vercel, dependencies, and build output. |
| `.python-version` | Pins the Python runtime used by the deployment. |
| `.vercelignore` | Vercel upload-exclusion config; retains exclusions for local data, secrets, and generated dependencies. |
| `MIGRATION_AUDIT.md` | Required record of routes, data, integrations, tests, and parity status. |
| `MIGRATION_PLAN.md` | Required architecture and migration mapping. |
| `PERFORMANCE_REPORT.md` | Required static-size and performance status report. |
| `README.md` | Setup, environment, test, migration, and deployment instructions. |
| `pytest.ini` | Python test configuration. |
| `requirements.txt` | Pinned runtime dependencies used by Flask and its Supabase client. |
| `requirements-dev.txt` | Adds pytest for the Python test suite. |
| `vercel.json` | Python function, static output, rewrites, headers, and cron deployment config. |
| `api/index.py` | Flask serverless function entrypoint. |
| `app/__init__.py` | Flask application factory, CORS, error handlers, and blueprint registration. |
| `app/exceptions.py` | Shared Flask/API exceptions. |
| `app/extensions.py` | Lazy Supabase client access. |
| `app/http.py` | Shared request-body and path parsing helpers. |
| `app/schemas.py` | Request validation and normalization. |
| `app/security.py` | CSRF, session, origin, and rate-limit security behavior. |
| `app/blueprints/auth.py` | Flask authentication routes. |
| `app/blueprints/public.py` | Public API routes. |
| `app/blueprints/health.py` | Health, migration-readiness, CSRF, and scheduled cleanup routes. |
| `app/blueprints/admin/__init__.py` | Admin blueprint setup and shared admin protection. |
| `app/blueprints/admin/categories.py` | Admin category and tag routes. |
| `app/blueprints/admin/content.py` | Admin book and author routes. |
| `app/blueprints/admin/messages.py` | Admin inbox routes. |
| `app/blueprints/admin/posts.py` | Admin post routes. |
| `app/blueprints/admin/uploads.py` | Admin image upload routes. |
| `app/services/auth.py` | Password hash compatibility and database-backed authentication. |
| `app/services/content.py` | Content serialization and pagination helpers. |
| `app/services/db.py` | Supabase database helpers and shared query operations. |
| `app/services/defaults.py` | Idempotent default-content initialization. |
| `app/services/public_helpers.py` | Shared public content query helpers. |
| `app/services/storage.py` | Supabase Storage operations. |
| `frontend/404.html` | Frontend not-found page. |
| `frontend/about.html` | Frontend page. |
| `frontend/admin.css` | Admin frontend styling. |
| `frontend/admin.html` | Admin frontend page. |
| `frontend/app.css` | Frontend styling. |
| `frontend/book.html` | Frontend page. |
| `frontend/config.js` | Frontend configuration referenced by browser code. |
| `frontend/contact.html` | Frontend page. |
| `frontend/index.html` | Frontend homepage. |
| `frontend/intro.html` | Frontend page. |
| `frontend/js/admin.js` | Admin browser behavior. |
| `frontend/js/dhira.js` | Public browser behavior. |
| `frontend/logo.png` | Frontend image asset. |
| `frontend/personal.html` | Frontend page. |
| `frontend/post.html` | Frontend page. |
| `frontend/profile.jpg` | Frontend image asset. |
| `frontend/style.css` | Frontend styling and animations. |
| `frontend/thoughts.html` | Frontend page. |
| `frontend/wits.html` | Frontend page. |
| `frontend/writing.html` | Frontend page. |
| `scripts/manage_admin.py` | Flask/Supabase admin create/reset utility. |
| `scripts/migrate_data.py` | Required SQLite-to-Supabase data importer; retain until migration is verified. |
| `scripts/prepare_vercel.py` | Copies the canonical frontend into Vercel's static output directory. |
| `scripts/reset_content.py` | Supabase content reset utility. |
| `supabase/migrations/0001_schema.sql` | Supabase Postgres schema, indexes, policies, and server-side RPCs. |
| `supabase/migrations/0002_seed_defaults.sql` | Supabase default content seed migration. |
| `tests/conftest.py` | Shared Flask tests and mocked Supabase fixtures. |
| `tests/test_routes.py` | Flask API behavior and validation tests. |
| `tests/test_supabase_integration.py` | Opt-in Supabase integration tests. |

The frontend has no tracked `package.json`, lockfile, or build-tool config; its
HTML, CSS, JS, and image files are served as static assets without npm.

## DELETE (removed from the working tree)

| Path | Reason |
|---|---|
| `package.json` | Root Node/Express runtime dependencies; Vercel now builds and serves the Flask/static site. |
| `package-lock.json` | Lockfile for the obsolete root Node dependency set. |
| `render.yaml` | Render deployment definition for the replaced Node/SQLite service. |
| `backend/` legacy runtime files | Node/Express/Knex service code, old migrations/routes/middleware, and relocated Node Vercel handler; superseded by Flask and Supabase. Keep local data and secrets listed under UNSURE. |
| `backend/.env.example` | Placeholder configuration template for the replaced Node backend. |
| `backend/app.js` | Express app and middleware, replaced by Flask. |
| `backend/config.js` | Legacy Node backend configuration. |
| `backend/db.js` | Knex/SQLite/Postgres connection setup, replaced by Supabase client code. |
| `backend/knexfile.js` | Knex database configuration. |
| `backend/lib/bootstrap.js` | Legacy Node bootstrap, replaced by SQL migrations and Flask defaults. |
| `backend/lib/content.js` | Legacy Node content helpers. |
| `backend/lib/csrf.js` | Legacy Node CSRF middleware, replaced by `app/security.py`. |
| `backend/lib/dates.js` | Legacy Node date helpers. |
| `backend/lib/errors.js` | Legacy Node error handling. |
| `backend/lib/images.js` | Legacy Node image/database handling, replaced by Supabase Storage. |
| `backend/lib/ip.js` | Legacy Node IP helpers. |
| `backend/lib/password.js` | Legacy Node password implementation; compatible behavior is in Flask. |
| `backend/lib/prune.js` | Legacy Node image cleanup logic. |
| `backend/lib/schemas.js` | Legacy Zod validation, replaced by Flask validation. |
| `backend/lib/serialize.js` | Legacy Node response serialization. |
| `backend/lib/session.js` | Legacy Node session implementation, replaced by Flask/Supabase. |
| `backend/lib/slug.js` | Legacy Node slug helpers. |
| `backend/lib/text.js` | Legacy Node text/query helpers. |
| `backend/lib/validate.js` | Legacy Node validation middleware. |
| `backend/middleware/auth.js` | Legacy Node auth middleware; not part of the Flask runtime. |
| `backend/middleware/rateLimit.js` | Legacy Node rate limiting, replaced by database-backed Flask/Supabase logic. |
| `backend/middleware/requireAdmin.js` | Legacy Node admin guard. |
| `backend/migrations/20261123000001_init.js` | Knex migration for the replaced database layer; schema now lives in `supabase/migrations/`. |
| `backend/migrations/20261124000001_books_and_post_footer.js` | Knex migration for the replaced database layer. |
| `backend/package-lock.json` | Lockfile for obsolete backend Node dependencies. |
| `backend/package.json` | Legacy Express, Knex, SQLite, and Node script manifest. |
| `backend/resetdb.js` | Legacy SQLite/Knex database reset utility. |
| `backend/routes/admin/categories.js` | Legacy Express admin routes. |
| `backend/routes/admin/content.js` | Legacy Express admin routes. |
| `backend/routes/admin/index.js` | Legacy Express admin routes. |
| `backend/routes/admin/messages.js` | Legacy Express admin routes. |
| `backend/routes/admin/posts.js` | Legacy Express admin routes. |
| `backend/routes/admin/uploads.js` | Legacy Express admin routes. |
| `backend/routes/auth.js` | Legacy Express auth routes. |
| `backend/routes/public.js` | Legacy Express public API routes. |
| `backend/scripts/backup.js` | Legacy SQLite/Node backup script; Supabase-managed backups replace it. |
| `backend/scripts/createAdmin.js` | Legacy Node admin utility, replaced by `scripts/manage_admin.py`. |
| `backend/server.js` | Legacy Node server entrypoint. |
| `backend/start.bat` | Legacy Node development launcher. |
| `backend/vercel-entry.js` | Relocated legacy Node Vercel handler; Flask now owns the Vercel API entrypoint. |
| `api-legacy/` | Empty untracked directory; no code or referenced files found. |
| `.pytest_cache/` | Regenerable pytest cache, not project source. |
| `.vercel/` | Local Vercel CLI state/cache, not deployment source. |
| `.venv/` | Local Python virtual environment (864 files; 12,102,635 bytes), recreatable from requirements. |
| `.venv-win/` | Local Python virtual environment (2,874 files; 45,278,851 bytes), removed after final validation. |
| `node_modules/` | Local Node dependency install (2,885 files; 10,221,185 bytes) for obsolete Node manifests. |
| `backend/node_modules/` | Local legacy Node dependency install (4,335 files; 22,909,188 bytes); not used by Flask or the static frontend. |
| `backend/models/` | Empty untracked legacy directory; no model files found. |

No Java, Maven, Gradle, Docker, Procfile, or tracked `.jar` files were found.

## UNSURE (do not delete without confirmation)

| Path | Reason |
|---|---|
| `backups/dhira-2026-11-23T18-23-16-802Z.sqlite` | Contains the legacy SQLite data and may be the only source for `scripts/migrate_data.py`; retain until the Supabase data migration is verified and the owner confirms this backup is no longer needed. |
| `backend/data/dhira.sqlite` and SQLite `-shm`/`-wal` sidecars | Local source database used by the importer default path; retain until the Supabase data migration is verified. |
| `backend/.env` | Local-only environment file (271 bytes); contents were not read because it may contain secrets or database credentials. Do not remove or expose without confirmation. |
| `vercel.env` | Local-only environment file (708 bytes); contents were not read because it may contain secrets or deployment credentials. The owner must decide whether to retain or securely remove it. |
| `backend/api-test.js` | Old live API suite has overlapping pytest coverage, but exact case-by-case equivalence has not been proven. |
| `backend/run-tests.js` | Launcher for the old live API suite; retain with that suite until the equivalence decision is made. |

## Reference and cleanup notes

- The working tree includes ignored local environments, legacy Node packages,
  databases, and caches. Approximate current non-`.git` file size is
  92,084,096 bytes (11,111 files), including those local-only directories.
- After cleanup, the working tree contains 72 files totaling 974,563 bytes,
  excluding `.git/`. This is a reduction of 91,109,533 bytes (about 98.9%).
  The remaining footprint includes the source SQLite database and backup,
  plus the two local environment files in UNSURE.
- The README and migration/performance documents now identify the Node
  implementation as historical source preserved in the snapshot tag. The
  importer and default SQLite path remain documented because local source data
  is retained.
- Root/backend package manifests and legacy implementation files are removed.
  The frontend has no npm dependency manifest, so no Node dependencies remain
  necessary for the frontend.
- After local artifact cleanup: run pytest, regenerate and
  hash-compare the static frontend, validate Vercel JSON, compile Python,
  check dependencies, search for dangling references, and report resulting
  repository size. Keep each logical removal in its own commit; never alter
  the tag or rewrite history.
