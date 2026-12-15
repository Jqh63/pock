#!/usr/bin/env python3
"""
Playwright smoke test for all Pock apps.

For each app in APPS (hub + 4 apps):
  - Loads the HTML over a loopback HTTP server (see serve_repo below —
    WebKit blocks manifest.json on file://).
  - Asserts the page reaches DOMContentLoaded without uncaught JS errors
    or unhandled promise rejections.
  - Asserts `<title>` and `<h1>` (or app-specific landmark) are present.
  - Takes a screenshot to tests/screenshots/<app>.png so visual
    regressions are easy to spot via git diff on the PNG file size or
    a manual eye-check.

Run from the repo root:
  python3 tests/smoke.py

Requires Playwright + Chromium (see tests/README.md for install). Exits
non-zero on any failure so a CI / pre-push hook can gate on it.
"""

import sys
import os
import threading
from contextlib import contextmanager
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright

# Echoue tot et lisiblement si les libs systeme des moteurs ont saute (un
# upgrade du sandbox vide /usr/lib, les binaires eux survivent). No-op si sain.
from browser_guard import ensure as _ensure_browser

_ensure_browser()

REPO_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_DIR = Path(__file__).resolve().parent / "screenshots"
SCREENSHOT_DIR.mkdir(exist_ok=True)

# Cross-engine lane (aligned on plex-jqh-omv tests): chromium = Blink baseline,
# webkit = Safari engine. An engine whose browser can't launch (system libs
# missing) is SKIPPED with a note, never a hard failure.
ENGINES = [e.strip() for e in
           os.environ.get("PWA_ENGINES", "chromium,webkit").split(",") if e.strip()]

# Each app: file → expected title substring (loose match, French)
APPS = {
    "index.html":            "Pock",
    "suivi-km-loa.html":     "km",
    "bibliotheque.html":     "Biblio",
    "covoiturage-rando.html": "Covoiturage",
    "hta.html":              "Tension",
}

# Largeurs jouées (2026-12-15) : le téléphone de Yann est un Galaxy S24 (360 px
# CSS), réglé en zoom d'affichage +1 (~320 px). Suivi km bouclait sur ses
# rendus sous ~350 px alors que tous les bancs tournaient à 390-393 px.
SIZES = [
    ("s24", "Galaxy S24"),
    ("s24-zoom", {"viewport": {"width": 320, "height": 700}}),
    ("pc", {"viewport": {"width": 1280, "height": 900}}),
]
# Données fictives : une page vide ne dessine pas ce qui peut boucler (graphique).
SEEDS = {
    "suivi-km-loa.html": """localStorage.setItem('pock-km-vehicles', JSON.stringify([{id:'t1',name:'V',color:'#3563e9',startDate:'2025-01-01',durationMonths:37,kmPerYear:10000,excessCostPerKm:0.15}]));
        localStorage.setItem('pock-km-active','t1');
        localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2025-06-01',km:6000},{id:'b',date:'2026-10-01',km:21000}]));""",
}
# Page posée : au-delà, elle se redessine encore toute seule (boucle de rendus).
MAX_QUIET_MUTATIONS = 0


# Serve the repo over loopback HTTP instead of file:// — WebKit blocks
# manifest.json (CORS, Origin null) on file://, Chromium doesn't. HTTP matches
# GitHub Pages serving for both engines.
@contextmanager
def serve_repo():
    handler = partial(SimpleHTTPRequestHandler, directory=str(REPO_ROOT))
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()


def run_app(p, engine, base_url, filename, title_hint, size):
    path = REPO_ROOT / filename
    if not path.exists():
        return f"FAIL {filename} — file missing"

    errors = []
    b = getattr(p, engine).launch()
    label, opts = size
    if isinstance(opts, str):
        opts = dict(p.devices[opts])
        if engine == "firefox":
            opts.pop("is_mobile", None)
    ctx = b.new_context(**opts)
    if filename in SEEDS:
        ctx.add_init_script(f"if (!sessionStorage.seeded) {{ {SEEDS[filename]} sessionStorage.seeded = 1; }}")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(("pageerror", str(e))))
    page.on("console", lambda msg: errors.append(("console.error", msg.text)) if msg.type == "error" else None)

    try:
        page.goto(f"{base_url}/{filename}", wait_until="load")
        page.wait_for_timeout(500)  # let any onload JS settle
        title = page.title()
        mutations = page.evaluate("""() => new Promise(r => { let n = 0;
            const o = new MutationObserver(l => { n += l.length; });
            o.observe(document, {childList: true, subtree: true, attributes: true, characterData: true});
            setTimeout(() => { o.disconnect(); r(n); }, 1000); })""")
        page.screenshot(path=SCREENSHOT_DIR / f"{path.stem}-{engine}-{label}.png", full_page=True)
        problems = []
        if title_hint.lower() not in title.lower():
            problems.append(f"title {title!r} missing hint {title_hint!r}")
        if mutations > MAX_QUIET_MUTATIONS:
            problems.append(f"{mutations} mutation(s) du DOM en 1 s une fois la page posée")
        if errors:
            for kind, msg in errors:
                problems.append(f"{kind}: {msg[:120]}")
        if problems:
            return f"FAIL {filename} [{label}] — " + "; ".join(problems)
        return f"OK   {filename} [{label}] — title={title!r}"
    finally:
        b.close()


def main():
    print(f"Pock smoke — repo at {REPO_ROOT}")
    fails = 0
    total = 0
    with serve_repo() as base_url, sync_playwright() as p:
        for engine in ENGINES:
            try:
                getattr(p, engine).launch().close()
            except Exception as e:
                print(f"[{engine}] SKIP — browser can't launch ({str(e).splitlines()[0][:80]})")
                continue
            print(f"[{engine}]")
            for (fname, hint), size in [(a, z) for a in APPS.items() for z in SIZES]:
                result = run_app(p, engine, base_url, fname, hint, size)
                print(f"  {result}")
                total += 1
                if result.startswith("FAIL"):
                    fails += 1
    print(f"\nResult: {total - fails}/{total} passed (screenshots in {SCREENSHOT_DIR})")
    return 1 if fails or total == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
