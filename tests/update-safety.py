#!/usr/bin/env python3
"""Mise à jour du service worker : ne rien perdre, ne pas mentir sur la version.

Avant 2026-12-24 : une saisie commencée pendant la mise à jour était effacée, le
pied de page annonçait ✓ la version suivante encore en installation, et un
fichier raté laissait une page blanche hors ligne.
Usage: python3 tests/update-safety.py [repo_dir]
"""
import os, re, shutil, sys, tempfile, threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD, NEW = "2026-01-01a", "2099-01-01a"
fails = []


def check(name, cond, got):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — obtenu : {got}"))
    if not cond:
        fails.append(name)


class Site:
    """Copie servie de Pock, installée en version OLD, puis publiée en NEW."""

    def __init__(self, browser):
        self.fail = self.hold = None
        self.release = threading.Event()
        self.dir = tempfile.mkdtemp()
        for f in os.listdir(repo):
            if os.path.isfile(os.path.join(repo, f)):
                shutil.copy(os.path.join(repo, f), self.dir)
        self.publish(OLD)
        site = self

        class H(SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                f = self.path.split("/")[-1]
                # Dates à la seconde : OLD et NEW écrits coup sur coup donnaient 304.
                del self.headers["If-Modified-Since"]
                if f == site.hold:
                    site.release.wait(20)
                if f == site.fail:
                    return self.send_error(503)
                try:
                    super().do_GET()
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(H, directory=self.dir))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/"
        self.ctx = browser.new_context(viewport={"width": 320, "height": 700})
        pg = self.open("index.html")
        pg.wait_for_function("() => navigator.serviceWorker.controller", timeout=10000)
        pg.close()
        self.publish(NEW)

    def publish(self, v):
        p = os.path.join(self.dir, "sw.js")
        t = open(p).read()
        open(p, "w").write(re.sub(r"(const CACHE_NAME = 'pock-v1-)[^']+", r"\g<1>" + v, t))

    def open(self, page):
        pg = self.ctx.new_page()
        pg.goto(self.url + page)
        return pg

    def close(self):
        self.release.set()
        self.ctx.close()
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)


def footer(pg):
    pg.wait_for_function("() => document.getElementById('pockVersionText').textContent !== 'Pock —'", timeout=10000)
    return pg.inner_text("#pockVersionText")


def becomes(pg, js, ms=10000):
    try:
        pg.wait_for_function(js, timeout=ms)
        return True
    except Exception:  # noqa: BLE001
        return False


IS_NEW = "() => (document.getElementById('pockVersionText') || {}).textContent.includes('2099')"

with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()

    s = Site(b)
    pg = s.open("index.html")
    check("1 page pas touchée : nouvelle version chargée seule", becomes(pg, IS_NEW), footer(pg))
    s.close()

    s = Site(b)
    s.hold = "common.js"      # la mise à jour attend que la saisie soit faite
    pg = s.open("covoiturage-rando.html")
    pg.fill("#inKm", "60")
    s.release.set()
    shown = becomes(pg, "() => !!document.getElementById('pockUpdateReady')")
    pg.wait_for_timeout(1500)
    v = pg.input_value("#inKm")
    check("2 saisie en cours : gardée, rechargement proposé", v == "60" and shown, (v, shown))
    f = footer(pg)
    check("3 version installée mais pas chargée : l'ancienne est affichée, sans ✓",
          OLD in f and pg.locator("#pockLatest").is_hidden(), f)
    if shown:
        pg.click("#pockUpdateReady")
    check("4 après l'appui : nouvelle version", becomes(pg, IS_NEW), footer(pg))
    s.close()

    s = Site(b)
    s.hold = "icon-512-v2.png"
    s.open("index.html").wait_for_timeout(1200)
    pg = s.open("hta.html")
    pg.wait_for_timeout(1200)
    f = footer(pg)
    check("5 installation en cours, 2e ouverture : ancienne version, sans ✓",
          OLD in f and pg.locator("#pockLatest").is_hidden(), f)
    s.close()

    s = Site(b)
    s.fail = "common.js"
    pg = s.open("index.html")
    pg.wait_for_timeout(2500)
    s.ctx.set_offline(True)
    pg.goto(s.url + "covoiturage-rando.html")
    ok = pg.locator("#inKm").count() == 1
    check("6 fichier essentiel raté : l'ancienne version marche hors ligne", ok and OLD in footer(pg), ok)
    s.ctx.set_offline(False)
    s.fail = None
    pg.goto(s.url + "index.html")
    check("7 réseau revenu : la mise à jour passe", becomes(pg, IS_NEW), footer(pg))
    s.close()

    s = Site(b)
    s.fail = "icon-512-v2.png"
    pg = s.open("index.html")
    check("8 icône ratée : la mise à jour passe quand même", becomes(pg, IS_NEW), footer(pg))
    s.close()
    b.close()

missing = [f for f in re.findall(r"'\./([^']+)'", open(os.path.join(repo, "sw.js")).read())
           if not os.path.isfile(os.path.join(repo, f))]
check("9 chaque fichier précaché existe (sinon plus aucune mise à jour)", not missing, missing)

print("PASS" if not fails else f"FAIL ({len(fails)}) : {', '.join(fails)}")
sys.exit(0 if not fails else 1)
