# Moment Plugin — Design Document

> Short-form micro-posts (like Twitter/X) powered by MkDocs + Markdown, fully
> static with zero runtime dependencies. Part of the recycle.bin personal site.

## Overview

Moment is a MkDocs hook that provides a personal micro-blog timeline alongside
the existing blog system. Each Moment is a single Markdown file. The plugin
discovers, parses, renders, and generates static HTML pages — no database, no
CMS, no JavaScript runtime.

````
Markdown                         Static HTML
  │                                  │
```text
Source (docs/moments/)
├── moment-data.yaml        ← UI labels
├── index.md                ← Timeline placeholder
└── 2026-07/
    ├── 30-2136.md          ← One moment

Built (site/moments/)
├── moment.css
├── index.html              ← Timeline
├── 2026-07/
│   └── 30-1430/
│       └── index.html      ← Detail
├── page/2/index.html       ← Pagination
├── tag/
│   ├── rust/index.html     ← Tag filter
│   └── general/index.html
├── archive/index.html      ← Year/month archive
├── 2026/07/index.html      ← Per-month page
└── feed.xml                ← RSS
````

````

## File Format

### Moment file

```markdown
---
date: 2026-07-30 14:30
tags:
  - rust
  - homelab
---

Wrote a TUI tool in Rust today — works nicely.

![Screenshot](./screenshot.webp)
````

| Field       | Required | Format                                                                                                                                       |
| ----------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `date`      | ✅       | `YYYY-MM-DD HH:MM`, `YYYY-MM-DD`, ISO 8601                                                                                                   |
| `tags`      | ❌       | YAML list (displayed as `#tag` links)                                                                                                        |
| `draft`     | ❌       | `true` — hidden in production builds                                                                                                         |
| `place`     | ❌       | Location display text (geo, see Geo/Map)                                                                                                     |
| `lng`/`lat` | ❌       | WGS-84 coordinates, must be a pair (geo)                                                                                                     |
| `crs`       | ❌       | `wgs84` (default) or `gcj02` (auto-converted, geo)                                                                                           |
| `region`    | ❌       | Basemap region; auto-probed by bbox (geo)                                                                                                    |
| `meta`      | ❌       | Freeform metadata dict rendered via `extra.moment.meta_fields` (see Structured Metadata)                                                     |
| `source`    | ❌       | Original post URL for synced moments (e.g. a Mastodon status); ignored by the plugin, used as the sync idempotency key (`poe sync-mastodon`) |

Example with metadata:

```markdown
---
date: 2026-08-01 12:00
tags:
  - food
meta:
  name: Old Shanghai Noodle House
  rating: 4
---

Had the scallion-oil noodles today — pretty good.
```

Draft moments follow the same `MKDOCS_INCLUDE_DRAFTS` env convention as
`plugins/draft_filter.py`: excluded in production builds, kept in dev
(`MKDOCS_INCLUDE_DRAFTS=true mkdocs serve`).

### File naming

```
docs/moments/YYYY-MM/DD-HHMM.md                  # standard
docs/moments/YYYY-MM/DD-HHMM-slug.md             # with optional slug
docs/moments/YYYY-MM/DD-HHMM-SS.md               # precise to seconds
docs/moments/YYYY-MM/DD.md                        # pure date (one per day)
docs/moments/YYYY-MM/mastodon-DD-HHMM.md         # synced from Mastodon (fixed prefix)
```

Synced moments from `poe sync-mastodon` use the `mastodon-` filename prefix
(so they never collide with hand-written `DD-HHMM.md` names) and carry a
top-level `source:` field with the original post URL; the prefix is ignored
by `slug_from_filename`. Same-minute collisions get a `-2` suffix via
`create-moment --suffix`. The sync settings live in
`docs/moments/mastodon-sync.yml` (excluded from the published site via
`exclude_docs`; media download tmp goes to `.cache/mastodon-sync/tmp/`).

Year and month come from the directory name; filename only contains
`DD-HHMM`. This avoids repeating the year/month in the filename while
keeping the directory per-month for manageable file counts.

### Image placement

`create-moment --image` handles images automatically: the source is converted
to WebP (PNG/JPG/JPEG at `extra.optimize_images.quality`, optionally
downscaled to `extra.optimize_images.max_dimension` — off by default; .webp
sources are copied as-is), staged under `docs/assets/bucket/` (git-ignored preview copy)
with the `extra.bucket.upload.rule` key, uploaded to the bucket via rclone
(`--no-upload` stages locally only) and referenced from the moment with a
local relative path:

```
md:  ![Image](../../assets/bucket/2026/08/30_143012_myphoto.webp)

     docs/assets/bucket/2026/08/30_143012_myphoto.webp   ← local copy (git-ignored)
     built: https://<base_url>/2026/08/30_143012_myphoto.webp
```

The build rewrites `assets/bucket/` links to the bucket `base_url` (see
internal/bucket-design.md); the moment plugin applies the same rewrite to
moment bodies (`on_page_markdown` → `bucket_rewrite_html`), so detail pages,
timeline thumbnails, popups and OG images all point at the bucket. Photos
with EXIF GPS auto-fill `lng`/`lat` (WGS-84) unless explicit `--lng/--lat`
are given, and the WebP conversion **bakes EXIF Orientation into the pixels**
(dropping the Orientation tag) so sideways photos render upright in viewers
that ignore WebP orientation tags. `--time-from-exif` additionally uses the
photo's EXIF capture time as the moment `date:` (DateTimeOriginal — read from
the Exif sub-IFD as real cameras write it — falling back to DateTimeDigitized;
first photo with one wins; mutually exclusive with `--time`. IFD0 `DateTime`
(the file's modified/export time) is never used).

Moment images always target the **generic** bucket mapping
(`assets/bucket/` → `data/img`), selected by shortest-prefix
(`_generic_mapping` in scripts/bucket_sync.py) — never the more-specific
`assets/bucket/running/` mapping, which is listed first in mkdocs.yml only so
URL rewriting matches running links before the generic prefix.

Images placed by hand still go in the same month directory with `./` paths
(plugin auto-converts relative paths to site-absolute URLs).

A hand-written caption is added by putting a plain-text line right after
the image line — the plugin's custom markdown extension wraps the pair in
`<figure><figcaption>` (inline text on the same line is not a caption).
`create-moment` does NOT emit that line: a `--caption` / inline
`path|caption` value becomes the markdown image's **alt text** (the `[ ]`
in `![alt](src)`), so the generated md stays one line per image.

```
moment/2026-07/
├── 30-1430.md
├── 30-1430-screenshot.webp    ← hand-placed image (./ path)
└── 30-2130-photo.jpg
```

### Video placement

Videos go through the same bucket pipeline as images (`--video`, repeatable):

1. **Transcode** with `scripts/optimize_video.py` (`poe optimize-video`,
   also imported by `bucket-upload` / `create-moment`) — H.264 + yuv420p
   MP4, `extra.optimize_video.max_dimension` long-edge cap (default 1280), CRF/fps/preset
   from `extra.optimize_video`, `-map_metadata -1` (strips phone GPS/device
   tags) and `+faststart`. 30s of phone video typically lands at 3-8MB.
   ffmpeg is required only for video runs (`bucket-upload` images stay
   ffmpeg-free).
1. **Poster**: a frame at ~1s is extracted to WebP
   (`<stem>.poster.webp`), using the image WebP quality.
1. **Upload**: key = `extra.bucket.upload.rule` + `.mp4` (poster shares the
   stem + `.poster.webp`), same generic mapping as images. The upload size
   limit for video applies to the **transcoded** output
   (`extra.optimize_video.max_size_mb`, default 20MB), not the phone
   source. `bucket-upload` accepts `.mp4/.mov/.m4v/.webm/.mkv/.avi` and
   transcodes them the same way (`.webm`/`.mov` sources are converted to
   `.mp4`).
1. **Markdown**: raw `<div class="moment-video-wrap"><video class="moment-video" controls playsinline preload="metadata" poster="..."><source src="..." type="video/mp4"></video></div>`.
   The plugin resolves relative `src`/`poster` attributes against the
   moment's source dir (`_fix_video_paths`, mirroring `_fix_img_path`) and
   `shared/bucket.py` rewrites `src|href|poster` to the bucket URL.
1. **Player**: moment pages enhance `video.moment-video` with Plyr
   (`docs/assets/javascripts/moment-video.js`, self-hosted
   `plyr.min.js/css` + `plyr.svg`; loaded globally via `extra_css` /
   `extra_javascript`, including generated timeline/archive/map pages).
   Without JS the native `controls` fallback still plays. Video clips are
   not wrapped in a glightbox link (only `<img>` is).

Image/video uploads are also exposed in the API console (`POST /api/upload`
accepts video files up to 300MB; the `text-moment` schema has a `Video` tab
whose rows assemble into `--video=<path>`).

**Mixed media layout**: image tiles and the video wrapper are both
`inline-block` (`vertical-align: top`), so they flow on one row and wrap when
they run out of width (images: timeline max-height 150px, detail/archive
200px; video: 420px wide timeline/archive, 520px detail). Generated moments
emit images first and the video last. To change the flow by hand, edit the
moment markdown:

- video on its own line (new line before and after):
  `class="moment-video-wrap moment-video-block"` (CSS `display: block`)
- portrait clip in a mixed-orientation row:
  `class="moment-video-wrap moment-video-portrait"` (shrinks a 9:16 clip
  so its height matches the 16:9 clip beside it — 133px / 165px wide vs the
  standard 420px / 520px landscape width)
- video between image rows: move the whole `<div class="moment-video-wrap ...">...</div>` line between the image lines (keep blank lines around it),
  using `moment-video-block` to make it occupy its own row
- force a new line between image tiles without a video (markdown-idiomatic,
  using the site-wide `attr_list` extension — the class lands on the image
  paragraph): `![alt](src)` followed on the next line by
  `{: .moment-media-block }`; inline `![alt](src){: .moment-media-block }`
  is matched too
- add visible blank space (one or more blank lines) below an image row:
  `{: .moment-media-gap-2 }` (`--1`/`--2`/`--3` = 1.6em/3.2em/4.8em, one
  content line each) — combine freely with `moment-media-block`
- raw-HTML equivalents still work for video/other blocks:
  `<div class="moment-media-break"></div>` (line break only) or
  `<div class="moment-media-break moment-media-break--2"></div>` /
  `style="height: 4em"` (blank space)

## Architecture

### Component layout

```
plugins/
├── __init__.py                      # makes plugins/ a package
├── draft_filter.py
├── mermaid_assets.py
└── mkdocs_moment/
    ├── __init__.py                  # hook entry point, delegates to plugin
    ├── plugin.py                    # MomentPlugin class
    ├── models.py                    # Moment, Pagination, PageType dataclasses
    ├── assets/
    │   └── css/
    │       └── moment.css
    └── templates/
        ├── moment_timeline.html     # Timeline / tag / pagination page
        ├── moment_detail.html       # Single moment detail page
        └── moment_pagination.html   # Pagination nav fragment
```

### Registration

Registered as a MkDocs **hook** (not a plugin) to avoid packaging
overhead:

```yaml
# mkdocs.yml
hooks:
  - plugins/moment_hook.py
```

Config is read from `extra.moment`:

```yaml
extra:
  moment:
    path: moments
    posts_per_page: 20
    timeline_title: Moment
    timeline_description: Daily life
    sort: desc
    feed: true              # RSS feed at /moments/feed.xml (default: true)
    feed_description: ''    # RSS channel description (falls back to timeline_description)
    timezone: Asia/Shanghai # RSS pubDate tz; wall-clock times are authored in this zone
```

### UI Labels (Chinese/English separation)

No Chinese text in Python code. All UI strings are in
`docs/moments/moment-data.yaml`:

```yaml
labels:
  timeline_title: Moment
  timeline_description: Daily life
  empty_state: Nothing yet
  older: ← Older
  newer: Newer →
  back_to_timeline: ↑ Timeline
```

Labels are loaded in `on_config` and injected into template context.

## MkDocs Lifecycle

| Event              | Role                                                             |
| ------------------ | ---------------------------------------------------------------- |
| `on_config`        | Read config, register templates + CSS, load labels, init state   |
| `on_files`         | Scan `moment/` recursively, parse all `.md` files (skip drafts)  |
| `on_page_markdown` | Classify page type, strip frontmatter, render HTML, hide sidebar |
| `on_page_context`  | Inject pagination / moment / feed / archive / OG data            |
| `on_post_build`    | Generate pagination/tag/archive pages + RSS feed, copy CSS       |

### Classifying pages (in `on_page_markdown`)

```
moment/index.md                   → PageType.TIMELINE
moment/2026-07/30-1430.md         → PageType.MOMENT_DETAIL
any other file                    → PageType.UNRELATED
```

### Rendering pipeline

```
Markdown file
    │
    ▼
on_page_markdown
    ├── Strips YAML frontmatter
    ├── Converts Markdown → HTML via markdown library
    │   (same extensions as mkdocs.yml)
    ├── Auto-rewrites relative image paths → absolute URLs
    │   (./screenshot.webp → /moments/2026-07/screenshot.webp)
    └── Stores HTML in Moment.html for Timeline/tag reuse
```

## Pages

### Timeline (`/moments/`)

- Sorted by date DESC (newest first)
- Shows time → content → tags per entry
- Tag cloud at top showing all available tags
- RSS icon link next to the title (when the feed is enabled)
- Pagination at bottom when count > posts_per_page

### Detail (`/moments/YYYY-MM/DD-HHMM/`)

- Single moment view with prev/next navigation
- Tags displayed below content
- Giscus comments via `{% include "partials/comments.html" %}`
- Sidebar hidden via `page.meta.hide = ["navigation"]`
- OpenGraph meta in `<head>` (`og:title` / `og:description` / `og:image` when
  the moment has one, `twitter:card`: `summary_large_image` or `summary`)

### Tag filter (`/moments/tag/{tag}/`)

- Generated in `on_post_build` for each unique tag
- Reuses `moment_timeline.html` template with filtered items
- Shows only moments with that tag

### Pagination (`/moments/page/N/`)

- Generated in `on_post_build` when total > posts_per_page
- Reuses `moment_timeline.html` with paginated items
- Uses cached `_jinja_env` from `on_page_context`

### Archive

- `moment_archive.html` index at `/moments/archive/`, groups moments by
  year/month (newest first)
- Per-month pages at `/moments/<YYYY>/<MM>/` reuse `moment_timeline.html`;
  the slash-separated path does not collide with hyphenated detail URLs
  (`/moments/2026-07/30-1430/`)
- Entry link shown under the tag cloud on the Timeline page

## Template System

All templates extend Material's `main.html` via `{% extends "main.html" %}`,
ensuring theme consistency (header, footer, search, palette).

```
main.html (Material)
    │
    ├── moment_timeline.html    (Timeline, tag, pagination, month pages)
    │       └── moment_pagination.html  (included fragment)
    │
    ├── moment_archive.html     (Archive index)
    │
    └── moment_detail.html      (Detail page)
            └── partials/comments.html  (Giscus)
```

Templates are registered by setting `page.meta["template"]` in
`on_page_markdown`. The plugin's template directory is registered in
`config.theme.dirs` during `on_config`.

## CSS

Single file `moment.css`, auto-copied to `site/moments/moment.css` during
`on_post_build`. Uses `.moment-*` namespace to avoid conflicts with
Material theme. CSS variables reference Material's theme variables for
automatic light/dark mode support.

## Comments (Giscus)

Moment detail pages set `page.meta["comments"] = True`, which triggers
Giscus loading via `overrides/partials/comments.html`. Each moment gets
its own comment thread based on URL `pathname` mapping. No comment
thread = no GitHub Discussion created (zero overhead).

## Structured Metadata

Moments can carry a small freeform metadata dict in frontmatter, rendered as
label/value pairs on the timeline, detail, archive and map-page feed entries
(and in map marker popups). The schema is
driven by `extra.moment.meta_fields` in `mkdocs.yml` — keyed by category tag,
so adding a new category later only means adding one config block (no code
changes).

```yaml
meta_fields:
  food:
    - { key: name, label: Restaurant, type: text }  # restaurant name
    - { key: rating, label: Rating, type: rating }   # 1–5 stars
  film:
    - { key: name, label: Cinema, type: text }
    - { key: rating, label: Rating, type: rating }
```

- `key` — frontmatter key inside the moment's `meta:` block.
- `label` — display label (Chinese OK); falls back to the key when empty.
- `type` — `text` (default) or `rating` (renders 1–5 stars, amber-filled).

### Rating system

Ratings use a **1–5 integer star scale** (Dianping-style).
Suggested semantics — adjust freely, the site only validates the range:

| Rating | Meaning                              |
| ------ | ------------------------------------ |
| ★      | Avoid — not recommended              |
| ★★     | Mediocre — only if you're passing by |
| ★★★    | Average — okay, no strong opinion    |
| ★★★★   | Recommended — worth a visit          |
| ★★★★★  | Highly recommended — would go again  |

**Recording granularity: one visit = one moment.** Each restaurant/cinema
visit gets its own moment carrying that visit's rating; going back to the
same place with a different rating means writing another moment (moments at
the same coordinates automatically cluster into a ×N marker on the map).

**Marking** — two equivalent ways:

1. Frontmatter (hand-written / `poe server` editing):

   ```markdown
   ---
   date: 2026-08-15 12:00
   tags:
     - food
   meta:
     name: Old Shanghai Noodle House
     rating: 4
   ---
   ```

1. CLI: `--meta KEY=VALUE`, repeatable — integer strings stay ints in YAML,
   other values are double-quoted automatically:

   ```bash
   uv run poe create-moment "Scallion-oil noodles were good" --meta name="Old Shanghai Noodle House" --meta rating=4
   ```

**Rules / display**:

- `rating` must be an integer in 1..5 (numeric strings like `"4"` are
  coerced). Anything else — `0`, `6`, `3.5`, `abc` — is hidden with a build
  warning instead of rendering garbage stars.
- The field is optional: omit `meta.rating` and nothing renders for it.
- Display: filled stars `★★★` are amber, the remainder `☆☆` gray (theme
  variables, auto dark-mode); `title`/`aria-label` carry `N/5` for
  accessibility.
- A moment without a `rating` key in the schema or without `meta` renders no
  metadata block at all.

### Examples

**1. Restaurant visit with rating (hand-written frontmatter)**

```markdown
---
date: 2026-08-15 12:00
tags:
  - food
meta:
  name: Old Shanghai Noodle House
  rating: 4
---

Scallion-oil noodles were great — chewy noodles, but the queue was long.
```

**2. Same restaurant, second visit, different rating (a separate moment)**

```markdown
---
date: 2026-08-22 18:30
tags:
  - food
meta:
  name: Old Shanghai Noodle House
  rating: 3
---

The braised pork was too salty this time — not as good as last visit.
```

**3. Name only, no rating yet (`rating` is optional)**

```markdown
---
date: 2026-08-30 19:00
tags:
  - food
meta:
  name: New Ramen Shop
---

Stopped by to try it — no strong opinion yet, will rate later.
```

**4. Cinema (`film` category) + geo — meta and geo compose**

```markdown
---
date: 2026-09-01 20:30
tags:
  - film
meta:
  name: Daguangming Cinema
  rating: 5
place: Nanjing West Road
lng: 121.47
lat: 31.23
---

The IMAX experience was stunning — highly recommended!
```

**5. Same content via CLI (equivalent to example 1)**

```bash
uv run poe create-moment "Scallion-oil noodles were good" --meta name="Old Shanghai Noodle House" --meta rating=4 --time "12:00"
```

### Schema rules

- The **first tag that yields metadata items** wins (same rule as the map
  `tag_emoji` table; a matching tag whose fields are all missing from `meta`
  falls through to the next tag), so a moment never renders conflicting
  schemas.
- Only configured fields are shown; extra `meta` keys the schema does not
  know are ignored.
- Duplicate field keys inside one category are dropped with a build warning
  (the first definition wins).
- Map popups show the restaurant/cinema name: the field whose `key` is
  `name` when the schema defines one, else the first text field; the rating
  comes from the first `rating`-type field.
- The generic `misc` (其他) tag can carry a schema too (e.g. `{key: name, label: 地点}`), so catch-all moments get a meta block + popup name like
  food/film do. Moments without matching `meta` values still render nothing.
- No schema configured, or no tag matches → nothing renders (feature fully
  off by default).

## Tags

- Parsed from frontmatter `tags:` list
- Displayed as `#tagname` links on Timeline and Detail pages
- Tag cloud at top of Timeline showing all tags
- Tag pages generated at `/moments/tag/{tag}/` via `on_post_build`
- Tag URLs use literal tag names (no percent-encoding) — links in templates
  use the same `tag_segment()` helper as the generator, so Chinese/emoji tags
  resolve as literal dirs

## Pagination

Generated in `on_post_build` to avoid polluting the repository with
placeholder `.md` files. Shares the same `moment_timeline.html` template
as the Timeline page, with different `pagination` context data.

Jinja2 environment is cached from `on_page_context`:

```python
self._jinja_env = config.theme.get_env()
self._nav = nav
self._base_url = context.get("base_url", "")
```

## Configuration Reference

```yaml
extra:
  moment:
    path: moments                   # Source directory under docs/
    posts_per_page: 20              # Timeline entries per page
    timeline_title: Moment          # Timeline page <h1>
    timeline_description: Daily life   # Timeline page subtitle
    sort: desc                      # desc / asc
    feed: true                      # RSS feed at /moments/feed.xml (default: true)
    feed_description: ''            # RSS channel description (falls back to timeline_description)
    timezone: Asia/Shanghai         # RSS pubDate tz (default: Asia/Shanghai)
    minify: true                    # Minify generated pages + moment.css; follows the site minify plugin flags when loaded (default: true)
    htmlmin_opts: {}                # Per-option htmlmin overrides (default: mkdocs-minify-plugin defaults)
    meta_fields:                    # Structured metadata schema (see "Structured Metadata")
      food:
        - { key: name, label: Restaurant, type: text }
        - { key: rating, label: Rating, type: rating }
      film:
        - { key: name, label: Cinema, type: text }
        - { key: rating, label: Rating, type: rating }
    # --- Geo / Map (see "Geo / Map Features" below) ---
    map:
      enabled: true                 # false = whole geo feature disabled (default: absent = disabled)
      widget_js: https://…/vine/widget/map-widget-<hash>.js
      widget_css: https://…/vine/widget/map-widget-<hash>.css
      pmtiles_prefix: pmtiles://https://…/vine/pmtiles/
      glyphs_url: https://…/vine/glyphs/{fontstack}/{range}.pbf
      default_region: shanghai
      regions:
        shanghai: { bbox: [120.8, 30.6, 122.2, 31.8], center: [121.5, 31.2], zoom: 12, label: Shanghai }
        tokyo:    { bbox: [139.4, 35.4, 140.2, 35.9], center: [139.8, 35.65], zoom: 12, label: Tokyo }
      tag_emoji:
        film: 🎬
        food: 🍽️
      other_emoji: 📌    # marker emoji for the default 其他 bucket (no tag_emoji match)
      attribution: "© recycle.bin · Protomaps"
      hide_attribution: true        # hide the bottom-right attribution control
      cluster:
        precision: 0.001            # coords snapped for merging (~100m)
        popup_max: 3                # tabs in a merged-marker popup
        region_limit: 50            # default moments per region; "load all" past this
```

## Dependencies

| Package       | Usage                                                                                                         |
| ------------- | ------------------------------------------------------------------------------------------------------------- |
| mkdocs        | Static site generator                                                                                         |
| PyYAML        | Parse frontmatter and labels                                                                                  |
| markdown      | Runtime rendering (moment HTML) + caption extension                                                           |
| htmlmin2      | Minify generated pages (pagination/tag/archive/month)                                                         |
| csscompressor | Minify moment.css                                                                                             |
| (built-in)    | `pathlib`, `re`, `os`, `sys`, `math`, `datetime`, `email.utils`, `xml.etree`, `zoneinfo`, `logging`, `typing` |
| Giscus        | Comment system (loaded client-side)                                                                           |

## File Tree

```
docs/moments/
├── index.md                         # Timeline placeholder
├── moment-data.yaml                 # UI labels (i18n)
├── 2026-07/
│   ├── 30-2136.md
│   └── screenshot.webp
└── 2026-06/
    └── ...
```

## Development

```bash
# Create a new moment
uv run poe create-moment "Content text"
uv run poe create-moment "Content" --image photo.jpg           # WebP + bucket upload (EXIF GPS → lng/lat)
uv run poe create-moment "Content" --image "a.jpg|第一张" --image b.png  # inline caption → image alt text
uv run poe create-moment "Content" --image a.jpg --image b.png --no-upload  # stage locally only
uv run poe create-moment "Content" --tags food,film            # tags (comma-separated / repeatable)
uv run poe create-moment "Content" --place "徐汇" --lng 121.47 --lat 31.16 --region shanghai
uv run poe create-moment "Content" --draft   # hidden in production
uv run poe create-moment "Content" --meta name="Old Shanghai Noodle House" --meta rating=4

# Preview
uv run poe server       # http://localhost:8000/moments/

# Build
uv run poe build

# Lint
uv run poe lint-py
```

## Design Decisions

| Decision                   | Rationale                                                        |
| -------------------------- | ---------------------------------------------------------------- |
| Hook not plugin            | Avoid packaging overhead (no egg-info, no entry points)          |
| Config in `extra.moment`   | Follows existing convention (`extra.images`, `extra.comments`)   |
| Per-month directories      | 12 dirs/year vs 52 for weekly; intuitive ("July's posts")        |
| Filename without year      | Year/month already in directory, no repetition                   |
| `on_post_build` pagination | No placeholder `.md` files in repo                               |
| Absolute image paths       | `moment.html` is shared between Timeline and tag pages           |
| Chinese labels in YAML     | Zero Chinese text in Python code (follows health macros pattern) |

## Geo / Map Features

> Location-aware moments: a static map page + per-moment popup dialogs built on
> the [vine](https://github.com/xiongjia/vine) embeddable MapLibre widget
> (pmtiles basemaps served from R2). No API keys, fully static.

### Frontmatter

```yaml
---
date: 2026-08-01 15:30
place: A café by the Xuhui riverfront  # display text
lng: 121.48             # coords (system per crs)
lat: 31.16
crs: gcj02              # wgs84 (default) | gcj02 (Amap/Baidu → auto-converted to WGS-84)
region: shanghai        # optional; probed from lng/lat bbox when omitted
---
```

- `lng`/`lat` must be a pair; out-of-range values are ignored with a warning.
- `crs: gcj02` is converted at parse time by `shared/gcj02.py` (ported from
  vine's maps-cli; verified against `121.48,31.16 → 121.475504,31.161994`).
- Region bbox probing falls back to `default_region`.
- Marker emoji is derived from tags via the configured `tag_emoji` table (no
  `mark` field); `film → 🎬`, `food → 🍽️`. Moments whose tags match no entry
  fall into the default `其他` bucket, whose marker emoji comes from a
  separate `other_emoji` config key (independent of `tag_emoji._other`, which
  stays reserved for a literal `_other` tag). The map's category checkbox
  label uses the same emoji (`📌 其他`).

### Rendering

- **Timeline**: geo moments show a `📍 place` + emoji **button** that opens the
  same popup dialog as the detail page (no navigation to the map page); the
  header row shows `📚 Archive · [map icon] Map` and an `All tags`
  `<details open>` panel below.
- **Detail**: a `📍` badge opens a **dialog** map (native `<dialog>` + backdrop)
  centred on the moment's marker (POI zoom). The widget is `import()`ed lazily
  and each open swaps in a fresh host element + destroys the previous instance
  (guards against duplicate maps / stacked attribution controls). The dialog
  logic lives in one shared module, `assets/js/moment-dialog.js`, used by both
  the detail and timeline pages (markers read the moment data from
  `data-map-toggle` buttons). The dialog stays robust against dead-button
  failure modes: the loading lock resets on dialog close (a mid-load close
  never strands later clicks), `import()` races a 15 s timeout so a hung CDN
  can't silently kill the button, an `isConnected` guard skips rendering into
  a host that was closed while loading, and a WebGL pre-check shows a clear
  message instead of a blank box when the browser has no WebGL.
- **Map page `/moments/map/`** (`on_post_build`): one map per page.
  - The widget is `import()`ed lazily with a 15 s timeout (like the dialog),
    so a CDN failure or a missing WebGL context shows a fallback in the
    canvas instead of killing the whole module — the category filters and
    the feed below stay functional.
  - Opens **focused on the most recent activity** (latest cluster coords,
    zoom ≥ 13) so the map is never lost; region switching re-focuses the new
    region's latest activity.
  - Region buttons (only regions with moments; `label` display names),
    switching swaps the basemap via `setBasemap` + that region's markers.
  - Repeated coordinates are **clustered** (coords floored to `precision`); a
    merged marker shows `×N` + the latest emoji; its popup tabs the most recent
    `popup_max` moments (pure-CSS radio) and expands **all** same-coords
    moments in place via a `<details>` toggle.
  - Each region renders its most recent `region_limit` moments by default; a
    `Load all` button loads the rest.
  - **Category filter**: every geo moment gets a category — the first tag in
    the configured `tag_emoji` table, else a default `Other` bucket. Checkboxes
    (all on by default) filter markers + the list client-side; a merged marker
    whose remaining items drop to one is rebuilt from that item (re-centering
    on its precise coords) so labels/counts/popups always match the filtered
    view.
  - Below the map an **All Timeline feed** (`moment_list`, newest first)
    lists EVERY geo moment across all regions — full rendered content
    (`.moment-entry` markup from moment.css, thumbnails capped at 150px like
    the timeline; glightbox is injected on this generated page like the
    real-pipeline pages, so thumbnails open in a lightbox) plus structured
    metadata (restaurant/cinema name +
    rating stars, same `.moment-meta` block as the timeline), time link and
    `#tags` — filtered by the same category checkboxes (independent of the
    current region / load-all state). Marker popups show the name + rating
    too (single markers and cluster tabs/header). No geo/place badge: the
    location is already a marker on the map right above, and the timeline's
    clickable place button would be a dead control here.

### External resources

- Widget bundle + pmtiles + glyphs are served from the vine R2 bucket
  (`widget_js`/`widget_css` point at content-hashed files — update on vine
  release). The bundle externalizes react/maplibre/pmtiles as esm.sh URLs
  (~8 KB entry).
- CORS: the R2 allow-list must include the site origin and the dev server
  (`http://localhost:8000`); changing `SITE_URL` requires updating R2 CORS.

### Lifecycle notes

- `_parse_moment` reads geo fields only when `map.enabled`; geo is skipped
  entirely when disabled (zero regression).
- `_render_map_page` / `_build_map_region_data` / `_cluster_moments` build the
  clustered per-region marker data; templates `moment_map.html` and
  `moment_detail.html` host the widget scripts.
- `scripts/create_moment.py` supports `--tags`, images (`--image` auto-WebP +
  bucket upload, `--no-upload`), geo (`--place/--lng/--lat/--crs/--region`)
  and EXIF GPS extraction (`--image` fills `lng`/`lat` when absent;
  `--crs gcj02` prints the converted WGS-84 coords).
- **EXIF survives WebP optimization (verified 2026-08-22)**: `convert_to_webp`
  (`scripts/optimize_images.py`) reads `im.info["exif"]` and passes it to
  `save_kwargs["exif"]`, so Pillow writes the full original EXIF blob into the
  WebP EXIF chunk — Make / Model / DateTimeOriginal / GPS all survive the
  conversion (tested: JPEG → WebP round-trip keeps SONY / ILCE-7M4 /
  2026:08:01 15:30:00 / GPS IFD keys 1-4). `create_moment.py` reads GPS from
  the **source** image before conversion, so future camera/date extraction
  (Phase 3 Multi-Image Gallery) can equally read the source at creation time
  — zero new dependencies (Pillow `getexif()` + `get_ifd(0x8825)`), no need
  to read back from the bucket WebP.
