#!/usr/bin/env python3
"""Accueil : le sous-titre dit où vivent vraiment les données, une seule liste d'apps.

Avant 2026-12-24, l'accueil et la Bibliothèque affichaient « données dans le
navigateur » / « stockées localement » même avec la sync activée.
Usage: python3 tests/hub-cases.py [repo_dir]
"""
import os, sys
from playwright.sync_api import sync_playwright
from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(name, cond, got):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — obtenu : {got}"))
    if not cond:
        fails.append(name)


with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()
    pg = b.new_context(viewport={"width": 320, "height": 700}).new_page()
    pg.route("**/*", lambda r: r.abort() if "example.com" in r.request.url else r.continue_())
    hub, biblio = f"file://{repo}/index.html", f"file://{repo}/bibliotheque.html"

    pg.goto(hub)
    t = pg.inner_text(".tagline")
    check("1 sans sync : « stockées localement »", "stockées localement" in t, t)
    n = pg.evaluate("[document.querySelectorAll('.cards').length, document.querySelectorAll('.cards a.card').length]")
    check("2 une seule liste, 4 apps", n == [1, 4], n)
    w = pg.evaluate("document.documentElement.scrollWidth")
    check("3 pas de débordement à 320 px", w <= 320, w)

    pg.evaluate("localStorage.setItem('pock-sync-url','https://sync.example.com'); localStorage.setItem('pock-sync-token','x')")
    pg.reload()
    t = pg.inner_text(".tagline")
    check("4 sync configurée : le sous-titre le dit", "synchronisées" in t, t)
    pg.goto(biblio)
    t = pg.inner_text(".footer-text")
    check("5 sync configurée : le pied de la Bibliothèque le dit", "synchronisées" in t, t)

    pg.goto(hub)
    pg.click("#dataToggle")
    pg.click("#btnSyncDisable")
    t = pg.inner_text(".tagline")
    check("6 sync désactivée : sous-titre à jour sans recharger", "stockées localement" in t, t)
    b.close()

print("PASS" if not fails else f"FAIL ({len(fails)}) : {', '.join(fails)}")
sys.exit(0 if not fails else 1)
