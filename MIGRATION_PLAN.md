# Flask and Supabase migration plan

This plan follows the audited baseline in [MIGRATION_AUDIT.md](./MIGRATION_AUDIT.md). The frontend is a frozen compatibility surface: preserve every existing file and browser behavior unless an API compatibility test proves a request detail must change.

The legacy source paths in this mapping are historical: the Node backend was
removed from the working tree after migration, and remains available in the
`legacy-backend-snapshot` tag. The local SQLite source data and importer are
retained until Supabase data migration is verified.

## Target layout

```text
api/
  index.py                    # Vercel Python function; exports Flask WSGI app
app/
  __init__.py                 # create_app(), config, error handlers, common middleware
  extensions.py               # lazy, process-scoped Supabase client
  blueprints/
    health.py                 # /api/health, /api/csrf and migration-status compatibility
    auth.py                   # login, logout, me, password
    public.py                 # public posts, categories, tags, books, author, contact, images
    admin/
      __init__.py             # admin blueprint registration, stats, and session guard
      posts.py
      categories.py            # categories and tags administration
      content.py              # books and author profile
      messages.py
      uploads.py               # multipart uploads and image deletion
  services/
    auth.py                   # scrypt verification, sessions, lockout
    content.py                # common serializers, slugs, tags, reading-time, image references
    defaults.py               # idempotent default categories, book, and author profile
    storage.py                # Supabase Storage operations
    db.py                     # Supabase table operations, search, pagination, image pruning
  schemas.py                  # equivalent request validation
  security.py                 # CSRF, cookies, durable rate limits, CORS/security policy
scripts/
  manage_admin.py              # safely create or reset an admin
  reset_content.py             # restore default content while retaining accounts/messages
  prepare_vercel.py            # copy unchanged frontend into generated public/
supabase/
  migrations/
    0001_schema.sql
    0002_seed_defaults.sql
scripts/
  migrate_data.py              # one-time SQLite-to-Supabase transfer
tests/
  conftest.py
  test_*.py                    # Flask client and mocked Supabase route tests
frontend/                      # unchanged static site
public/                        # generated from frontend/ during Vercel build
requirements.txt
vercel.json
.env.example
README.md
MIGRATION_AUDIT.md
MIGRATION_PLAN.md
PERFORMANCE_REPORT.md
```

`api/index.py` exposes the Flask WSGI app for the Vercel Python runtime. The build copies `frontend/` unchanged into generated `public/`; Vercel rewrites `/api/*` to the function and serves other paths as static files. Flask does not serve frontend files. Local development uses Flask's development server with the same API routes.

The original Node Vercel handler was moved out of the root `api/` directory
during migration because Vercel rejects `api/index.js` and `api/index.py` as
conflicting entrypoints. Legacy implementation history is preserved by the
snapshot tag; the active Vercel entrypoint is `api/index.py`.

## Route/module mapping

| Existing source/route group | Flask equivalent |
|---|---|
| `backend/app.js` global middleware and `/api/health`, `/api/csrf` | `app/__init__.py`, `app/security.py`, `app/blueprints/health.py` |
| `api/index.js` bootstrap and `GET /api/migrate` | `api/index.py` factory entrypoint; compatibility handler checks schema/seed readiness. SQL DDL is deployed using Supabase migrations rather than run from a request. Preserve the token gate and response envelope; `unlock=1` becomes an informational no-op because Knex locks no longer exist. |
| `backend/routes/auth.js` | `app/blueprints/auth.py` + `services/auth.py`; maintain existing cookies and scrypt hash format so current admin hashes remain usable. |
| `backend/routes/public.js` | `app/blueprints/public.py`; keep all public paths and JSON shapes. |
| `backend/routes/admin/index.js` | `app/blueprints/admin/__init__.py`; dashboard stats and the admin guard are implemented on the root admin blueprint. |
| `backend/routes/admin/posts.js` | `app/blueprints/admin/posts.py` |
| `backend/routes/admin/categories.js` | `app/blueprints/admin/categories.py` |
| `backend/routes/admin/content.js` | `app/blueprints/admin/content.py` |
| `backend/routes/admin/messages.js` | `app/blueprints/admin/messages.py` |
| `backend/routes/admin/uploads.js`, `backend/lib/images.js`, `backend/lib/prune.js` | `app/blueprints/admin/uploads.py`, `app/services/storage.py`; image bytes move to the `site-images` Supabase Storage bucket, with metadata/IDs in Postgres. `GET /api/images/:id` keeps serving bytes from its existing URL and preserves MIME, ETag, and cache semantics. |
| `backend/lib/schemas.js`, `validate.js`, `serialize.js`, `content.js`, `text.js`, `slug.js`, `dates.js`, `errors.js` | `app/schemas.py`, `app/services/content.py`, and centralized handlers in `app/__init__.py`; preserve normalization, validation messages/fields, serialization and pagination shapes. |
| `backend/lib/session.js`, `csrf.js`, `ip.js`, `password.js`; middleware auth/requireAdmin | `app/security.py`, `app/services/auth.py`; preserve DB-backed sessions, cookie names/options, double-submit CSRF and existing scrypt hashes. The unmounted legacy JWT module is not used as the session mechanism. |
| `backend/lib/bootstrap.js` | `supabase/migrations/0002_seed_defaults.sql` and an idempotent Python seed check for the migration-status compatibility endpoint. |
| `backend/scripts/createAdmin.js`, `resetdb.js`, `scripts/backup.js` | `scripts/manage_admin.py` provides hidden-prompt create/reset behavior; `scripts/reset_content.py` restores default content while retaining admins, messages, sessions, and tags. Supabase database backups are managed by Supabase. No reset endpoint is added to the public API. |

No frontend API URL or frontend source edit is planned: same-origin `/api` remains valid. Keep the existing HTML aliases, query strings, static file paths, redirect behavior, animation code, and storage usage unchanged.

## Supabase schema mapping

`0001_schema.sql` will recreate the audited domain schema and behavior, using integer identities and corresponding Postgres scalar types. Keep all existing IDs during data import. The map is:

| Existing table | Supabase table / compatibility decisions |
|---|---|
| `admins` | `public.admins`; retain username unique constraint, password hash, failed-attempt lock state and login timestamps. |
| `sessions` | `public.sessions`; retain unique hashed token, admin FK cascade, expiry and request fingerprints. Never store raw cookie tokens. |
| `images` | `public.images`; retain integer ID, filename, content type, size, checksum and timestamps; replace the BLOB with a unique Storage object path in a private `site-images` bucket. API proxy continues to return bytes only to clients requesting `/api/images/:id`. |
| `categories` | `public.categories`; preserve unique slug and ordering. |
| `posts` | `public.posts`; preserve all audited columns/checks/FKs, unique slug, published/status indexes and image/category deletion behavior. |
| `tags` | `public.tags`; preserve unique slug. |
| `post_tags` | `public.post_tags`; composite primary key and cascading post/tag relations. |
| `books` | `public.books`; preserve allowed status values, optional cover FK and listing indexes. |
| `author_profile` | `public.author_profile`; preserve singleton ID 1, image FK, social-links JSON-compatible shape. |
| `messages` | `public.messages`; preserve category check, read timestamps, IP hash, and inbox/date indexes. |
| New durable rate-limit state | `public.rate_limit_buckets` or equivalent atomic RPC-backed bucket table; avoids per-instance counters that fail under serverless scaling. Keep only keyed hashes, scope/window counters, and expiry; add cleanup/indexes. |
| Knex migration metadata | Not ported as application schema. Supabase CLI migration history replaces `knex_migrations` and `knex_migrations_lock`. |
| Legacy `book_info`, `book_updates` | Not recreated as active tables: the current migration already moved the singleton book into `books` and dropped the legacy timeline. The importer will detect and report these legacy tables if found in a source DB, retaining legacy singleton book data only when it has not already been migrated; timeline data is not present in the current schema and its historical API is no longer active. |

The migration will enable RLS on exposed application tables and define no public/anon write access. Only the Flask server uses `SUPABASE_SERVICE_ROLE_KEY`; the key is never included in static assets or browser responses. Since requests are authorized in Flask and PostgREST access is server-side, policies will deny `anon`/`authenticated` access unless a specific public read is deliberately required. Private image objects are also served through the API. SQL seeds will be idempotent for the two default categories, starter book, and author profile. Existing admins and content are imported separately, not replaced by seeds.

## Serverless behavior replacements

- **SQLite DB files and images:** SQLite is a source/migration-only format; production data lives in Postgres. Image payloads go into Supabase Storage, not `/tmp` or another function filesystem. Database metadata preserves image IDs and the API URL contract.
- **Sessions and CSRF:** keep durable DB sessions and the `dhira_sid`/`dhira_csrf` cookie contract; do not rely on process memory or JWT-only behavior.
- **Rate limiting:** replace Express process-local counters with atomic Postgres-backed buckets/RPC calls. Keep existing limits and durable contact duplicate/hourly rules. A cleanup SQL operation/cron expires buckets.
- **Hourly session cleanup:** use a protected Vercel Cron route (or Supabase scheduled invocation where project plan requires it) to remove expired sessions and limit buckets. Session validity still checks `expires_at` on every request.
- **Uploads:** Supabase Storage replaces DB BLOB/local storage while existing upload and image-read API paths stay stable.
- **Migrations:** apply versioned SQL with Supabase CLI before deployment. `/api/migrate` remains a token-protected compatibility/diagnostic route; it checks schema readiness and reports applied/pending deployment status without executing DDL in a serverless request. Stale Knex-lock recovery has no Postgres equivalent.
- **Frontend static hosting:** Vercel serves existing `frontend/` files directly; only `/api/*` invokes Python. Static paths and `/`/`/admin` mappings preserve current behavior.
- **No WebSocket/SSE, email, or long-running content job exists in the audited app**, so no replacement service is needed. Contact handling remains synchronous DB persistence only.

## Compatibility, validation, and performance decisions

- Keep all API path/method/query/body/response/status contracts from the audit. Preserve existing status and field-error semantics even when the new implementation uses different internal libraries.
- Use a lazy, process-scoped Supabase client. Avoid database/storage connections or setup work at module import time beyond constructing the Flask app.
- Preserve access to pre-existing admin accounts by implementing verification of the stored Node `scrypt$N$r$p$salt$hash` format. New admin hashes use the same compatible encoding.
- Validate uploaded image magic bytes and enforce the existing configured 8 MiB limit before uploading. Keep the actual frontend and animation files untouched.
- Keep B-tree indexes for audited lookup/order/filter operations. Avoid broad content table fetches and fetch tags/images only for IDs needed in a response.
- Performance measurement must compare the old app and new app using the same representative local data and requests. Do not remove assets, code, animations, or interactions based only on filename/size; report verified dead-code/assets before any removal. Compression/cache additions must preserve HTML and asset behavior.
- Known setup-dependent operations (creating the Supabase project, bucket/policies, Vercel environment configuration, and applying SQL migrations) will be documented explicitly; no secret values are committed.

## Verification gates

1. Audit contract list is the acceptance source; keep its checklist unchecked until each item has implementation and evidence.
2. Port the existing sequential smoke suite into pytest with isolated fixtures and mocked Supabase calls. Cover every Flask route, validation error, auth/CSRF failure, status and edge case; include upload magic-byte/size/ETag cases.
3. Keep Supabase integration tests opt-in with a dedicated test project/local Supabase and never point them at production data.
4. Run pytest, frontend checks if discovered, Flask local smoke checks, static route checks and available Vercel build/dev checks. Do not run the old mutating smoke suite against the user's live SQLite snapshot.
5. Before production cutover, compare route coverage and response behavior,
   record checklist evidence, verify frontend files are unchanged, and retain
   the legacy snapshot tag for rollback/reference.
