# Pock tests

Lightweight Playwright smoke test suite. Validates that every Pock app
loads cleanly (no uncaught JS errors, no console errors), has its
expected title, and renders something paintable. Run it by hand while
working; on every pull request and on `main`, the GitHub Actions workflow
`.github/workflows/browser-tests.yml` plays every file of this folder on
chromium and webkit (a SKIP counts as a failure there). It reports, it does
not block. `.github/workflows/tests.yml` runs `sync/tests` and the pre-push bench.

## Layout

- `smoke.py` — entry point. Iterates over the hub + 4 apps, loads each over
  loopback HTTP, captures errors, screenshots to `screenshots/`.
- `km-cases.py` — real use cases of the km tracker (new car, fixed clock,
  Europe/Paris): thousands separator typed, reading just after midnight, no
  reading yet, return reading after contract end, allowance already exceeded,
  stale reading, small overrun, returned vehicle (archived: time stopped at the
  return date, read-only, return date checked, deletion confirmed by typing the
  name), screen order at 320 px (entry first, rare actions and returned vehicles
  at the bottom, dates never truncated). Checks every widget tells the same story.
  Single-engine. Run it after touching `suivi-km-loa.html`.
- `hta-cases.py` — real use cases of the blood-pressure app (fixed clock,
  Europe/Paris): a cycle in progress saved by the previous version is read back
  untouched (no key rewritten, nothing lost, still active), verdict level (high
  before low), protocol completeness (3 days × morning/evening × 3, not any 18),
  alert banner at ≥ 180/110, strict entry (integers, pulse 30-220, SYS ≤ DIA
  confirmed), confirmations before a loss, ghost cycle, guided-series timer on
  its end time (fast-forwarded clock), vibration, aria-live, rest noted in the
  report, thumb entry (focus on SYS, auto-advance, Enter), 44 px targets, AA
  contrast of the timer, next series in words, « finish and share » at 18/18,
  a cycle started in the evening (evening D1 → morning D4 is complete). Single-engine. Run it after touching `hta.html`.
- `hub-cases.py` — the hub tells where the data lives: subtitle « stockées
  localement » without sync, « synchronisées » with it, updated as soon as sync
  is disabled (same label in the library footer); one list with the 4 apps, no
  horizontal overflow at 320 px. Single-engine. Run it after touching `index.html`.
- `covoit-cases.py` — carpool history: a 21st trip drops none of the others,
  clearing asks first (cancel keeps everything, the message mentions the other
  devices when sync is on). Single-engine. Run it after touching
  `covoiturage-rando.html`.
- `update-safety.py` — a service worker update on a real local server: an
  untouched page reloads by itself, a page in use keeps its entry and offers
  « Nouvelle version · Recharger », the footer names the version actually
  running (no ✓ while the next one installs), a failed core file keeps the old
  version working offline until the next try, a failed icon does not block.
  Single-engine. Run it after touching `sw.js` or the top of `common.js`.
- `import-guard.py` — the entry guard of `common.js`: an import file or a
  shared sync blob whose raw-interpolated fields (`id`, `color`, `bg`, `date`,
  `startDate`, `km`) could break out of their JS string or HTML attribute is
  refused **before any write**; real app formats must still pass. Single-engine,
  like `km-anchor.py`. Run it after touching `common.js` import/sync code.
- `sync-guard-shape.py` — shape and depth guard of stored data (security scan
  2026-12-10): a value nested 100k deep is refused without an exception, a sync
  pull goes on after one app fails, and every app page still renders when its
  stored list is `x`, `"abc"`, `{"length":1}` or `[null]`; positive controls:
  realistic nesting passes, a sound blob is applied, legit data is shown.
  Single-engine. Run it after touching `pockUnsafeField`, `pockLoadList` or the
  pull loop of `common.js`.
- `sync-conflict.py` — two devices sharing the `km` blob of the real
  `sync/app.py` (in-process): concurrent entries, a delete on a stale device
  and a first sync with existing local data must all end merged, nothing
  lost. Run it after touching the sync code of `common.js` or `sync/app.py`.
- `sync-foreground.py` — a device left open sees the other device's entry when
  it comes back to the foreground (at most once per 30 s, never while a field is
  being edited), and a push that failed offline shows the « Pas encore
  synchronisé » banner, then goes out when the network returns. Run it with
  `sync-conflict.py`.
- `data-loss.py` — no data lost (km panel 2026-12-21): a page left open after a
  sync merge (reload skipped) saves without erasing the entry received from the
  other device, nor pushing that deletion; a write refused by a full quota is
  reported and not shown as saved; a sync merge failing halfway erases nothing;
  an invalid `returnedOn` still renders, a dangerous one is refused on import;
  import « merge » merges lists by `id`. Positive controls: scalar setting
  written as is, import « replace » replaces. Run it after touching the sync,
  import or storage code of `common.js` or `suivi-km-loa.html`.
- `contrast.py` — WCAG AA contrast of every app, **light and dark**, empty and
  populated with fictitious fixtures, plus a `color-scheme` pin (without it Chrome
  draws the date picker, selects and checkboxes light on a dark page). Single-engine
  (chromium). Run it after touching any colour, palette or `common.css`.
- `version-label.py` — the version label you SEE: parser of `common.js`
  (`pockVersionLabel`, transition `pock-vN` → dated, numeric order), the footer
  of the hub + 4 apps over http once the SW is active, the hub's État line, and
  the marks next to it: ✦ (update received < 24 h; none on a first visit, key
  kept out of export and sync), ✓ / ⟳ (compared with `sw.js` on the server,
  faked in-page: same / newer / offline / server behind), and their AA contrast
  in light and dark. Single-engine (chromium). Run it after touching `sw.js`'s
  cache name or the version code of `common.js`.
- `screenshots/` — output, gitignored. Re-generated on every run.
- `README.md` — this file.

## Run

```bash
python3 tests/smoke.py
```

Exits non-zero on any failure. Screenshots are written to
`tests/screenshots/<app>-<engine>.png`.

## Engines (cross-browser)

`smoke.py` runs every app on each engine in `PWA_ENGINES` (default
`chromium,webkit` — Blink baseline + the WebKit/Safari engine). An engine
whose browser can't launch (system libs missing) is **SKIPPED with a note**,
never a hard failure. `km-anchor.py` is single-engine: it uses the first
entry of `PWA_ENGINES` (default `chromium`).

```bash
PWA_ENGINES=chromium python3 tests/smoke.py   # Blink only
PWA_ENGINES=webkit   python3 tests/smoke.py   # Safari engine only
```

WebKit needs a heavy system-lib stack (root install). Pattern and setup
mirror `Jqh63/plex-jqh-omv/tests/README.md` § Engines.

## One-shot environment install

Requires Python 3.12+ plus Playwright with Chromium (and optionally WebKit):

```bash
python3 -m pip install --user playwright
python3 -m playwright install chromium webkit
```

The browser binaries live in `~/.cache/ms-playwright/` (~130 MB Chromium).

## Why a loopback HTTP server and not file://

`smoke.py` serves the repo over `http.server` on loopback. The suite used
`file://` until 2026-07-19, when the WebKit lane exposed the difference:
WebKit fetches `manifest.json` with CORS and blocks it on `file://`
(`Origin null`), while Chromium tolerates it. Loopback HTTP matches GitHub
Pages serving on both engines. `km-anchor.py` still uses `file://` (it
asserts DOM values only, no console-error capture).

## Extending

Add a new app:
1. Drop the file at the repo root (e.g. `notes.html`).
2. Add it to the `APPS` dict in `smoke.py` with a title substring.

Add deeper assertions (interaction, localStorage, multi-step flows):
inline in `smoke.py` after the `page.goto(...)` — keep it small enough
to read in one screen. If a single app accretes more than ~30 lines of
test, split it into a sibling file (`smoke_bibliotheque.py`) that
imports the same Playwright setup.

## Libs navigateur — rien à retenir

Chaque suite Playwright appelle `browser_guard.ensure()` à l'import. No-op quand
les moteurs sont sains (un `ldd`, quelques ms) et **idempotent** — plusieurs
appels dans un même process ne coûtent rien. Quand les libs système ont sauté
(les binaires survivent à un recreate du conteneur, leurs `.so` non), la suite
s'arrête tout de suite **avec la commande à taper**, au lieu de mourir en cours
de route dans du bruit d'éditeur de liens. `BROWSER_ENSURE_CMD` permet une
réparation automatique — le guard **re-vérifie** ensuite, il n'annonce jamais
« réparé » sur la foi d'un code de retour.

Banc : `python3 tests/browser-guard-selftest.py` (contrôle positif inclus — une
commande de réparation qui ne répare rien doit quand même échouer).
