#!/usr/bin/env python3
"""Garde de forme et de profondeur des données stockées (scan sécurité 2026-12-10).

F2 : une valeur imbriquée ~100k fois épuisait la pile du contrôle de champs
(`pockUnsafeField`) ; l'exception remontait jusqu'au pull de sync et bloquait
les apps suivantes. Attendu : refus sans exception, et une app en erreur
n'empêche pas le pull des autres.
F1 : une liste stockée mal formée (`x`, `"abc"`, `{"length":1}`, `[null]`)
empêchait la page de s'afficher. Attendu : la page s'affiche sans erreur.

Contrôle positif : une imbrication réaliste passe le contrôle, un blob sain est
appliqué au pull, et des données légitimes s'affichent.
Contre `b043805` (avant correctif), les cas A, B et C échouent.
Usage: python3 tests/sync-guard-shape.py [repo_dir]
"""
import json, os, sys
from playwright.sync_api import sync_playwright
from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

fail = 0
def check(cond, msg):
    global fail
    print(("ok   " if cond else "FAIL ") + msg)
    fail |= not cond

DEEP_JS = "'['.repeat(100000) + ']'.repeat(100000)"
LEGIT_COVOIT = json.dumps([{"date": "08/10/2026", "total": 42}])

# Pages et clés lues au chargement ; valeur légitime + texte attendu à l'écran.
PAGES = {
    "bibliotheque.html": ("pock-biblio-books",
                          [{"id": "lq3abcd12", "title": "Livre témoin", "status": "read", "addedAt": 1}],
                          "Livre témoin"),
    "covoiturage-rando.html": ("pock-covoit-history", [{"date": "08/10/2026", "total": 42}], "08/10/2026"),
    "hta.html": ("pock-hta-measures",
                 [{"id": "a1", "ts": 1760000000000, "sys": 128, "dia": 82, "pulse": None, "campaignId": None}],
                 None),
    "suivi-km-loa.html": ("pock-km-vehicles",
                          [{"id": "vehicule-1", "name": "Auto témoin", "color": "#3563e9",
                            "startDate": "2024-01-01", "durationMonths": 37, "kmPerYear": 10000,
                            "excessCostPerKm": 0.12}],
                          "Auto témoin"),
}
BAD_VALUES = ["x", '"abc"', '{"length":1}', "[null]"]

with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()

    # A — contrôle de profondeur
    pg = b.new_page()
    pg.goto(f"file://{repo}/index.html")
    r = pg.evaluate(f"""() => {{ const s = {DEEP_JS};
        try {{ return {{res: pockUnsafeField(s)}}; }} catch (e) {{ return {{err: String(e)}}; }} }}""")
    check("err" not in r and r.get("res"), f"A imbrication 100k refusée sans exception : {str(r)[:120]}")
    r = pg.evaluate("""() => pockUnsafeField(JSON.stringify(
        [{id: 'a', cycles: [{id: 'b', points: [[1, 2], [3, 4]]}]}]))""")
    check(r is None, f"A+ imbrication réaliste acceptée : {r}")

    # B — pull : l'app km en erreur ne bloque pas covoit
    r = pg.evaluate(f"""async (legit) => {{
        localStorage.clear();
        sessionStorage.setItem('pock-sync-reloaded', String(Date.now() + 3600000));
        localStorage.setItem('pock-sync-url', 'https://sync.invalid');
        localStorage.setItem('pock-sync-token', 'tok');
        const deep = {DEEP_JS};
        const blobs = {{ km: {{'pock-km-vehicles': deep}}, covoit: {{'pock-covoit-history': legit}} }};
        window.fetch = async (url, opts) => {{
            const app = Object.keys(blobs).find(a => url.includes(a));
            if (opts.method === 'GET') {{
                if (!app) return new Response('', {{status: 404}});
                return new Response(JSON.stringify({{updatedAt: 2, data: blobs[app]}}), {{status: 200}});
            }}
            return new Response(JSON.stringify({{updatedAt: 3}}), {{status: 200}});
        }};
        let err = null;
        try {{ await pockSyncPullAll(); }} catch (e) {{ err = String(e); }}
        return {{err, covoit: localStorage.getItem('pock-covoit-history'),
                 km: localStorage.getItem('pock-km-vehicles')}};
    }}""", LEGIT_COVOIT)
    check(r["covoit"] == LEGIT_COVOIT, f"B covoit appliqué malgré km en erreur : covoit={r['covoit']} err={r['err']}")
    check(r["km"] is None or len(r["km"]) < 1000, f"B blob km profond non appliqué : km={str(r['km'])[:40]}")
    pg.close()

    # C — pages avec une liste mal formée ; C+ — contrôle positif
    def load(page, key, value):
        ctx = b.new_context()
        ctx.add_init_script(f"localStorage.clear(); localStorage.setItem({json.dumps(key)}, {json.dumps(value)});")
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(f"file://{repo}/{page}")
        pg.wait_for_load_state("load")
        text = pg.inner_text("body")
        ctx.close()
        return errors, text

    for page, (key, legit, shown) in PAGES.items():
        for bad in BAD_VALUES:
            errors, _ = load(page, key, bad)
            check(not errors, f"C {page} s'affiche avec {key}={bad} : {errors[:1]}")
        errors, text = load(page, key, json.dumps(legit))
        check(not errors and (shown is None or shown in text),
              f"C+ {page} affiche des données légitimes : {errors[:1]}")
    b.close()

print("sync-guard-shape : OK" if not fail else "sync-guard-shape : ECHEC")
sys.exit(fail)
