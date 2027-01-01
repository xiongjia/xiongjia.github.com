# Prototypes

Experimental mini-projects live under `prototypes/<name>/` at the repo root so
ideas can be validated quickly and captured in place, without disturbing the
main MkDocs build, formatting, or lint workflow.

Each prototype is one subdirectory (kebab-case naming), committed to the repo,
with its own `README.md` (purpose, usage, current status) and its own
`.gitignore` (ignoring its build artifacts, e.g. Rust `target/`,
Python `.venv/`, Node `node_modules/`).

## Object Storage

- **[ali-oss-client](./ali-oss-client/README.md)** — Aliyun OSS client in
  TypeScript (official `ali-oss` SDK, pnpm): config via env vars, bucket/object
  listing, upload, download, signed URLs, delete · created 2026-08-01 · status
  `working`
- **[supabase-storage-client](./supabase-storage-client/README.md)** —
  Supabase Storage client in TypeScript (official `@supabase/supabase-js`,
  pnpm): local `supabase start` project config included, anon key auto-read
  from the CLI, bucket/object listing, create bucket, upload, download,
  signed URLs, public URL, delete · created 2026-08-04 · status
  `working`
- **[r2-client](./r2-client/README.md)** — Cloudflare R2 client in
  TypeScript (S3-compatible AWS SDK v3 `@aws-sdk/client-s3`, pnpm): config
  via env vars, bucket/object listing, create bucket, upload, download,
  presigned URLs, delete; local MinIO test included (no Cloudflare account
  needed to try it) · created 2026-08-05 · status `working`

## Job Queue

- **[pg-boss-demo](./pg-boss-demo/README.md)** — NestJS 12 + pg-boss 12 job
  queue prototype (pnpm): REST API to enqueue/inspect/cancel/retry jobs, three
  demo queues (echo / flaky-retry / slow-concurrency), Swagger docs, unit + e2e
  tests, Postgres 18 via docker compose, @pg-boss/dashboard debug UI
  (`pnpm dashboard`) · created 2026-08-30 · status `working`

## ETL

- **[etl-dbt](./etl-dbt/README.md)** — Minimal dbt call-chain demo with
  **dbt-core + DuckDB** (no server): fixed 10-row CSV → `dbt seed` → one staging
  view (`stg_test_data`, filters cancelled + adds `line_total`), tests, and the
  full command walkthrough (seed/run/test/build/compile) · created 2026-08-26 ·
  status `working`

## Utilities

- **[go-cli-urfave](./go-cli-urfave/README.md)** — Go CLI built with
  urfave/cli **v3** (migrated from v2): root command with global `--name` flag,
  subcommands (`hello`, `bye` alias `b`), nested commands (`team add/remove`),
  per-command flags, strict arg validation with exit code 2; `Justfile` recipes
  (`just build`/`run`/`fmt`/`vet`/`test`/`clean`); originally under
  `research/experiments/`, migrated here; `go.sum` tracked for reproducible
  builds · created 2026-08-03 · status `working`

## Database

- **[tiny-bitcask](./tiny-bitcask/README.md)** — minimal Bitcask-style KV store
  in Rust (append-only data files + in-memory keydir, `clap` CLI): put / get /
  del / full scan, file rotation, `merge` with hint files, crash-tail
  truncation, plus a `tokio` async wrapper with a sync-vs-async benchmark; 42
  tests, design notes (disk format, data flow, deviations from the paper) in
  the README · created 2026-09-11 · status `experimental` (still being tested)

## Rust

- **[rust-patterns](./rust-patterns/README.md)** — Rust abstractions written out
  as small runnable examples, with the why-notes next to the code (long-term
  learning prototype; usage and the pattern list are in its README) · created
  2026-09-25 · status `experimental`

## Frontend

- **[frontend-lab](./frontend-lab/README.md)** — Frontend Lab: an experiment lab for frontend
  techniques (not a component library, not a lighter Storybook), built batch by batch against a
  17-batch roadmap in its README (B1–B17 done); pnpm workspace with `apps/lab` (React 19 + React
  Router 7 + Vite 8 + Tailwind v4, TS strict) and seven shared packages: `ui` (Button,
  SegmentedControl, `cn()`, three token layers mapped into Tailwind via `@theme inline`), `editor`
  (CodeMirror wrapper with compartment-based theme), `panels` (split pane with keyboard resize,
  persisted sizes and pixel bounds), `state` (zustand store factory), `workspace` (IDE session
  contract: files, buffers, dirty rule), `charts` (SVG baseline + lazy Recharts / Chart.js entry
  points) and `command-palette` (combobox ARIA, focus trap, ranked matcher); MDX content loop and
  demo registry with generated indexes (24 demos), light/dark theme with a persisted preference (no
  flash), four style presets scoped by attribute, typed EN/中文 dictionaries with bilingual MDX and a
  missing-translation badge; composed scenarios (IDE, kanban, dashboard, command palette) with
  recorded chart costs; `pnpm check` gates types/content/styles/lint/format/`node:test`, and
  `pnpm verify` adds a Playwright critical-path suite, an axe matrix (routes × mode × locale) and a
  bundle report with budgets · created 2026-11-02 · status `experimental`

## Desktop

- **[tauri-demo](./tauri-demo/README.md)** — Tauri 2 desktop dashboard that
  bridges Rust and React: `sysinfo` collects CPU / memory / disk / process
  metrics behind a long-lived app state with a history ring buffer, two
  `#[tauri::command]`s return camelCase payloads mirrored by TS interfaces,
  and the React 19 + Tailwind v4 + shadcn/ui frontend renders KPI cards, a
  Recharts line/bar/donut trio, per-core grid, tabs and a dark mode toggle;
  runs as a pure browser mock when Vite is started without Tauri; the frontend
  carries 63 Vitest tests (jsdom + Testing Library) that assert on the rendered
  DOM, including real Recharts path geometry · created 2026-10-07 · status
  `working`

- **[gpui-lab](./gpui-lab/README.md)** — learning prototype for GPUI Kit
  (`gpui-kit 1.2.0` / GPUI 0.3.0): one shared Rust view crate (`app`) rendered
  by two entry crates — a native window (`native`, `sysinfo` live metrics) and
  a browser build (`wasm` cdylib + Vite frontend, single-threaded stable wasm,
  embedded IBM Plex Sans, on-demand icons); pages for common controls, forms +
  overlays (dialog/sheet/notification/popover), 10k-row virtualized sortable
  DataTable, static line/area/bar/pie/radar charts and a 1s live chart, theme
  tokens, actions/key bindings + command palette + async task; verified by 2
  unit + 4 headless UI tests, clippy/fmt on host and wasm32, and a
  headless-Chrome smoke check (wasm 29 MB raw / 7.8 MB gzip) · created
  2027-01-01 · status `experimental`

## Maps

- **[protomaps-map-view](./protomaps-map-view/README.md)** — React + Vite + TS
  generic map view component on a local Protomaps basemap (MapLibre GL JS +
  pmtiles + @protomaps/basemaps): env-configured local cache (gitignored
  `.cache/pmtiles/` + `.cache/glyphs/` served by inline Vite dev/preview
  plugins, no CDN), center HUD, markers (emoji or dots + labels/popups), track
  lines, runtime basemap switching, 5 demos with tab switching, embeddable
  widget (build:widget, plain-HTML / S3 distribution) · created 2026-08-07 ·
  status `working`

## Scraping

- **[web-harvester](./web-harvester/README.md)** — NestJS 12 + TypeScript
  browser-automation prototype (pnpm): a **flow engine** (`.jsonc` flows with
  typed input, steps and an output map; zod-validated, generated JSON Schema for
  editors, `include` fragments, submit/poll runs API with per-profile queues,
  run output + artifacts + SSE, `scroll`/`retry`/`if`/`extract` primitives) on
  top of three engines behind one `BrowserBackend` interface — Camoufox (Firefox)
  by default, patchright/Chrome as the zero-download fallback, CloakBrowser
  (patched Chromium) for stealth — switchable with `HARVEST_BROWSER`, each engine
  in its own browser directory; **profiles** are one persistent browser
  directory each with a frozen fingerprint, editable over REST; an offline demo
  page drives a real browser (`/api/v1/demo/visit`, the reference flow); plus
  Xiaohongshu QR login (session jar 0600, login-gated identity verification) and
  the account's following list (JSONL), both verified on a real account; ESLint
  10 + Prettier + `pnpm check`, 204 Vitest specs (engine faked through a DI
  token); XHS-on-flows / read operations / MCP / CLI listed as roadmap, not
  built · created 2026-10-25 · status `working`

## Convention

- Directory, gitignore, and fmt/lint skip rules: see the Prototype Convention in `AGENTS.md`
- Keep this index in sync when a prototype is added/removed
