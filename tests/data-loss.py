#!/usr/bin/env python3
"""Aucune donnée perdue : régressions du panel Suivi km du 2026-12-21.

1. Page restée ouverte après une fusion de sync (rechargement sauté, garde de
   10 s) : sa copie en mémoire est périmée. Une saisie qui réécrit la liste
   entière ne doit pas effacer le relevé reçu de l'autre appareil, ni pousser
   cette suppression au serveur. Le correctif vit dans `common.js` (crochet
   setItem) : il couvre les 4 apps.
2. Écriture refusée (quota plein) : l'app le dit et n'affiche pas le relevé
   comme enregistré ; une fusion de sync qui échoue à mi-chemin n'efface rien
   (elle écrit d'abord, supprime ensuite).
3. `returnedOn` invalide (reçu par sync ou import) : la page s'affiche quand
   même ; un `returnedOn` qui sortirait de son attribut est refusé à l'entrée.
4. Import « fusion » : les listes sont fusionnées par `id`, un relevé absent
   du fichier n'est pas effacé.
Usage: python3 tests/data-loss.py [repo_dir]
"""
import functools
import json
import os
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

os.environ["POCK_SYNC_TOKEN"] = "test-token"
os.environ["POCK_SYNC_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(repo, "sync"))
import app as sync  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

sync.RATE_LIMIT_MAX_REQ = 10**6
api = TestClient(sync.app)
AUTH = {"Authorization": "Bearer test-token"}
SYNC_URL = "https://sync.test"
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type",
        "Access-Control-Allow-Methods": "GET, PUT, OPTIONS"}


def route_to_api(route):
    req = route.request
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS)
    path = req.url[len(SYNC_URL):]
    r = api.request(req.method, path, headers={k: v for k, v in req.headers.items() if k.lower() in ("authorization", "content-type")},
                    content=req.post_data_buffer)
    route.fulfill(status=r.status_code, body=r.content, headers={**CORS, "Content-Type": "application/json"})


def server_km():
    r = api.get("/pock/km", headers=AUTH)
    return r.json()["data"] if r.status_code == 200 else {}


def ids(raw):
    return sorted(x["id"] for x in json.loads(raw or "[]"))


handler = functools.partial(SimpleHTTPRequestHandler, directory=repo)
handler.log_message = lambda *a: None
httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{httpd.server_port}"

V1 = {"id": "v1", "name": "Auto", "color": "#3563e9", "startDate": "2026-01-01",
      "durationMonths": 37, "kmPerYear": 10000, "excessCostPerKm": 0.15}
entry = lambda i, m: {"id": i, "date": f"2026-0{m}-01", "km": m * 100}

failures = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def wait_for(page, pred, ms=8000):
    for _ in range(ms // 100):
        if pred():
            return True
        page.wait_for_timeout(100)
    return pred()


with sync_playwright() as p:
    browser = getattr(p, ENGINE).launch()

    def device(with_sync=True):
        ctx = browser.new_context(service_workers="block")
        ctx.route(SYNC_URL + "/**", route_to_api)
        pg = ctx.new_page()
        pg.dialogs = []
        pg.errors = []
        pg.on("dialog", lambda d: (pg.dialogs.append(d.message), d.accept()))
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(BASE + "/suivi-km-loa.html")
        if with_sync:
            pg.evaluate("u => { localStorage.setItem('pock-sync-url', u); localStorage.setItem('pock-sync-token', 'test-token'); }", SYNC_URL)
        return pg

    # --- 1. Page périmée après une fusion : la saisie n'efface rien -------
    A = device()
    A.evaluate("""([v, e]) => { localStorage.setItem('pock-km-vehicles', JSON.stringify([v]));
        localStorage.setItem('pock-km-v1', JSON.stringify([e])); }""", [V1, entry("e1", 1)])
    check(wait_for(A, lambda: ids(server_km().get("pock-km-v1")) == ["e1"]), "A pousse e1")
    B = device()
    B.reload()
    check(wait_for(B, lambda: ids(B.evaluate("localStorage.getItem('pock-km-v1')")) == ["e1"]), "B récupère e1")
    B.reload()  # B affiche e1 depuis sa copie en mémoire
    B.wait_for_timeout(500)
    # Rechargement récent : la garde de 10 s saute le rechargement après fusion.
    B.evaluate("() => { sessionStorage.setItem('pock-sync-reloaded', String(Date.now())); window.__samePage = 1; }")
    A.evaluate("""e => { const k = 'pock-km-v1'; const a = JSON.parse(localStorage.getItem(k)); a.push(e);
        localStorage.setItem(k, JSON.stringify(a)); }""", entry("e2", 2))
    check(wait_for(A, lambda: ids(server_km().get("pock-km-v1")) == ["e1", "e2"]), "A pousse e2")
    B.evaluate("pockSyncPullAll()")
    check(ids(B.evaluate("localStorage.getItem('pock-km-v1')")) == ["e1", "e2"], "B reçoit e2 par la sync")
    check(B.evaluate("window.__samePage === 1"), "B n'a pas rechargé (copie en mémoire périmée)")
    B.fill("#inputDate", "2026-03-01")
    B.fill("#inputKm", "300")
    B.evaluate("addEntry()")
    check(ids(B.evaluate("localStorage.getItem('pock-km-v1')")) == ["e1", "e2", "e3"] or
          sorted(x["date"] for x in json.loads(B.evaluate("localStorage.getItem('pock-km-v1')"))) == ["2026-01-01", "2026-02-01", "2026-03-01"],
          "B garde e2 après sa saisie (obtenu : %s)" % B.evaluate("localStorage.getItem('pock-km-v1')"))
    srv_dates = lambda: sorted(x["date"] for x in json.loads(server_km().get("pock-km-v1") or "[]"))
    check(wait_for(B, lambda: srv_dates() == ["2026-01-01", "2026-02-01", "2026-03-01"]),
          "serveur garde e1, e2 et la saisie de B (obtenu : %s)" % srv_dates())
    # Suppression faite depuis la page périmée : elle s'applique, rien ne revient.
    B.evaluate("""() => { const e = getEntries(getVehicle()).find(x => x.date === '2026-01-01');
        deleteEntry(e.id); }""")
    check(wait_for(B, lambda: srv_dates() == ["2026-02-01", "2026-03-01"]),
          "suppression de e1 depuis la page périmée appliquée, e2 gardé (obtenu : %s)" % srv_dates())
    # Contrôle positif : un réglage scalaire écrit par la page garde sa valeur.
    B.evaluate("localStorage.setItem('pock-km-active', 'v1')")
    check(B.evaluate("localStorage.getItem('pock-km-active')") == "v1", "réglage scalaire écrit tel quel")
    check(not B.errors, "aucune erreur JS sur B (%s)" % B.errors)

    # --- 2a. Quota plein : la saisie ratée n'est pas affichée comme faite --
    Q = device(with_sync=False)
    Q.evaluate("""([v, e]) => { localStorage.setItem('pock-km-vehicles', JSON.stringify([v]));
        localStorage.setItem('pock-km-v1', JSON.stringify([e])); }""", [V1, entry("e1", 1)])
    Q.reload()
    Q.evaluate("""() => { for (const n of [262144, 16384, 512, 16]) { const s = 'x'.repeat(n);
        try { for (let i = 0; ; i++) localStorage.setItem('junk' + n + '-' + i, s); } catch (_) {} } }""")
    Q.dialogs.clear()
    Q.fill("#inputDate", "2026-02-01")
    Q.fill("#inputKm", "200")
    Q.evaluate("() => { try { addEntry(); } catch (_) {} render(); }")
    check(Q.evaluate("getEntries(getVehicle()).length") == 1, "relevé refusé par le quota absent de l'écran")
    check(any("enregistr" in m.lower() for m in Q.dialogs), "l'échec d'écriture est signalé (alertes : %s)" % Q.dialogs)
    check(ids(Q.evaluate("localStorage.getItem('pock-km-v1')")) == ["e1"], "relevé existant intact")

    # --- 2b. Fusion de sync qui échoue à mi-chemin : rien n'est effacé ----
    F = device(with_sync=False)
    F.evaluate("""([v, e]) => { localStorage.setItem('pock-km-vehicles', JSON.stringify([v]));
        localStorage.setItem('pock-km-v9', JSON.stringify([e])); }""", [V1, entry("x1", 1)])
    F.evaluate("""([v, e]) => {
        const o = Storage.prototype.setItem; window.__failOnce = true;
        Storage.prototype.setItem = function (k, val) {
          if (pockSyncApplying && window.__failOnce) { window.__failOnce = false;
            throw new DOMException('plein', 'QuotaExceededError'); }
          return o.call(this, k, val); };
        try { pockSyncApply('km', { 'pock-km-vehicles': JSON.stringify([v, { ...v, id: 'v2' }]),
                                    'pock-km-v9': JSON.stringify([e]) }); } catch (_) {}
        Storage.prototype.setItem = o; }""", [V1, entry("x1", 1)])
    check(ids(F.evaluate("localStorage.getItem('pock-km-v9')")) == ["x1"], "relevé local intact après fusion ratée")
    check(len(json.loads(F.evaluate("localStorage.getItem('pock-km-vehicles')") or "[]")) >= 1,
          "liste des véhicules intacte après fusion ratée")

    # --- 3. returnedOn invalide : la page s'affiche ------------------------
    R = device(with_sync=False)
    R.evaluate("v => localStorage.setItem('pock-km-vehicles', JSON.stringify([{ ...v, returnedOn: 'x' }]))", V1)
    R.errors.clear()
    R.reload()
    R.wait_for_timeout(300)
    check(not R.errors, "returnedOn « x » : aucune erreur JS (%s)" % R.errors)
    check("Auto" in R.inner_text("#app"), "returnedOn « x » : le véhicule s'affiche")
    bad = R.evaluate("""v => { try { pockImportFromJSON({ data: { 'pock-km-vehicles':
        JSON.stringify([{ ...v, returnedOn: '2026-01-01\\"><img src=x onerror=alert(1)>' }]) } }, 'merge');
        return 'accepté'; } catch (e) { return e.message; } }""", V1)
    check("refusé" in bad, "returnedOn dangereux refusé à l'import (%s)" % bad)

    # --- 4. Import « fusion » : fusion des listes par id -------------------
    I = device(with_sync=False)
    I.evaluate("""([v, a, b]) => { localStorage.setItem('pock-km-vehicles', JSON.stringify([v]));
        localStorage.setItem('pock-km-v1', JSON.stringify([a, b])); }""", [V1, entry("e1", 1), entry("e2", 2)])
    I.evaluate("""([v, a, c]) => pockImportFromJSON({ data: { 'pock-km-vehicles': JSON.stringify([v]),
        'pock-km-v1': JSON.stringify([a, c]) } }, 'merge')""", [V1, entry("e1", 1), entry("e3", 3)])
    check(ids(I.evaluate("localStorage.getItem('pock-km-v1')")) == ["e1", "e2", "e3"],
          "import fusion garde e2 (obtenu : %s)" % ids(I.evaluate("localStorage.getItem('pock-km-v1')")))
    # Contrôle positif : le mode remplacement remplace bien.
    I.evaluate("""([v, c]) => pockImportFromJSON({ data: { 'pock-km-vehicles': JSON.stringify([v]),
        'pock-km-v1': JSON.stringify([c]) } }, 'replace')""", [V1, entry("e3", 3)])
    check(ids(I.evaluate("localStorage.getItem('pock-km-v1')")) == ["e3"], "import remplacement remplace")
    browser.close()

httpd.shutdown()
print("\n%s" % ("FAIL: %d" % len(failures) if failures else "OK"))
sys.exit(1 if failures else 0)
