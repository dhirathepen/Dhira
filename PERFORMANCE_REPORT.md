# Performance and bundle report

## Static frontend

The frontend source was not edited. The Vercel build copies the canonical
`frontend/` tree into `public/`; a byte-for-byte SHA-256 comparison confirmed
that all 20 generated files match their source files.

| Measurement | Existing frontend | Vercel static output | Change |
|---|---:|---:|---:|
| Raw static files | 20 | 20 | 0 |
| Total raw bytes | 402,298 | 402,298 | 0 bytes |
| Sum of per-file gzip sizes | 215,991 | 215,991 | 0 bytes |
| JavaScript + CSS source bytes | 159,880 | 159,880 | 0 bytes |

Compression is reported as an estimate from independently gzipping each file;
actual CDN compression and transfer size depend on Vercel response negotiation.
No minification, image transformation, or frontend optimization was applied,
because changing or re-encoding assets could change the existing visual or
interactive behavior.

## Repository cleanup

The pre-cleanup working tree contained approximately 92,084,096 bytes across
11,111 files, including local Python environments, Node dependency trees, and
caches. After removing the legacy backend/manifests and local generated
artifacts, the tree contains 974,563 bytes across 72 files (excluding `.git/`),
a reduction of about 98.9%. The retained SQLite source/backup and ignored local
environment files are intentionally included in the remaining footprint.

The Flask application and Vercel entrypoint contain 96,343 bytes of Python
source across 22 files. `requirements.txt` pins four direct runtime packages.
This source count is not the installed Vercel function bundle size; dependency
installation, platform packaging, and cold-start behavior require a successful
Vercel build.

## Request latency

Comparable before/after API response-time measurements are unavailable. The
old backend can run against SQLite, while the replacement requires Supabase
Postgres and Storage; no Supabase project credentials or Vercel deployment
were available to run the same request workload against both stacks. The
mocked Flask tests verify behavior, not production latency, so their timings
are intentionally not presented as response-time results.

`vercel dev --local` was attempted with Vercel CLI 68 on Windows, but the CLI
could not create package-cache symlinks (`EPERM`). This prevented local Vercel
routing and build measurements in this environment.

## Deferred performance work

The legacy Node backend and package manifests have been removed from the
working tree; source history remains in the `legacy-backend-snapshot` tag.
Local data and the importer remain pending verified migration. No frontend
code, animation, or image was removed or degraded. A production bundle-size
and p50/p95 latency comparison must be recorded after applying the Supabase
migrations and deploying a Vercel preview with representative data.
