# Rogue Trader Portal

Für die Bereitstellung auf Akamai Linode siehe [Akamai-Deployment](docs/deployment-akamai.md).

[![CI](https://github.com/DevilsDoener/RogueTrader/actions/workflows/ci.yml/badge.svg)](https://github.com/DevilsDoener/RogueTrader/actions/workflows/ci.yml)

A self-hosted Django portal for a private Rogue Trader game group: a
read-only, searchable wiki of the rulebook, isolated per-user character
sheets, and one shared ship sheet, the sheets rendered as pixel-aligned
overlays on the original character-sheet artwork.

## Documentation

Start at **[`AGENTS.md`](AGENTS.md)** — the binding entry point. It defines the
document precedence, who owns which subject, and the test duties. The active
subject documents are:

- **Wiki chapters — list, reading order, URL slug, grouping:** [`wiki/manifest.py`](wiki/manifest.py)
- **Wiki quick-access links ("Quick Links"):** `QUICK_LINKS` in [`wiki/manifest.py`](wiki/manifest.py)
- **Rule shortcuts on the Kommandobrücke ("Regel-Shortcuts"):** `DASHBOARD_SHORTCUTS` in [`wiki/manifest.py`](wiki/manifest.py)
- **Sheet field & overlay conventions:** [`docs/charakterbogen-feld-anforderungen.md`](docs/charakterbogen-feld-anforderungen.md)
- **Layout format (sections, templates, coordinates):** [`docs/sheet-layout.md`](docs/sheet-layout.md)
- **Calibration, fixtures, manifest:** [`docs/sheet-calibration.md`](docs/sheet-calibration.md)
- **Shared characteristics:** [`docs/characteristic-sync.md`](docs/characteristic-sync.md)
- **Computed movement fields:** [`docs/movement-calculation.md`](docs/movement-calculation.md)
- **Skill-checkbox row mapping (resolved, migration 0007):** [`docs/checkbox-row-mapping.md`](docs/checkbox-row-mapping.md)
- **Operations (Proxmox deployment, backups, restores, account recovery, security headers, login protection):** [`docs/operations.md`](docs/operations.md)
- **CI:** the [CI](#ci) section below

The original design spec and implementation plans were removed from the tree
(they remain in the git history, e.g. `git log -- docs/superpowers`). They are
**history**: useful for *why* a decision was made, never authoritative for what
is true now.

## Wiki

The rulebook lives as Markdown under `content/`, one file per book chapter.
There is no database table behind it: the whole corpus is parsed once at
process start into an immutable in-memory tree, so requests never touch disk.

- **The chapter list is `wiki/manifest.py`** — file names, reading order, each
  chapter's URL slug, Roman numeral and its band on the overview page. That is the only
  place to add or reorder a chapter. `WIKI_CONTENT_ALLOWLIST` still overrides
  the list from the environment, but nothing needs to set it.
- **Structure comes from the headings, not from the file layout.** A chapter is
  parsed into a heading tree; the first `#` is the chapter title and every
  later heading becomes a navigable section, whatever its level. Chapters whose
  sub-sections are written as `#` rather than `##` therefore still break apart
  properly.
- **Markdown is rendered defensively** (`wiki/markdown.py`): markdown-it-py with
  raw HTML switched off, then the nh3 sanitizer against a small allowlist of
  tags, attributes and link protocols.
- **Every heading is linkable.** Anchors are derived from the heading text and,
  where a heading repeats, qualified with its parent — so reordering content
  does not move someone's bookmark. The anchor is written by the template, so
  no `id` attribute passes through the nh3 sanitizer.
- **Each chapter page carries its outline as a menu** beside the article,
  sticky and scrolling on its own, with sub-sections folded away until asked
  for. A section whose children are really a glossary renders as a compact
  index instead of a very long list.
- **Tables** keep the column alignment declared in the Markdown, and a table
  too wide for the column scrolls inside its own container rather than pushing
  the page sideways.
- **Search** is in-memory and covers every section. The book is English while
  the interface is German, so a curated alias table maps the German terms a
  group actually says onto the English text; all query terms must still occur
  in the same section. Term frequency saturates, so a long section cannot win
  a word by repeating it, and chapters that are navigation rather than rules
  (the page index, the foreword) carry less weight.
- **Auspex, the command palette.** `Ctrl`/`Cmd`+`K`, or `/` outside a text
  field, opens it on any portal page; so does a click or a typed character in
  the top-bar search field (tabbing onto that field alone does not).
  It fills from `GET /search/suggest/` (`wiki/suggest.py`) as you type with
  matching chapters, sections and full-text hits, is fully keyboard-driven
  (arrow keys, `Enter`, `Esc`), and shows the recently read chapters while the
  field is empty. `Enter` without a highlighted suggestion runs the full-text
  search. The client is `static/js/auspex.js`.
- **The Bibliothek (`/wiki/`)** groups the chapters into the bands Front Matter,
  Chapters and Appendix. Each `ChapterEntry` in `wiki/manifest.py` declares its
  own `numeral` and `band` (`WikiRepository.library_bands` in `wiki/content.py`
  only groups the cards per band, in the order of `BANDS`); every numbered
  chapter shares the Chapters band. Typing in its filter narrows the cards live
  (`static/js/wiki-library.js`; the case and `ss` folding and the
  all-words matching it shares with the chapter outline filter live in
  `static/js/wiki-text.js`), marks the matching sections (level-2 ones
  included), and bands without a match disappear.
  The "Quick Links" chips come from `QUICK_LINKS` in
  `wiki/manifest.py` (the partial is `wiki/templates/wiki/_quick_links.html`);
  edit that tuple to change them. The Kommandobrücke (`/dashboard/`) carries no
  chapter list; next to the search and the caller's own characters it shows the
  grouped "Regel-Shortcuts" from `DASHBOARD_SHORTCUTS` in the same file (group
  title, icon key, `QuickLink`s). Both tuples are checked against the real
  corpus by `wiki/tests/test_navigation_data.py`; a link whose target is missing
  is dropped rather than shown dead. "Weiterlesen" lists the places you last
  read. That history (also shown in the empty palette) is kept **only in the
  browser's `localStorage`** (key `rt-wiki-recent`, `static/js/wiki-recent.js`):
  nothing is stored server-side, so it is per browser and gone when site data
  is cleared.
- **Search results** (`/search/`) show the best matches and can be narrowed
  to one chapter with the facets, i.e. `?kapitel=<slug>`; an unknown or
  hit-less slug is ignored.
- **Reading navigation on chapter pages.** The left navigation lists the
  chapter tree (`wiki/context_processors.py`) with the current chapter marked.
  The outline beside the article has its own filter and follows the reader as
  the page scrolls, a progress bar shows how far the chapter is read, and a
  chapter opened from a search (`?q=`) highlights the hits until the query is
  removed. "Nach oben" returns to the top.
- **Transcription bookkeeping is hidden from readers.** Several chapters end
  with PDF page audits left in the Markdown on purpose; they are filtered out
  at parse time, so the files keep the audit trail while the wiki does not show
  it. The patterns are `WIKI_EDITORIAL_SECTION_PATTERNS` in `config/settings.py`.

`manage.py check` validates the content tree: a missing or unreadable chapter
is an error, and a Markdown file under the content root that no chapter serves
is a warning. With `WIKI_STRICT_CONTENT` enabled — it is, in the container —
the process refuses to boot when no chapter loads at all, rather than coming up
and serving an empty wiki.

## Background assets

`sheets/static/sheets/images/character-page-1.webp`,
`character-page-2.webp`, and `ship-page.webp` are extracted by
`tools/extract_sheet_assets.py`: the two character pages from the separate
two-page `Rogue Trader Character Sheet.pdf` (pages 1 and 2), the ship sheet
from page 403 of the core rulebook PDF (see
[`docs/sheet-calibration.md`](docs/sheet-calibration.md)). The ship page is
rotated to landscape for display; the two character pages keep their
original portrait orientation. No other artwork on any page is interactive.

The editable layout source is `sheets/layouts/*.json`;
`.venv/Scripts/python.exe -m sheets.layout` compiles it into the flat
`sheets/data/*.json` schemas the application, the calibration tests and the
tools read. Those schemas define, per page, the stable field IDs, the
`text`/`checkbox` types, each field's position and size as percentages of that
page's original image, and the explicit presentation metadata — so overlays
stay pixel-aligned with the artwork at every zoom level and canvas width. The
schemas and the pinned expectations in `sheets/tests/` are the only source of
truth for how many fields exist and where they sit; never a number in prose.

Field IDs are persistent data keys and stay in their declared order. Moving or
restyling a field is free; renaming its `id` requires a dedicated data
migration.

## Sheet viewer behaviour

Each point links to the document that specifies it.

- **Zoom:** the toolbar offers 30 %–100 % in 10 % steps (default 100 %,
  remembered per browser). The level is combined with fit-to-column-width into
  a single `transform: scale()` on `.sheet-canvas`, so the artwork and every
  field move as one unit and cannot drift apart. There is no pan mode; pages
  scroll with the document. Without JavaScript the canvas falls back to a
  fluid full-width render ([`docs/sheet-calibration.md`](docs/sheet-calibration.md)).
- **Checked state:** square checkboxes draw a black X, advance pips and the
  ship's round weapon markings a filled black circle; an unchecked control
  draws nothing, so the printed sheet looks untouched
  ([`docs/charakterbogen-feld-anforderungen.md`](docs/charakterbogen-feld-anforderungen.md)).
- **Shared characteristics:** the nine characteristic values and their advance
  pips are one field across character pages 1 and 2
  ([`docs/characteristic-sync.md`](docs/characteristic-sync.md)).
- **Computed movement:** Half Move is the only input; Full Move, Charge and Run
  are read-only and calculated server-side, with a live browser preview
  ([`docs/movement-calculation.md`](docs/movement-calculation.md)).
- **Numeric fields:** the ship's resource/capacity fields and the character
  values accept only empty input or non-negative integers
  ([`docs/sheet-layout.md`](docs/sheet-layout.md)).
- **Concurrency and history:** every field edit is versioned; a conflicting
  edit opens the conflict panel instead of overwriting. Every field change of a
  character or the ship is written to the append-only `SheetChange` log; the
  ship's is browsable under `/ships/<id>/history/`.

## Local setup

```powershell
py -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python -m playwright install chromium
New-Item -ItemType Directory -Force data   # the SQLite file's folder (git-ignored)
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py bootstrap_admin --username <admin-username>
.\.venv\Scripts\python manage.py runserver
```

`requirements.txt` holds what the app needs at runtime (it is all the Docker
image installs); `requirements-dev.txt` adds the test and tooling packages
(pytest, pytest-django, Playwright, Pillow, Ruff). Both are hash-pinned lock files
compiled from `requirements.in` and `requirements-dev.in` with pip-tools
(`pip-compile --generate-hashes --strip-extras`, under Python 3.13 like the
image); recompile `requirements.txt` first, since the dev lock is
constrained by it.

These direct `manage.py` commands do not read `.env` — it is consumed by
Docker Compose only. Nothing extra is needed for the wiki:
`WIKI_CONTENT_ROOT` defaults to this checkout's own `content/` directory, and
the Compose deployment overrides it to the read-only mount point. For a
Compose deployment, copy `.env.example` to `.env`, edit its deployment
values, and follow [`docs/operations.md`](docs/operations.md). In the Docker
deployment only `content/` (never the whole repository) is mounted read-only
into the container, at `/content/wiki` — see `compose.yaml`.

The corpus is parsed once at process start and held in memory, so **editing a
Markdown file under `content/` requires a server restart** to take effect;
`runserver`'s autoreloader watches Python files only.

Every account is admin-created (`bootstrap_admin` creates the first one);
there is no self-registration. A newly-created account gets a temporary
password and must set its own password on first login.

Usernames are ASCII letters, digits and `@ . + - _` and unique ignoring case
(`Alice` is taken once `alice` exists). Behind a reverse proxy, set
`TRUSTED_PROXY_IPS` (see [`docs/operations.md`](docs/operations.md) section 2);
otherwise the login throttle cannot tell clients apart behind the proxy
(it then skips its per-address counter; see section 11 there).

Every response carries a strict `Content-Security-Policy` and a
`Permissions-Policy` (`config/security_headers.py`; what the proxy must leave
alone is in [`docs/operations.md`](docs/operations.md) section 3). Scripts and
stylesheets load only from the portal's own files under `/static/`, there is no
inline script and no third-party origin; the only inline styling is the
per-element `style` attribute that positions the sheet fields. A new page
therefore has to put its JavaScript in a file under `static/js/` or
`sheets/static/sheets/`; `core/tests/test_security_headers.py` fails on an
inline `<script>`, an `on...=` handler or a `<style>` block, and
`tests/e2e/test_csp.py` fails on any blocked resource. The production-only
requirements (strong `DJANGO_SECRET_KEY`, explicit `DJANGO_ALLOWED_HOSTS`, the
opt-in HSTS switches) are in `.env.example` and
[`docs/operations.md`](docs/operations.md) sections 3 and 4.

## Running the acceptance suite

All commands below assume the project's own `.venv`
(`.\.venv\Scripts\python`) and must be run from Git Bash or plain
PowerShell -- not WSL, which cannot resolve this checkout's git worktree
layout.

```powershell
# Full automated suite: unit, integration, end-to-end (Playwright/Chromium),
# and deterministic visual-regression tests.
.\.venv\Scripts\python -m pytest -q

# Single app while iterating (accounts | core | sheets | wiki).
.\.venv\Scripts\python -m pytest -q sheets/tests

# Lint (Ruff; configuration in ruff.toml). Must end with "All checks passed!".
# Linter only -- the codebase is not auto-formatted, so do not run `ruff format`.
.\.venv\Scripts\python -m ruff check .

# Generated schemas are in sync with the layout sources.
.\.venv\Scripts\python -m sheets.layout --check

# Django system checks, including the wiki content tree.
.\.venv\Scripts\python manage.py check

# No model change without a migration (CI runs this too). It reads the
# migration history from the database; DATABASE_PATH may point at a scratch file.
.\.venv\Scripts\python manage.py makemigrations --check --dry-run

# Production-shaped Django deployment check (run with DJANGO_DEBUG=false
# and the other production env vars from .env.example set).
.\.venv\Scripts\python manage.py check --deploy

# Validate the Compose file (env interpolation, the fail-fast
# DJANGO_ALLOWED_HOSTS contract, volumes/ports) without needing a Docker
# daemon.
docker compose config

# Full clean-container round trip (requires a running Docker daemon).
docker compose build --no-cache
docker compose up -d
docker compose exec portal python manage.py migrate --check
docker compose exec portal python manage.py check --deploy
Invoke-RestMethod http://127.0.0.1:8000/healthz/
docker compose logs --no-color portal
```

Per-app suites live in `accounts/tests/`, `core/tests/`, `sheets/tests/`,
`wiki/tests/` and `network/tests/`; the browser tests live in `tests/e2e/` and their latest
captured renders in `tests/visual/`. Run the app you touched while iterating (or
`pytest -m "not e2e"` for everything but the browser tests) and the full suite
before a build, a push, or calling the work done.

`tests/e2e/test_complete_journey.py` drives one continuous, real end-to-end
session (bootstrap admin, create and force-change two users' passwords,
private characters, mutual invisibility, read-only admin visibility,
shared-ship editing and conflict resolution, wiki search, and persistence
across a simulated restart) against a real headless Chromium browser and a
real HTTP server. `tests/e2e/test_visual_regression.py` compares each
sheet page's rendered canvas against its extracted background image
(`tests/visual/*.png` are the latest captured renders, rewritten on every run and
not tracked in git)
and checks that every schema field -- checkboxes specifically included --
stays correctly positioned inside the scaled canvas at the minimum and wide
supported desktop sizes. `tests/e2e/test_sheet_zoom.py` covers the zoom
controller.

Two wiki suites guard things a green unit test would otherwise miss:
`wiki/tests/test_corpus_invariants.py` runs against the real book — anchors
unique per chapter, every chapter navigable, no section grown back into an
unnavigable monolith — and `wiki/tests/test_content_language.py` measures the
text the wiki actually *serves*, so a chapter cannot quietly revert to German
and an encoding mistake cannot creep back in.

## CI

GitHub Actions (`.github/workflows/`) runs on every push to and pull request
against `main`; a newer run for the same ref cancels the older one, and every
job has read-only repository access. Actions are pinned by commit SHA.

| Job | What it does |
|---|---|
| **Lint** | `ruff check .` on Python 3.12, after a hash-checked install of both lock files (`pip install --require-hashes -r requirements.txt -r requirements-dev.txt`). |
| **Test** (Python 3.12 and 3.13) | The same hash-checked install, Chromium via `playwright install --with-deps`, then the full `pytest -q` (unit, integration, Playwright end-to-end, visual regression), `python -m sheets.layout --check`, `manage.py check` and `manage.py makemigrations --check --dry-run`. 3.12 is the development interpreter, 3.13 the one in the Docker image. If a test fails, the renders in `tests/visual/` are uploaded as an artifact. |
| **Docker image** | Builds the image, starts it the production way (`DJANGO_DEBUG=false`, read-only root filesystem, no capabilities, a throwaway secret key generated in the job) and waits for `/healthz/` to return 200. |

`.github/workflows/security.yml` runs `pip-audit` against both lock files every
Monday (and on demand) and fails on any known vulnerability.

Dependabot (`.github/dependabot.yml`) updates the pinned actions and the
digest-pinned base image weekly. It does **not** manage the Python locks:
`requirements-dev.txt` is layered on `requirements.txt` with `-c`, and
Dependabot cannot regenerate that hash-locked pair consistently. Refresh them by
hand with `pip-compile` as described under *Local setup*, and let the weekly
`pip-audit` run tell you when that is due.

### Reproducing the CI run locally

The test job is Linux, so a Windows-only pass proves less than it seems (POSIX
file modes, path separators, a non-root user). The image below is Playwright's
own Linux image for the locked version, Python 3.12 like the CI job. It runs
as a non-root user, like a GitHub runner, and works on a copy so nothing is
written into the checkout. From the repository root in Git Bash (adjust the
Playwright tag if `requirements-dev.txt` pins another version):

```bash
MSYS_NO_PATHCONV=1 docker run --rm --ipc=host --user 1001:1001 \
  -e HOME=/tmp/home -e PATH=/tmp/home/.local/bin:/usr/local/bin:/usr/bin:/bin \
  -e DATABASE_PATH=/tmp/check.sqlite3 \
  -v "$PWD:/src:ro" mcr.microsoft.com/playwright/python:v1.62.0-noble bash -c '
    set -e; mkdir -p /tmp/work $HOME && cd /tmp/work
    tar -C /src --exclude=.venv --exclude=.git --exclude=.worktrees --exclude=tmp -cf - . | tar -xf -
    pip install -q --user --require-hashes -r requirements.txt -r requirements-dev.txt
    python -m playwright install chromium
    ruff check . && python -m pytest -q \
      && python -m sheets.layout --check && python manage.py check \
      && python manage.py makemigrations --check --dry-run'
```

The Docker job can be reproduced with `docker build .` followed by the `docker
run` and `curl http://localhost:8000/healthz/` steps from `ci.yml`.

## Manual acceptance checklist

> ### ⚠️ MUST DO FIRST: re-verify the checkboxes by eye
>
> **Before this portal is used for a real game session, a human must sit
> down with both character pages and the ship page and check every single
> printed checkbox and marking circle against its overlay control.**
>
> This is not routine caution — checkbox rendering broke **four separate
> times** during development, each time in a different way, and each time
> it was invisible to the test suite that was green at that moment:
>
> 1. **Coordinate calibration** — whole regions of checkboxes were
>    mapped to the wrong printed rows because of a wrong row-pitch constant.
>    Two rounds of fixes were needed. All structural tests passed throughout.
> 2. **Global CSS leak** — a generic `input[type=checkbox]` rule in
>    the new site-wide stylesheet resized every sheet checkbox, breaking the
>    pixel geometry.
> 3. **Idle appearance** — unchecked checkboxes rendered as large
>    solid grey squares covering the printed artwork, because Chromium's
>    native unchecked control fills a box stretched to the schema
>    rectangle's size.
> 4. **Missing coverage** — the *checked* state and the
>    admin read-only view had no visual test at all, on any page.
>
> All four are fixed and now have automated coverage. But the pattern is
> clear: this is the part of the system where "the tests are green" has
> repeatedly failed to mean "it looks right on the page". The automated
> checks verify position and idle appearance; they cannot tell you that a
> control sits on *the checkbox a player expects to tick*.
>
> **What to actually check**, per page (1, 2, ship), at representative wide
> and narrow content widths and at several zoom levels while scrolling the
> document vertically:
> - Every printed circle/square has exactly one control on it — none missed,
>   none doubled up, none shifted to a neighbour.
> - Ticking a box marks *that* box, not the one above/below/beside it.
> - An unticked box adds no visible chrome — the printed artwork looks
>   exactly as it does with the overlay disabled.
> - The dense repeating grids deserve the most scrutiny: the Skills table's
>   Basic/Trained/+10%/+20% columns, the 4-pip "Adv. Taken" rows under each
>   characteristic, and the ship's weapon-table location circles
>   (Dorsal/Prow/Keel/Port/Starboard). These were all placed from measured
>   grid pitches — one wrong constant silently shifts an entire block.
>
> The persistent skill-checkbox IDs on page 1 once named the wrong printed row
> in two blocks; migration 0007 realigned them. If a skill box still seems to
> belong to a neighbouring row, compare with
> [`docs/checkbox-row-mapping.md`](docs/checkbox-row-mapping.md) before
> reporting it.

The acceptance checklist has three explicit categories. Items marked
**automated** are covered by the Playwright suite above. Items marked
**verified-host** were rehearsed on a real Docker host. Items marked **manual**
still require physical-device acceptance by a person.

1. **[automated]** Bootstrap an admin and create two normal accounts.
2. **[automated]** Create multiple characters on both accounts and confirm
   mutual invisibility.
3. **[automated]** As the admin, view every character read-only and
   confirm mutation/delete attempts on someone else's character fail.
4. **[automated]** Edit the shared ship from both accounts; confirm the
   audit history and the same-field conflict dialog.
5. **[automated]** Browse a wiki chapter's outline and confirm search finds
   a section and lands on it.
6. **[automated]** Open the Auspex palette with `Ctrl`+`K` or `/`, follow a
   suggestion with the arrow keys and `Enter`, and confirm `Esc` returns
   focus to where the reader was.
7. **[manual, desktop acceptance]** In supported desktop browsers at widths
   from 1024 px, and across the 30–100 % zoom range: confirm every
   printed line, value box, and checkbox/marking circle has exactly one
   aligned control sitting on it, that every other mark on the page
   (borders, decorative art, static labels) is inert (does not respond to
   click or focus), that the ship page reads upright in landscape, and
   that normal vertical scrolling feels natural and no page creates
   horizontal document overflow.
8. **[manual, wiki]** Read a dense chapter end to end: the outline menu
   reaches every section, a search result lands below the sticky bars rather
   than behind them, and no table pushes the page sideways.
9. **[verified-host, 2026-08-23]** Clean-container persistence rehearsal: an
   isolated Compose project with a disposable volume was rebuilt from a
   clean image and forcibly recreated; account, character, and ship data
   remained intact. On a fresh volume, follow the documented explicit
   `manage.py migrate` step after first boot/deploy before using the app.
10. **[verified-host, 2026-08-23]** Backup-and-restore rehearsal: against
    disposable test data, `scripts/backup.ps1` created a manifest and passed
    SQLite integrity checking; `scripts/restore.ps1` restored the expected
    pre-backup state and the application data passed integrity checking.

The 2026-08-23 rehearsal used an isolated Compose project and disposable
volume; the existing port-8000 container and its data were not touched.
Production deployments still require the documented explicit migration step
after first boot/deploy.
