# gpui-lab

Learning prototype for [GPUI Kit](https://gpui-kit.com) (`gpui-kit 1.2.0`,
which bundles GPUI `0.3.0`): a small gallery of common controls, charts and
GPUI interaction patterns that runs **from one Rust code base** in two hosts —
a native desktop window and the browser (WebAssembly).

## Purpose

- Practise the common controls, the chart family and the overlay layer of
  `gpui-kit`.
- See how one shared view crate adapts to two hosts: only the entry crates
  differ (assets, fonts, metrics source), the views do not.
- Record what works and where the boundaries are in the browser.

## Status

`experimental` — native window and browser build both run; verified with unit
tests, headless UI integration tests and a headless-Chrome smoke check.

## Structure

```text
gpui-lab/
├── app/        shared views and state — no platform API, no #[cfg]
├── native/     native entry: gpui-kit default features + sysinfo metrics
├── wasm/       browser entry (cdylib): wasm-bindgen `run()`, embedded font
├── web/        Vite frontend that loads the wasm module
└── Justfile    run / test / check / web-*
```

Why a Cargo workspace instead of one crate: Cargo features are additive per
build, and the browser build must drop `gpui-kit`'s default `web-threads`
feature (nightly only) while the native build keeps the defaults. With separate
entry crates each build picks its own feature set, and `app` stays free of
`#[cfg(target_arch = "wasm32")]`.

## Requirements

- Rust stable (tested with 1.100.1) — no nightly needed, the browser build is
  single-threaded WebAssembly.
- `rustup target add wasm32-unknown-unknown` (needed by `just check`'s wasm
  clippy and by the web recipes).
- `just`, `bun`.
- For the web recipes: `wasm-bindgen-cli` matching the `wasm-bindgen` version
  in `Cargo.lock` (`0.2.132` here).

## Usage

```sh
just run          # native window
just test         # unit tests + headless UI integration tests
just check        # fmt + clippy (host targets and wasm32)
just web-dev      # build wasm + icons, then Vite at http://localhost:3000
just web-build    # production bundle in web/dist
just web-preview  # serve web/dist locally
```

`just web-wasm` rebuilds the wasm module and its bindings without starting the
dev server; re-run it after Rust edits (Vite does not compile Rust).

## Pages

| Page            | What it shows                                                            |
| --------------- | ------------------------------------------------------------------------ |
| Controls        | buttons, input, select, checkbox, switch, radio, slider, progress, badges |
| Forms & Overlays | form fields, date picker, dialog, sheet, notification, popover, tooltip |
| Data Display    | virtualized 10k-row sortable DataTable, delegate list, tabs, accordion   |
| Charts (static) | line, area, bar, pie/donut and radar charts over one sample dataset      |
| Charts (live)   | 1s tick line chart, 60-sample sliding window, pause/resume               |
| Theme & Tokens  | light/dark switch, semantic colour swatches, component sizes             |
| Interaction     | action + key binding (`cmd-i`), focus, async task, command palette       |
| Web notes       | the browser boundaries listed where a reader will look for them          |

## Verified results

- `just test`: 2 unit tests + 4 headless UI integration tests (`#[gpui_kit::test]`):
  first screen renders, checkbox click updates state, `cmd-i` action binding
  increments the Interaction counter, sidebar navigation + dark theme switch.
- `just check`: `cargo fmt --check` and clippy clean on host targets and on
  `wasm32-unknown-unknown`.
- Native: `just run` opens the window without errors; incremental rebuild of
  the crate takes about 3 s.
- Web build: `cargo rustc --target wasm32-unknown-unknown --release` took
  2 m 22 s the first time (after dependencies were fetched) and about 4 s
  incrementally.
- Web output: `gpui_lab_wasm_bg.wasm` is 29 MB raw, 7.8 MB gzipped.
- Web run: headless Chrome (`--dump-dom`) shows the loading element replaced,
  a `<canvas>` present, WebGPU graphics initialised (WebGL2 fallback), and
  `/wasm/*.wasm` plus `/static/assets/icons/*.svg` served with 200. Console
  output is GPUI's own: one graphics-init info line, its transient
  "Wasm assets loading" notices while icons are in flight, and mono-font
  fallback warnings (the browser has no Menlo/Consolas); no application error.

## How the two hosts differ

| Concern     | Native (`native/`)                              | Browser (`wasm/`)                                     |
| ----------- | ----------------------------------------------- | ----------------------------------------------------- |
| features    | `gpui-kit` defaults                             | `default-features = false` + `gpui-pre`, `component`, `assets` |
| entry       | `application().with_assets(Assets).run(...)`    | `web_init()` → `single_threaded_web()` → `run_embedded(...)` |
| fonts       | system fonts                                    | embedded IBM Plex Sans (`.SystemUIFont` needs it)     |
| icons       | embedded default 101 icons                      | fetched on demand from `<origin>/static/assets/icons/*.svg` |
| metrics     | `sysinfo`                                       | synthetic samples                                     |
| link flags  | —                                               | `-C link-arg=-zstack-size=8388608`                    |

## Browser limits (GPUI Kit web platform)

- One canvas, one top-level window: no second window, no reopening; dialogs,
  sheets and notifications must render inside the window through Kit's `Root`
  (this prototype does).
- No system font list: register fonts before the first frame. The UI is
  English-only, so only IBM Plex Sans is embedded (no CJK subset). The theme's
  mono families (`Menlo` etc.) fall back with a warning in the console.
- Icons are fetched from an **absolute** endpoint: `wasm::run(origin)` builds
  `<page origin>/static`, because GPUI's web asset loader needs a full URL.
- The `ApplicationHandle` returned by `run_embedded` must be kept alive
  (stored in a `thread_local` here).
- No AccessKit → DOM accessibility bridge; no native file dialogs, menus,
  clipboard or OS notifications.
- The multithreaded wasm build (`web-threads`, nightly + shared memory +
  COOP/COEP headers) is not used here on purpose.

## Not covered

- No persistence between runs and no real data source beyond `sysinfo`.
- Candlestick / sankey charts, tree, sidebar and dock components are in the
  library but not demoed here.
- The web bundle is local-only; nothing is deployed.
