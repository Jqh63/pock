#!/usr/bin/env python3
"""Covoiturage : l'historique ne perd rien sans accord.

Avant 2026-12-24, la 21e sortie effaçait la plus ancienne et « Vider
l'historique » effaçait tout sans confirmation, sync comprise.
Usage: python3 tests/covoit-cases.py [repo_dir]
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
    pg = b.new_context().new_page()
    pg.route("**/*", lambda r: r.abort() if "example.com" in r.request.url else r.continue_())
    dialogs, accept = [], [False]
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept() if accept[0] else d.dismiss()))
    stored = lambda: pg.evaluate("JSON.parse(localStorage.getItem('pock-covoit-history') || '[]').map(h => h.km)")
    pg.goto(f"file://{repo}/covoiturage-rando.html")
    pg.evaluate("""() => localStorage.setItem('pock-covoit-history', JSON.stringify(
        Array.from({length: 20}, (_, i) => ({km: 100 + i, participants: 8, drivers: 2, passengers: 6, perPerson: 8, reimbPerDriver: 30, surplus: 4, date: '01/12/2026'}))))""")
    pg.reload()
    for sel, v in (("#inKm", "60"), ("#inPart", "11"), ("#inDriv", "3")):
        pg.fill(sel, v)
    pg.click(".btn-primary"); pg.click(".save-btn")
    k = stored()
    check("1 21e sortie : les 20 autres sont gardées", k == [60] + list(range(100, 120)), k)
    n = pg.locator(".history-item").count()
    check("2 les 21 sorties sont affichées", n == 21, n)

    pg.click(".history-clear")
    check("3 vider puis annuler : demande, rien d'effacé", len(dialogs) == 1 and "21 sorties" in dialogs[0] and len(stored()) == 21, (dialogs, len(stored())))
    check("4 sans sync : pas de mention des autres appareils", bool(dialogs) and "autres appareils" not in dialogs[0], dialogs)

    pg.evaluate("""k => { localStorage.setItem('pock-covoit-history', JSON.stringify([k]));
        localStorage.setItem('pock-sync-url','https://sync.example.com'); localStorage.setItem('pock-sync-token','x'); }""",
        {"km": 42, "participants": 4, "drivers": 1, "passengers": 3, "perPerson": 4, "reimbPerDriver": 13, "surplus": 3, "date": "02/12/2026"})
    pg.reload(); dialogs.clear(); accept[0] = True
    pg.click(".history-clear")
    check("5 sync active : le message prévient", bool(dialogs) and "autres appareils" in dialogs[0] and "la sortie" in dialogs[0], dialogs)
    check("6 confirmé : historique vidé", stored() == [], stored())
    b.close()

print("PASS" if not fails else f"FAIL ({len(fails)}) : {', '.join(fails)}")
sys.exit(0 if not fails else 1)
