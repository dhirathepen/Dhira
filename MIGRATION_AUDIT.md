# Migration audit

Phase 1 inventory of the original repository, performed before backend or frontend implementation changes. The active branch for this migration is `migrate-to-flask-supabase`.

**Post-migration note (2026-11-30):** This document preserves the original
Node/Express system audit as the migration baseline. Flask, Supabase, and Vercel
are now the active stack. Legacy implementation files and Node package
manifests have been removed from the working tree; the original snapshot is
preserved by the `legacy-backend-snapshot` tag. The importer and local SQLite
source data remain until the Supabase migration is verified.

## Current system

- **Frontend:** static HTML, CSS, and vanilla JavaScript under `frontend/`. It currently remains same-origin with the API; `frontend/config.js` sets `API_BASE` to `/api`.
- **Audited baseline backend:** Node.js 20+ / Express 4 in `backend/`, with a Vercel entry point at `api/index.js`. The Express app served both API and frontend files.
- **Audited baseline database:** SQLite by default (`backend/data/dhira.sqlite`); Knex could also use Postgres when `DATABASE_URL` was supplied. The original schema migrations were in `backend/migrations/`.
- **Audited baseline deployment:** the original Vercel config sent every path to the Node API function; `render.yaml` separately described a Node service with persistent SQLite storage.
- **No implementation files have been changed in this audit phase.** The current local SQLite snapshot was inspected read-only.

## API route inventory

Unless noted, successful JSON endpoints return `200`. The application-wide pipeline applies to `/api/*`, including routes that do not require authentication:

- JSON and URL-encoded bodies are parsed with a 1 MiB limit.
- `dhira_csrf` is issued/refreshed as a readable, `SameSite=Lax` cookie; `X-CSRF-Token` is returned. Safe methods (`GET`, `HEAD`, `OPTIONS`) do not require the token. Other methods require a valid matching cookie/header and an allowed request origin.
- A valid `dhira_sid` cookie is looked up against a SHA-256 token hash in `sessions`.
- API responses are `Cache-Control: no-store`, except immutable image responses.
- Admin routes require a live admin session; mutations also require CSRF.
- Request validation errors return `400` JSON `{ "error": "...", "fields": { "<field>": "..." } }` (the `fields` member is omitted if none exists). Not-found errors return `404` JSON `{ "error": "..." }`. Unhandled errors return `500` JSON `{ "error": "Something went wrong on the server." }`.

### Health, CSRF, migration control

| Method and path | Request | Success response | Other statuses / behavior |
|---|---|---|---|
| `GET /api/health` | None | `200` `{ status: "ok", time: "<ISO timestamp>" }` | Vercel bootstrap/database failure can produce `503` `{ error, code }`. |
| `GET /api/csrf` | None | `200` `{ csrfToken: "<token>" }`; also sets `dhira_csrf` and `X-CSRF-Token`. | API pipeline applies. |
| `GET /api/migrate?token=...&unlock=1` | Query: required one-shot token; optional `unlock=1`. This is intercepted by `api/index.js`, not Express. | `200` JSON including `{ ok: true, batch, applied, pending }`, and `seeded: true` or `seedError`. | Wrong token: `404` `{ error: "Not found." }`. Migration/database failure: `500` with `{ ok: false, error, code }`. Optional unlock attempts to clear a stale Knex migration lock and reports `unlocked`. No CSRF/session middleware is applied. |

### Authentication

| Method and path | Auth | Request | Success response | Other statuses |
|---|---|---|---|---|
| `POST /api/auth/login` | Public; CSRF; auth rate limit | JSON `{ username, password }`. Username is normalized to lowercase. | `200` `{ admin: { id, username } }`; sets HttpOnly `dhira_sid`. | `400` validation; `401` generic invalid credentials; `429` rate limit or account lockout. Five bad passwords lock the account for 15 minutes. |
| `POST /api/auth/logout` | Public; CSRF | Empty/ignored body | `200` `{ message: "Signed out." }`; revokes current session if present and clears cookie. | General CSRF/body/error statuses. |
| `GET /api/auth/me` | Admin | None | `200` `{ admin: { id, username, last_login_at } }`. | `401` `{ error: "Please sign in to continue." }`. |
| `POST /api/auth/password` | Admin; CSRF | JSON `{ current_password, new_password }`; new password is 10–200 characters. | `200` `{ message: "Password updated. Other sessions have been signed out." }`; other sessions revoked, current one retained. | `400` validation/current-password/reused-password errors with field errors; `401` if admin row is missing. |

Password hashes use Node `crypto.scrypt` with stored format `scrypt$N$r$p$salt$hash`; login uses a dummy hash check for unknown users. There is also a separate, apparently unused JWT middleware module (`backend/middleware/auth.js`); it is not mounted by the application and its `jsonwebtoken` dependency is not declared in the manifest. Actual routes use database-backed cookie sessions.

### Public content and contact

| Method and path | Request parameters/body | Success response | Other statuses / notes |
|---|---|---|---|
| `GET /api/posts` | Query: `page`, `per_page` (default 9, max 50), `category`, `type` (`poem`/`article`), `featured` (`true`/`1`), `tag`, `q` (max 200 chars). | `200` `{ items: [post summary], pagination: { page, per_page, total, total_pages, has_prev, has_next } }`. Published posts only; summary omits `content`. | Invalid/absent pagination values fall back to defaults. |
| `GET /api/posts/:slug` | Path slug, 1–100 lowercase alphanumeric/hyphen characters. | `200` `{ post: full post, newer: { slug, title } or null, older: { slug, title } or null }`. | `404` for invalid/missing/unpublished slug. |
| `GET /api/categories` | None | `200` `{ items: [{ id, name, slug, description, sort_order, post_count }] }`. | — |
| `GET /api/tags` | None | `200` `{ items: [{ id, name, slug, post_count }] }`; only tags with published posts. | — |
| `GET /api/books` | Query: `page`, `per_page` (default 12, max 50), optional `status`, `q` (max 200 chars). | `200` `{ items: [book], pagination }`. | — |
| `GET /api/books/:id` | Positive integer path ID. | `200` `{ book }`. | `404` for invalid/missing ID. |
| `GET /api/author` | None | `200` `{ author }` (or `author: null` if no profile row). | — |
| `POST /api/contact` | Public; CSRF; contact rate limits. JSON `{ name, email, subject, message, category?, website? }`. `website` is a honeypot; category defaults to `general`. | `201` `{ message: "<thank-you text>" }`. Duplicate same-IP-hash/subject/message within 10 minutes returns `201` with an “already reached me” message without inserting a duplicate. | `400` validation/honeypot; `429` request rate limit or durable 5/hour IP-hash limit. |
| `GET /api/images/:id` | Positive integer path ID; optional `If-None-Match`. | `200` image bytes with stored MIME type, immutable one-year cache, ETag, safe inline filename, `nosniff`. | `304` matching ETag; `404` invalid/missing image. |

Serialized post fields: `id`, `slug`, `title`, `subtitle`, `excerpt`, `footer_note`, `type`, `status`, `featured`, `published_on`, `category` (`{ id, name, slug }` or null), `tags` (`[{ id, name, slug }]`), `cover` (`{ id, url }` or null), `reading_minutes`, `created_at`, `updated_at`; full detail additionally includes `content`.

Serialized book fields: `id`, `title`, `subtitle`, `introduction`, `synopsis`, `progress_percent`, `progress_note`, `status`, `release_date`, `cover`, `created_at`, `updated_at`.

Serialized author fields: `id`, `name`, `pen_name`, `tagline`, `introduction`, `biography`, `writing_interests`, `personal_description`, `profile_image`, `public_email`, `location`, `social_links`, `updated_at`.

### Admin dashboard and content

All `/api/admin/*` routes below require a valid admin cookie; non-safe methods also require CSRF. Unauthenticated response: `401` `{ error: "Please sign in to continue." }`.

| Method and path | Request parameters/body | Success response | Other statuses |
|---|---|---|---|
| `GET /api/admin/stats` | None | `200` `{ stats: { published_posts, draft_posts, published_poems, published_articles, books_total, messages_total, messages_unread }, recent_posts: [up to 5], recent_messages: [up to 5] }`. | — |
| `GET /api/admin/posts` | Query: `page`, `per_page` (default 20, max 100), `status` (`draft`/`published`), `category`, `type` (`poem`/`article`), `q` (max 200). | `200` `{ items: [post summary including status], pagination }`. | — |
| `GET /api/admin/posts/:id` | Positive integer ID. | `200` `{ post: full post }`. | `404` invalid/missing ID. |
| `POST /api/admin/posts` | JSON fields: `title`, `subtitle?`, `content`, `footer_note?`, `excerpt?`, `category_id?`, `type?`, `status?`, `featured?`, `cover_image_id?`, `published_on?`, `tags?`, `slug?`. See validation constraints below. | `201` `{ post: full post }`. | `400` validation, missing category/image; `409` DB constraints. |
| `PUT /api/admin/posts/:id` | Same post JSON as create; full replacement of those form-managed values. | `200` `{ post: full post }`. | `400`, `404`, `409`. |
| `PATCH /api/admin/posts/:id/status` | JSON `{ status: "draft" | "published" }`. | `200` `{ post: { id, slug, status, published_on } }`. | `400` validation; `404`. |
| `DELETE /api/admin/posts/:id` | Positive integer ID. | `200` `{ message: "Post deleted.", id }`; unreferenced cover image is pruned. | `404`. |
| `POST /api/admin/posts/:id/duplicate` | Positive integer ID; request body ignored. | `201` `{ post: full post }`; creates a draft copy with a unique `-copy` slug and copied tags/content. | `404`; `409` constraints. |
| `GET /api/admin/categories` | None | `200` `{ items: [category with post_count and published_count] }`. | — |
| `POST /api/admin/categories` | JSON `{ name, description?, slug? }`. | `201` `{ category }`; generated unique slug and next sort order. | `400`; `409` constraint. |
| `PUT /api/admin/categories/:id` | Positive integer ID; JSON `{ name, description?, slug? }`. | `200` `{ category }`. | `400`, `404`, `409`. |
| `DELETE /api/admin/categories/:id` | Positive integer ID. | `200` `{ message: "Category deleted.", id }`. | `404`; `409` if it still contains posts. |
| `GET /api/admin/categories/tags/all` | None | `200` `{ items: [{ id, name, slug, post_count }] }`; includes all tags. | — |
| `DELETE /api/admin/categories/tags/:tagId` | Positive integer tag ID. | `200` `{ message: "Tag removed.", id }`; junction rows cascade. | `404`. |
| `GET /api/admin/books` | Query: `page`, `per_page` (default 20, max 100), optional `status`, `q` (max 200). | `200` `{ items: [book], pagination }`. | — |
| `GET /api/admin/books/:id` | Positive integer ID. | `200` `{ book }`. | `404`. |
| `POST /api/admin/books` | JSON `{ title, subtitle?, introduction?, synopsis?, progress_percent?, progress_note?, status?, release_date?, cover_image_id? }`. | `201` `{ book }`. | `400` validation/missing image; `409` constraints. |
| `PUT /api/admin/books/:id` | Same book fields as create. | `200` `{ book }`; replaced unreferenced cover is pruned. | `400`, `404`, `409`. |
| `DELETE /api/admin/books/:id` | Positive integer ID. | `200` `{ message: "Book deleted.", id }`; unreferenced cover is pruned. | `404`. |
| `GET /api/admin/author` | None | `200` `{ author }` (or null if absent). | — |
| `PUT /api/admin/author` | JSON `{ name, pen_name?, tagline?, introduction?, biography?, writing_interests?, personal_description?, profile_image_id?, public_email?, location?, social_links? }`. Supported social link keys: `website`, `instagram`, `x`, `facebook`, `goodreads`, `linkedin`, `youtube`, `newsletter`; values must be empty or HTTP(S) URLs. | `200` `{ author }`; replaces profile row ID 1; obsolete unreferenced image is pruned. | `400` validation/missing image; `409` constraints. |
| `GET /api/admin/messages` | Query: `page`, `per_page` (default 20, max 100), `status` (`unread`/`read`), `category`, `q` (max 200). | `200` `{ items: [{ id, name, email, subject, category, is_read, read_at, created_at, preview, message_length }], counts: { total, unread }, pagination }`. | — |
| `GET /api/admin/messages/:id` | Positive integer ID. | `200` `{ message }`; opening unread message marks it read and sets `read_at`. | `404`. |
| `PATCH /api/admin/messages/:id` | JSON `{ is_read }`; accepted truthy encodings are boolean true, `"true"`, `1`, `"1"`; others normalize to false. | `200` `{ message }`; sets/clears `read_at`. | `400`, `404`. |
| `DELETE /api/admin/messages/:id` | Positive integer ID. | `200` `{ message: "Message deleted.", id }`. | `404`. |
| `POST /api/admin/uploads` | Multipart field `image`; one file; accepted PNG/JPEG/WebP/GIF validated by magic bytes; default max 8 MiB. | `201` `{ image: { id, url, mime_type, byte_size, filename } }`. | `400` missing/invalid upload; `413` too large; `429` upload rate limit. |
| `DELETE /api/admin/uploads/:id` | Positive integer image ID. | `200` `{ message: "Image deleted.", id }`. | `404`; `409` if referenced by a post, book, or author profile. |

Post field validation: title 1–300 chars; subtitle max 300; content 1–200,000 chars; footer note max 20,000; excerpt max 500; category/image IDs nullable positive integers; type `poem`/`article`; status `draft`/`published`; dates valid `YYYY-MM-DD`; slug lowercase letters/numbers/hyphens up to 90 chars; tags normalized, de-duplicated, max 12 names of 40 chars. Missing category selects `wits` then the first category by sort order/ID. Empty excerpt is derived from content, reading time is at least one minute, and published posts default to today.

Category name is 1–80 chars; description max 300. Book title 1–200; subtitle 300; introduction 4,000; synopsis 12,000; progress integer 0–100; progress note 120; status one of `drafting`, `editing`, `with_editor`, `cover_design`, `preorder`, `published`; release date valid `YYYY-MM-DD`. Contact name 2–100, email valid/max 200 and lowercased, subject 3–200, message 10–5,000; category one of `general`, `reader`, `book`, `poetry`, `other`.

### Static routes (not API routes)

The Express app serves `/` from `frontend/index.html`, `/admin` from `frontend/admin.html`, and the rest of `frontend/` through static middleware (including `.html` extensions). HTML is `no-cache`; other static files are cached for one hour in production; static files get `X-Content-Type-Options: nosniff`. Unknown API routes return `404` `{ error: "API route not found." }`; unknown non-API paths use `frontend/404.html`, otherwise plain text `Not found.`. The homepage contains an intro animation and browser session-storage behavior; legacy page aliases redirect in browser JS.

## Middleware, security, and request behavior

1. **Proxy handling:** Express trusts the configured proxy hop count/value (default `1`).
2. **Security headers:** Helmet disables `X-Powered-By`; CSP permits same-origin plus inline script/style, Google Fonts styles/font hosts, HTTPS/data/blob images, and configured `connect-src`; denies objects; allows same-origin frames; production adds HSTS and HTTPS upgrade. Referrer policy is `strict-origin-when-cross-origin`; cross-origin embedder policy is off and resource policy is cross-origin.
3. **CORS:** credentials allowed only for origins listed in `ALLOWED_ORIGINS` after trailing-slash normalization. Methods: GET/POST/PUT/PATCH/DELETE/OPTIONS; headers: Content-Type/X-CSRF-Token; exposes X-CSRF-Token; preflight max-age 600 seconds. OPTIONS API requests from other origins still receive 204 but no allow-origin headers.
4. **Parsing/cookies:** Express JSON and URL-encoded parsers max 1 MiB; URL-encoded extended parsing disabled; cookie-parser.
5. **CSRF:** double-submit token generated from 32 random bytes, cookie lifetime 30 days, same-site Lax, origin validation for mutations, timing-safe token comparison.
6. **Session auth:** database session token is 32 random bytes; only SHA-256 hash stored. Cookie is HttpOnly, SameSite=Lax, path `/`, seven-day default TTL; Secure defaults true in production. Invalid/expired cookies are cleared. Password change revokes other sessions; login regenerates session token.
7. **Rate limits:** global API 600 requests/minute; auth 12 per 15 minutes counting unsuccessful requests only; contact 8/hour plus a durable DB limit of 5/hour per IP hash; uploads 80/hour. Express rate-limit counters are in-process memory. Contact duplicate suppression checks same IP hash/subject/message over 10 minutes. Login has an independent 5-failure/15-minute account lock.
8. **Uploads:** Multer memory storage; max one file and 10 form fields; file MIME is screened then magic bytes independently checked; SVG and all unsupported formats rejected. Images are stored in the database, not local disk. Deleting content prunes an image only when no post/book/author still uses it.
9. **Validation/error handling:** Zod schemas normalize single-line/multiline text and trim control characters; validation error payloads include the first error plus field map. `HttpError` maps to its status; Multer maps size to 413 and other parser errors to 400; malformed JSON is 400; oversized request is 413; database uniqueness/FK/not-null constraint errors map to 409; unhandled errors are logged and returned as generic 500.
10. **Caching:** non-image API no-store; image GET ETag plus `public, max-age=31536000, immutable`; production static assets max-age 1 hour; HTML no-cache.

## Database schema, indexes, relations, and seeds

The active database snapshot uses the two listed Knex migrations and includes the following application tables. `increments` means auto-increment integer primary key; timestamps are stored as database timestamps; nullable fields are identified explicitly.

| Table | Fields and constraints |
|---|---|
| `admins` | `id` PK; `username` varchar(100) NOT NULL UNIQUE; `password_hash` text NOT NULL; `failed_attempts` integer NOT NULL default 0; `locked_until`, `last_login_at` nullable timestamps; `created_at`, `updated_at` timestamps NOT NULL default now. |
| `sessions` | `id` PK; `token_hash` varchar(64) NOT NULL UNIQUE; `admin_id` integer NOT NULL FK `admins.id` ON DELETE/UPDATE CASCADE; `expires_at` timestamp NOT NULL; `created_at` timestamp NOT NULL default now; nullable `ip_hash` varchar(64), `user_agent` varchar(300). Index: `expires_at`; unique token index. |
| `images` | `id` PK; `filename` varchar(255), `mime_type` varchar(100), `byte_size` integer, `checksum` varchar(64), binary/BLOB `data`, all NOT NULL; `created_at` timestamp NOT NULL default now. Index: `created_at`. |
| `categories` | `id` PK; `slug` varchar(90) NOT NULL UNIQUE; `name` varchar(100) NOT NULL; `description` varchar(300) NOT NULL default empty; `sort_order` integer NOT NULL default 0; `created_at`, `updated_at` timestamps NOT NULL default now. |
| `posts` | `id` PK; `slug` varchar(100) NOT NULL UNIQUE; `title` varchar(300) NOT NULL; `subtitle` varchar(300) NOT NULL default empty; `content` text NOT NULL; `excerpt` varchar(500) NOT NULL default empty; `footer_note` text NOT NULL default empty; `category_id` integer NOT NULL FK `categories.id` ON DELETE RESTRICT/UPDATE CASCADE; `type` constrained to `poem`/`article`, default `article`; `status` constrained to `draft`/`published`, default `draft`; `featured` boolean NOT NULL default false; nullable `cover_image_id` FK `images.id` ON DELETE SET NULL/UPDATE CASCADE; nullable `published_on` date; `reading_minutes` integer NOT NULL default 1; `created_at`, `updated_at` timestamps NOT NULL default now. Indexes: `(status,published_on)`, `(status,featured)`, `(category_id,status)`; unique slug. |
| `tags` | `id` PK; `slug` varchar(90) NOT NULL UNIQUE; `name` varchar(80) NOT NULL; `created_at` timestamp NOT NULL default now. |
| `post_tags` | Composite PK `(post_id,tag_id)`; both NOT NULL FKs to posts/tags respectively, ON DELETE/UPDATE CASCADE. Index: `tag_id`. |
| `books` | `id` PK; `title` varchar(200) NOT NULL; `subtitle` varchar(300) NOT NULL default empty; `introduction`, `synopsis` text NOT NULL default empty; `progress_percent` integer NOT NULL default 0; `progress_note` varchar(120) NOT NULL default empty; `status` constrained to `drafting`/`editing`/`with_editor`/`cover_design`/`preorder`/`published`, default `drafting`; nullable `release_date`; nullable `cover_image_id` FK images ON DELETE SET NULL/UPDATE CASCADE; `created_at`, `updated_at` timestamps NOT NULL default now. Indexes: `(status,release_date)`, `created_at`. |
| `author_profile` | Singleton-intended `id` PK default 1; `name` varchar(120) NOT NULL; `pen_name` varchar(120), `tagline` varchar(240), `introduction` text, `biography` text, `writing_interests` varchar(500), `personal_description` text, `location` varchar(120), `social_links` text all NOT NULL with empty/`{}` defaults; nullable `profile_image_id` FK images ON DELETE SET NULL/UPDATE CASCADE; nullable `public_email` varchar(200); `created_at`, `updated_at` timestamps NOT NULL default now. Social links are JSON serialized in a text column. |
| `messages` | `id` PK; `name` varchar(100), `email` varchar(200), `subject` varchar(200), `message` text NOT NULL; `category` constrained to `general`/`reader`/`book`/`poetry`/`other`, default `general`; `is_read` boolean NOT NULL default false; nullable `read_at` timestamp, `ip_hash` varchar(64), `user_agent` varchar(300); `created_at` timestamp NOT NULL default now. Indexes: `(is_read,created_at)`, `created_at`. |

`20261123000001_init.js` also created legacy `book_info` and `book_updates`; `20261124000001_books_and_post_footer.js` migrates the legacy singleton book to `books`, drops those two legacy tables, and adds `posts.footer_note`. The current database has no `book_info` or `book_updates`. Knex also creates `knex_migrations` and `knex_migrations_lock` metadata tables; they are migration infrastructure rather than application data.

Seed/default logic in `backend/lib/bootstrap.js`:

- Categories: `wits` (“Wits”, sort 1; short clever pieces) and `book-notes` (“Book Notes”, sort 2; notes from a work in progress), inserted idempotently by slug.
- A starter book when no books exist: “The Book”, subtitle “A work in progress”, 42% progress, “First draft”, status `drafting`, with introductory description; other optional narrative/date/cover values default empty/null.
- Author profile ID 1 when absent: name “Mohith”, pen name “Dhira”, tagline “A jack of all trades, master of none.”, default introduction, empty biography/interests/personal description/location, null public email, empty social links.
- No admin is seeded by `ensureDefaults()`. `backend/scripts/createAdmin.js` is the interactive/non-interactive admin create/reset utility. Configuration contains optional `ADMIN_INITIAL_USERNAME`/`ADMIN_INITIAL_PASSWORD`, but the inspected bootstrap does not consume them.

The inspected local snapshot has the expected two migrations applied; it contains one admin, one author row, one book, two categories, five tags, eight session rows, and no posts, messages, or images. These are counts only; no private record values are included here. The old migrations and code define the complete schema regardless of current row counts.

## Background work, integrations, and environment

- **Background/cron:** no external queue or scheduled job. `backend/server.js` removes expired sessions at startup and once per hour via an in-process interval. Vercel cold-start bootstrap also removes expired sessions; it does not provide a durable scheduled cleanup job.
- **Realtime:** no WebSocket or SSE routes/clients found.
- **Email:** no outbound email integration found. Contact forms store messages in the database for admin review.
- **External services:** Google Fonts are loaded by frontend documents. Database connectivity can target Supabase Postgres through the existing optional Knex `DATABASE_URL`; no other server-side third-party API integration was found.
- **Uploads:** in-memory multipart processing followed by DB BLOB persistence; no local upload directory.
- **Session state:** durable sessions in DB; transient express-rate-limit counters are per process.
- **Backup/admin scripts:** `backend/scripts/backup.js` supports SQLite snapshots (`VACUUM INTO`) and points Postgres users to Supabase-managed backups. `backend/resetdb.js` deletes content tables and re-seeds defaults while retaining admins/messages/sessions. `backend/scripts/createAdmin.js` creates/resets admin credentials.
- **Environment variable names found in tracked app/config/scripts or ignored `vercel.env` (values intentionally not copied):** `DATABASE_FILE`, `DATABASE_URL`, `DATABASE_SSL`, `NODE_ENV`, `PORT`, `SITE_URL`, `ALLOWED_ORIGINS`, `TRUST_PROXY`, `RUN_MIGRATIONS`, `SESSION_COOKIE_NAME`, `SESSION_TTL_DAYS`, `COOKIE_SECURE`, `MAX_UPLOAD_MB`, `IP_HASH_SECRET`, `ADMIN_INITIAL_USERNAME`, `ADMIN_INITIAL_PASSWORD`, `MIGRATE_TOKEN`, `TEST_USER`, `TEST_PASS`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD`. `JWT_SECRET` is referenced only by the unused legacy JWT middleware. `vercel.env` is gitignored; its values were not inspected or copied. `DATABASE_URL`, admin credentials, IP hash secret, and migration token are sensitive.
- `config.js` computes a default IP hash salt when `IP_HASH_SECRET` is absent. `MIGRATE_TOKEN` falls back to that hash secret. The backend `.env.example` contains placeholders/default settings only.

## Existing tests and how to run them

- `backend/api-test.js`: one sequential black-box API smoke/integration suite using native Node `fetch`, `FormData`, and `Blob`. It exercises CSRF, auth/session/lock protections, categories, post CRUD/search/publish/duplicate, image upload/validation/serving, books, author/social URL validation, contact validation/honeypot, inbox status, safe text rendering, deletions, logout, and static routes. It creates/deletes test records and uses the configured default test user/password unless `TEST_USER`/`TEST_PASS` are supplied.
- `backend/run-tests.js`: spawns `api-test.js`; the legacy package manifest that provided `npm test` has been removed. The scripts remain pending exact case-by-case comparison with pytest.
- **Legacy run instructions:** these scripts target `http://127.0.0.1:4000` and require a compatible API server and test account. The active test suite is `python -m pytest -q`; live Supabase integration remains opt-in.
- No separate frontend unit, browser, Jest, Cypress, or Playwright test files/configuration are tracked. `package.json` at root has no test script.

## Feature parity checklist

Items are checked only after the Flask/Supabase implementation and corresponding verification are complete. Local mocked tests and configuration checks do not substitute for database or deployment evidence.

- [ ] Preserve every route, method, path, request shape, response shape, and status in the route tables above, including the one-shot migration control or an explicitly behavior-preserving replacement.
- [ ] Preserve field validation/normalization, search, pagination, sorting, slug collision handling, excerpt/reading-time calculation, date behavior, tags, draft visibility, and neighboring-post navigation.
- [ ] Preserve login behavior, password hashing/verification, account lockout, session rotation/revocation/expiry, cookie flags, `me`, logout, password change, and admin authorization.
- [ ] Preserve double-submit CSRF, Origin checks, allowed-origin credentialed CORS, security headers, error payloads, and JSON/body-size handling.
- [ ] Preserve global/auth/contact/upload rate-limit semantics, durable contact-rate checks, duplicate suppression, honeypot handling, and safe IP fingerprint storage.
- [ ] Recreate every application table/field/default/check/unique/FK/delete rule/index; migrate existing rows, including admins/sessions/content/message data and image bytes; retain seed/default behavior.
- [ ] Preserve admin stats, post/category/tag/book/author/message CRUD, message read timestamps/counts, and image reference/pruning rules.
- [ ] Preserve multipart image validation (PNG/JPEG/WebP/GIF magic bytes, one image, 8 MiB default limit), response metadata, serving MIME/ETag/cache behavior, and use durable storage in deployment.
- [ ] Preserve public APIs and static frontend routes/content; keep all frontend visual and interactive behavior unchanged and same-origin API requests working without frontend design/client changes.
- [ ] Preserve static asset cache behavior and unknown API/non-API 404 behavior.
- [ ] Replace the in-process hourly session cleanup with an appropriate serverless-compatible scheduled cleanup, without losing expiry enforcement.
- [ ] Run the old API integration expectations against the new backend and add focused route/validation/auth tests; verify uploads, database behavior, and deployment integration without weakening existing checks.
- [ ] Verify Flask health/API locally and on the Vercel-compatible route path; verify service-role credentials never enter frontend output.

## Migration verification progress

- The Flask app imports successfully and registers 44 `/api/*` route rules. The local pytest suite has 16 passing mocked-Supabase tests and one opt-in local-Supabase integration test that is skipped unless explicitly enabled. Tests cover Node-compatible scrypt hashes, auth lockout, CSRF/origin enforcement, CRUD flows, upload validation/ETag behavior, content reset preservation, numeric IDs, invalid enum types, and the cleanup endpoint.
- `scripts/migrate_data.py --dry-run` reads the local SQLite source read-only and reports row counts; no data was written to Supabase.
- `scripts/prepare_vercel.py` generated 20 static files totaling 402,298 bytes. Every generated file matched `frontend/` by SHA-256; no frontend source file was modified.
- `vercel.json` parses as JSON, and `api/index.py` imports the Flask application. Vercel CLI local startup was attempted but could not complete on this Windows environment because its package cache requires symlinks and returned `EPERM`.
- The prior Node Vercel handler was moved out of `api/` during migration to avoid conflicting Python/Node entrypoints. Legacy implementation files are now removed from the working tree; the snapshot tag preserves the original source.
- No Supabase project credentials or linked Vercel deployment were available. SQL migrations, real Storage/database import, Vercel route execution, end-to-end testing, and comparable API response-time measurements remain unverified. Checklist items remain unchecked until those end-to-end requirements are met.
