#!/usr/bin/env python3
"""Cas d'usage réels de l'appli Tension (hta.html), horloge figée, Europe/Paris.

Cas 0 : un cycle en cours saisi par l'ANCIENNE version (format inchangé) se
relit tel quel — aucune clé réécrite, rien ne disparaît, le cycle reste actif.
Cas 1-4 rouges avant fix/hta-verdict-saisie (panel UX du 2026-12-10).
Données fictives. Single-engine comme km-cases.py.
Usage: python3 tests/hta-cases.py [repo_dir]
"""
import json, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARIS = ZoneInfo("Europe/Paris")
NOW = "2026-12-10T10:00:00+01:00"
KEYS = ["pock-hta-measures", "pock-hta-campaigns", "pock-hta-rest", "pock-hta-gap"]
fails = []


def check(name, cond, got):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — obtenu : {got}"))
    if not cond:
        fails.append(name)


def ts(day, hh, mm=0):
    """Horodatage ms, `day` = jour de décembre 2026, heure de Paris."""
    return int(datetime(2026, 12, day, hh, mm, tzinfo=PARIS).timestamp() * 1000)


_n = [0]
def meas(t, sys_, dia, pulse=None, cid=None):
    _n[0] += 1
    return {"id": f"m{_n[0]}", "ts": t, "sys": sys_, "dia": dia, "pulse": pulse, "campaignId": cid}


def slot3(day, hh, cid, sys_=124, dia=78, pulse=66):
    return [meas(ts(day, hh, i * 2), sys_ + i, dia, pulse, cid) for i in range(3)]


class App:
    def __init__(self, browser, store, now=NOW):
        self.ctx = browser.new_context(timezone_id="Europe/Paris", locale="fr-FR")
        self.pg = self.ctx.new_page()
        self.pg.clock.set_fixed_time(now)
        self.dialogs, self.accept = [], True
        self.pg.on("dialog", self._dialog)
        self.pg.goto(f"file://{repo}/hta.html")
        self.raw = {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in store.items()}
        self.pg.evaluate("s => { localStorage.clear(); for (const k in s) localStorage.setItem(k, s[k]); }", self.raw)
        self.pg.reload()

    def _dialog(self, d):
        self.dialogs.append(d.message)
        d.accept() if self.accept else d.dismiss()

    def stored(self, key="pock-hta-measures"):
        return self.pg.evaluate("k => localStorage.getItem(k)", key)

    def text(self, sel):
        loc = self.pg.locator(sel)
        return loc.first.inner_text() if loc.count() else ""

    def ponctuelle(self, s, d, p=""):
        self.pg.fill("#inSys", s); self.pg.fill("#inDia", d); self.pg.fill("#inPulse", p)
        self.pg.click(".mf-btn")


with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()

    # 0. Cycle en cours saisi par l'ancienne version : relu tel quel.
    old_done = [{"id": "c0", "startedAt": ts(1, 7), "endedAt": ts(3, 21)}]
    old_ms = (slot3(1, 7, "c0") + slot3(1, 19, "c0") + slot3(2, 7, "c0") + slot3(2, 19, "c0")
              + slot3(3, 7, "c0") + slot3(3, 19, "c0"))
    cur = {"id": "c1", "startedAt": ts(9, 7), "endedAt": None}
    cur_ms = slot3(9, 7, "c1") + slot3(9, 19, "c1") + slot3(10, 7, "c1")[:2]
    cur_ms[1]["pulse"] = None
    free = [meas(ts(5, 12), 131, 84, 70)]
    store = {"pock-hta-measures": old_ms + cur_ms + free, "pock-hta-campaigns": old_done + [cur],
             "pock-hta-rest": "120", "pock-hta-gap": "15"}
    a = App(b, store)
    same = all(a.stored(k) == a.raw[k] for k in KEYS)
    check("0a ouverture : les 4 clés relues sans réécriture", same,
          [k for k in KEYS if a.stored(k) != a.raw[k]])
    check("0b le cycle en cours reste affiché actif", "cycle en cours" in a.pg.inner_text("#app").lower(), a.text(".card-title"))
    check("0c 8/18 mesures du cycle en cours", "8/18" in a.text(".camp-meta"), a.text(".camp-meta"))
    a.pg.click("text=Saisie manuelle d'une mesure")
    a.ponctuelle("126", "79", "64")
    after = json.loads(a.stored())
    before = json.loads(a.raw["pock-hta-measures"])
    check("0d ajout : toutes les anciennes mesures intactes, une de plus", after[:len(before)] == before and len(after) == len(before) + 1,
          (len(before), len(after)))
    check("0e format de la nouvelle mesure inchangé",
          sorted(after[-1]) == ["campaignId", "dia", "id", "pulse", "sys", "ts"] and after[-1]["campaignId"] == "c1"
          and after[-1]["sys"] == 126 and after[-1]["pulse"] == 64, after[-1])
    check("0f campagnes et durées non réécrites",
          all(a.stored(k) == a.raw[k] for k in KEYS[1:]), [a.stored(k) for k in KEYS[1:]])
    a.ctx.close()

    # 1. Verdict : le niveau haut passe avant l'hypotension.
    for s_, d_, want in [(170, 58, "HTA modérée"), (150, 55, "Légèrement élevée"), (85, 55, "Tension faible"), (118, 74, "Tension normale")]:
        a = App(b, {"pock-hta-measures": [meas(ts(10, 8), s_, d_)]})
        got = a.text(".hero-card .lvl-tag")
        check(f"1 {s_}/{d_} ⇒ « {want} »", got.strip() == want, got)
        a.ctx.close()

    # 2. Complétude = 3 jours × matin/soir × 3, pas 18 mesures quelconques.
    day1 = [meas(ts(10, 7, i), 122, 76, None, "c1") for i in range(9)] + [meas(ts(9, 19, i), 122, 76, None, "c1") for i in range(9)]
    a = App(b, {"pock-hta-measures": day1, "pock-hta-campaigns": [{"id": "c1", "startedAt": ts(9, 7), "endedAt": None}]})
    lab, sub = a.text(".verdict-label"), a.text(".verdict-sub")
    check("2a 18 mesures sur 2 demi-journées ⇒ provisoire", lab.startswith("Provisoire"), lab)
    check("2b le verdict dit ce qui manque", "manque" in sub and "J1 matin 0/3" in sub, sub)
    a.ctx.close()
    part = slot3(1, 7, "c0") + slot3(1, 19, "c0") + slot3(2, 7, "c0") + slot3(2, 19, "c0")
    a = App(b, {"pock-hta-measures": part, "pock-hta-campaigns": [{"id": "c0", "startedAt": ts(1, 7), "endedAt": ts(2, 21)}]})
    check("2c hero « Dernier cycle » marqué incomplet 12/18", "incomplet 12/18" in a.text(".hero-card"), a.text(".hero-card"))
    hist = a.pg.locator(".hist-block").first.inner_text()
    check("2d historique marqué incomplet 12/18", "incomplet 12/18" in hist, hist)
    rep = a.pg.evaluate("buildReport('c0')")
    check("2e rapport médecin : cycle incomplet et ce qui manque", "Cycle incomplet : 12/18" in rep and "J3 matin 0/3" in rep, rep)
    a.ctx.close()
    a = App(b, {"pock-hta-measures": old_ms, "pock-hta-campaigns": old_done})
    check("2f cycle conforme : aucun badge incomplet", "incomplet" not in a.pg.inner_text("#app"), a.text(".hero-card"))
    a.ctx.close()

    # 3. Bandeau d'alerte dès une valeur ≥ 180 ou ≥ 110 (dernières 24 h).
    for s_, d_, when, want in [(185, 95, ts(10, 9), True), (150, 112, ts(10, 9), True),
                               (185, 95, ts(8, 9), False), (178, 108, ts(10, 9), False)]:
        a = App(b, {"pock-hta-measures": [meas(when, s_, d_)]})
        ban = a.text(".bp-alert")
        ok = ("15" in ban and "médecin" in ban) if want else ban == ""
        check(f"3 {s_}/{d_} {'récente' if when > ts(9, 10) else 'ancienne'} ⇒ bandeau {'oui' if want else 'non'}", ok, ban)
        a.ctx.close()

    # 4. Saisie : entiers stricts, pouls borné, SYS ≤ DIA confirmé.
    a = App(b, {})
    a.ponctuelle("120.5", "80")
    check("4a « 120.5 » refusé (pas tronqué à 120)", a.stored() in (None, "[]") and a.dialogs, (a.stored(), a.dialogs))
    a.ponctuelle("120", "80a")
    check("4b « 80a » refusé", a.stored() in (None, "[]"), a.stored())
    a.ponctuelle("120", "80", "250")
    check("4c pouls 250 refusé", a.stored() in (None, "[]"), a.stored())
    n0 = len(a.dialogs); a.accept = False
    a.ponctuelle("80", "120")
    check("4d 80/120 : confirmation demandée, annulée ⇒ rien", a.stored() in (None, "[]") and len(a.dialogs) == n0 + 1
          and "80 sur 120" in a.dialogs[-1], (a.stored(), a.dialogs[n0:]))
    a.accept = True
    a.ponctuelle("80", "120")
    s = json.loads(a.stored() or "[]")
    check("4e 80/120 confirmé ⇒ enregistré", len(s) == 1 and s[0]["sys"] == 80, s)
    a.ponctuelle(" 128 ", "82", "")
    s = json.loads(a.stored())
    check("4f 128/82 sans pouls ⇒ pulse null", len(s) == 2 and s[-1]["sys"] == 128 and s[-1]["pulse"] is None, s[-1:])
    a.ctx.close()

    b.close()

print(f"\n{'OK' if not fails else 'ÉCHEC'} — {len(fails)} échec(s)")
sys.exit(1 if fails else 0)
