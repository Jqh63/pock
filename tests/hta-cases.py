#!/usr/bin/env python3
"""Cas d'usage réels de l'appli Tension (hta.html), horloge figée, Europe/Paris.

Cas 0 : un cycle en cours saisi par l'ANCIENNE version (format inchangé) se
relit tel quel — aucune clé réécrite, rien ne disparaît, le cycle reste actif.
Cas 1-4 rouges avant fix/hta-verdict-saisie, 5-7 avant fix/hta-pertes-serie,
8 avant feat/hta-p3-confort (panel UX du 2026-12-10),
9 avant fix/hta-cycle-demarre-le-soir (cycle soir J1 → matin J4).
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


def lum(rgb):
    def c(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b_ = rgb
    return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b_)


def ratio(a, b_):
    la, lb = sorted((lum(a), lum(b_)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


RGB = "s => s.match(/\\d+(\\.\\d+)?/g).slice(0, 3).map(Number)"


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
    def __init__(self, browser, store, now=NOW, clock=False):
        self.ctx = browser.new_context(timezone_id="Europe/Paris", locale="fr-FR")
        self.pg = self.ctx.new_page()
        # clock=True : horloge pilotée (fast_forward) pour la série guidée.
        self.pg.add_init_script("window.__vib = []; navigator.vibrate = p => (window.__vib.push(p), true);"
                                "window.__share = []; navigator.share = d => (window.__share.push(d), Promise.resolve());")
        if clock:
            self.pg.clock.install(time=now)
        else:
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
    check("2b le verdict dit ce qui manque (démarré le soir ⇒ J2 soir)", "manque" in sub and "J2 soir 0/3" in sub, sub)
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

    # 5. Pertes évitées : confirmations, cycle fantôme.
    a = App(b, {"pock-hta-measures": [meas(ts(9, 8), 131, 84, 70)]})
    a.accept = False
    a.pg.click(".hist-actions button[aria-label=Supprimer]")
    check("5a ✕ mesure : confirmation, annulée ⇒ gardée", len(json.loads(a.stored())) == 1 and "131/84" in (a.dialogs or [""])[-1],
          (a.stored(), a.dialogs))
    a.accept = True
    if a.pg.locator(".hist-actions button[aria-label=Supprimer]").count():
        a.pg.click(".hist-actions button[aria-label=Supprimer]")
    check("5b ✕ mesure confirmée ⇒ supprimée", json.loads(a.stored()) == [], a.stored())
    a.ctx.close()
    a = App(b, {"pock-hta-campaigns": [{"id": "c0", "startedAt": ts(1, 7), "endedAt": ts(3, 21)}]})
    check("5c cycle terminé sans mesure : visible dans l'historique", "aucune mesure" in a.pg.inner_text("#app"),
          a.pg.inner_text("#app")[:200])
    a.ctx.close()

    # 6. Série guidée : minuteur sur l'heure de fin, signal, annonce, repos noté.
    cyc = {"pock-hta-measures": [], "pock-hta-campaigns": [{"id": "c1", "startedAt": ts(10, 7), "endedAt": None}]}
    a = App(b, cyc, clock=True)
    check("6a repos 5 min (HAS) proposé", a.pg.locator(".dur-btn", has_text="5 min").count() == 1,
          a.pg.locator(".dur-row").first.inner_text())
    a.pg.click("text=Série guidée")
    a.accept = False
    a.pg.click("text=Arrêter la série", timeout=5000)
    check("6b « Arrêter la série » : confirmation, annulée ⇒ série continue",
          a.pg.locator("#guidedTimer").count() == 1 and len(a.dialogs) == 1, a.dialogs)
    a.ctx.close()
    a = App(b, cyc, clock=True)
    a.pg.click("text=Série guidée")
    # Onglet en arrière-plan : les timers ne tirent qu'une fois sur 65 s.
    a.pg.clock.fast_forward("01:05")
    check("6c 65 s écoulées d'un coup ⇒ phase mesure (pas 59 s restantes)",
          a.pg.locator("#guidedTimer").count() == 0 and "mesure 1 sur 3" in a.text(".guided-phase").lower(), a.text(".guided"))
    check("6d fin de repos : vibration", a.pg.evaluate("window.__vib.length") >= 1, a.pg.evaluate("window.__vib"))
    live = a.pg.evaluate("(document.getElementById('live') || {}).textContent || ''")
    check("6e annonce aria-live « Mesure 1 sur 3 »", "Mesure 1 sur 3" in live, live)
    if a.pg.locator(".guided #inSys").count():
        a.pg.fill("#inSys", "127"); a.pg.fill("#inDia", "81"); a.pg.click(".mf-btn")
    s1 = json.loads(a.stored() or "[]")
    check("6f repos réellement observé noté sur la 1ʳᵉ mesure", len(s1) == 1 and 64 <= s1[0].get("rest", 0) <= 66, s1)
    if a.pg.locator("text=Arrêter la série").count():
        a.pg.click("text=Arrêter la série")
    check("6g arrêt confirmé : la mesure saisie est gardée", len(json.loads(a.stored())) == 1
          and a.dialogs and "gardée" in a.dialogs[-1], a.dialogs[-1:])
    a.ctx.close()

    # 7. Rapport : période = mesures, moyennes matin/soir, repos.
    ms7 = part[:]
    ms7[0]["rest"] = 60
    a = App(b, {"pock-hta-measures": ms7, "pock-hta-campaigns": [{"id": "c0", "startedAt": ts(1, 7), "endedAt": ts(9, 21)}]})
    rep = a.pg.evaluate("buildReport('c0')")
    last = a.pg.evaluate(f"fmtDate({ts(2, 19)})")
    end = a.pg.evaluate(f"fmtDate({ts(9, 21)})")
    per = [l for l in rep.splitlines() if l.startswith("Période")]
    check("7a période = dernière mesure, pas la date de clôture", per and last in per[0] and end not in per[0], per)
    check("7b moyennes matin et soir", "  matin : " in rep and "  soir : " in rep, rep)
    check("7c repos noté et rappel HAS", "après 1 min de repos" in rep and "la HAS recommande 5 min" in rep, rep)
    a.ctx.close()

    # 8. Confort (P3) : saisie au pouce, cibles, contraste, lisibilité, guidage.
    a = App(b, cyc, clock=True)
    a.pg.click("text=Série guidée")
    a.pg.clock.fast_forward("01:05")
    check("8a phase mesure : focus sur SYS", a.pg.evaluate("document.activeElement && document.activeElement.id") == "inSys",
          a.pg.evaluate("document.activeElement && document.activeElement.id"))
    a.pg.keyboard.type("128")
    f1 = a.pg.evaluate("document.activeElement.id")
    a.pg.keyboard.type("82")
    f2 = a.pg.evaluate("document.activeElement.id")
    check("8b auto-avance SYS → DIA → Pouls", (f1, f2) == ("inDia", "inPulse"), (f1, f2))
    hints = a.pg.evaluate("['inSys','inDia','inPulse'].map(i => document.getElementById(i).getAttribute('enterkeyhint'))")
    check("8c enterkeyhint next/next/done", hints == ["next", "next", "done"], hints)
    a.pg.keyboard.press("Enter")
    s8 = json.loads(a.stored() or "[]")
    check("8d Entrée valide (pouls vide) ⇒ 128/82 enregistré", len(s8) == 1 and s8[0]["sys"] == 128 and s8[0]["dia"] == 82, s8)
    for _ in range(2):
        a.pg.clock.fast_forward("01:05")
        a.pg.keyboard.type("125"); a.pg.keyboard.type("80"); a.pg.keyboard.press("Enter")
    app = a.pg.inner_text("#app")
    check("8e 3ᵉ mesure : message « Série terminée » affiché", "Série terminée" in app and len(json.loads(a.stored())) == 3,
          (app[:160], a.stored()))
    a.ctx.close()

    a = App(b, store)
    app = a.pg.inner_text("#app")
    check("8f barre de progression retirée (doublon des points)", a.pg.locator(".progress-bar").count() == 0, "présente")
    check("8g durées repliées dans un <details>", a.pg.locator("details .dur-btn").count() == 7
          and not a.pg.locator(".dur-btn").first.is_visible(), a.pg.locator("details .dur-btn").count())
    check("8h prochaine série dite en clair (10:00, matin 2/3)", "Prochaine série : ce matin (2/3 faites)" in app, app[:300])
    if a.pg.locator(".dur-details > summary").count():
        a.pg.click(".dur-details > summary")
    a.pg.click("text=Saisie manuelle d'une mesure")
    a.pg.click("text=Détail des 8 mesures")
    small = a.pg.evaluate("""() => [...document.querySelectorAll('.mf-btn, .dur-btn, .hist-actions .btn-ghost, #inSys')]
        .filter(e => e.offsetParent).map(e => [e.className || e.id, e.getBoundingClientRect().height])
        .filter(([, h]) => h < 44)""")
    check("8i cibles tactiles ≥ 44 px", small == [], small)
    lab = a.pg.evaluate("parseFloat(getComputedStyle(document.querySelector('.mf-field label')).fontSize)")
    check("8j libellés de saisie ≥ 13 px", lab >= 13, lab)
    on = a.pg.evaluate(f"(() => {{ const e = document.querySelector('.dur-btn.on'), r = {RGB}; return [r(getComputedStyle(e).color), r(getComputedStyle(e).backgroundColor)]; }})()")
    check("8k bouton de durée actif : contraste ≥ 4,5:1", ratio(*on) >= 4.5, round(ratio(*on), 2))
    row = a.pg.locator(".hist-measures .hist-item, details .hist-item").first.inner_text()
    check("8l ligne de mesure : niveau écrit à côté du point", "Tension normale" in row or "Normale haute" in row, row)
    a.ctx.close()

    a = App(b, cyc, clock=True)
    a.pg.click("text=Série guidée")
    tc = a.pg.evaluate(f"(() => {{ const r = {RGB}; return [r(getComputedStyle(document.getElementById('guidedTimer')).color), r(getComputedStyle(document.querySelector('.guided')).backgroundColor)]; }})()")
    check("8m minuteur : contraste ≥ 4,5:1 (thème clair)", ratio(*tc) >= 4.5, round(ratio(*tc), 2))
    a.ctx.close()

    full_ok = slot3(7, 7, "c2") + slot3(7, 19, "c2") + slot3(8, 7, "c2") + slot3(8, 19, "c2") + slot3(9, 7, "c2") + slot3(9, 19, "c2")
    a = App(b, {"pock-hta-measures": full_ok, "pock-hta-campaigns": [{"id": "c2", "startedAt": ts(7, 7), "endedAt": None}]})
    app = a.pg.inner_text("#app")
    check("8n cycle 18/18 : pas de « Prochaine série »", "Prochaine série" not in app, app[:300])
    if a.pg.locator("text=Terminer et partager le rapport").count():
        a.pg.click("text=Terminer et partager le rapport")
    camp = json.loads(a.stored("pock-hta-campaigns"))
    sh = a.pg.evaluate("window.__share")
    check("8o « Terminer et partager le rapport » : cycle clos + partage ouvert",
          camp[0]["endedAt"] and len(sh) == 1 and "Moyenne" in sh[0]["text"], (camp, sh))
    a.ctx.close()

    # 9. Cycle démarré le SOIR : 6 demi-journées consécutives soir → matin
    #    (J1 soir … J4 matin), pas les 3 premiers jours calendaires.
    eve = slot3(7, 19, "c3") + slot3(8, 7, "c3") + slot3(8, 19, "c3") + slot3(9, 7, "c3") + slot3(9, 19, "c3")
    cyc3 = [{"id": "c3", "startedAt": ts(7, 19), "endedAt": None}]
    a = App(b, {"pock-hta-measures": eve + slot3(10, 7, "c3"), "pock-hta-campaigns": cyc3})
    app = a.pg.inner_text("#app")
    check("9a soir J1 → matin J4 : cycle complet 18/18", "18/18" in a.text(".camp-meta") and "incomplet" not in app.lower()
          and not a.text(".verdict-label").startswith("Provisoire"), (a.text(".camp-meta"), a.text(".verdict-sub")))
    check("9b grille : 4 lignes, J1 sans matin, J4 sans soir", a.pg.locator(".day-row").count() == 4
          and a.pg.locator(".day-row").first.locator(".slot.na").count() == 1
          and a.pg.locator(".day-row").last.locator(".slot.na").count() == 1, a.pg.locator(".day-grid").inner_text())
    check("9c complet : pas de « Prochaine série »", "Prochaine série" not in app, app[:300])
    rep = a.pg.evaluate("buildReport('c3')")
    check("9d rapport : pas de « Cycle incomplet »", "Cycle incomplet" not in rep, rep[:400])
    a.ctx.close()
    a = App(b, {"pock-hta-measures": eve, "pock-hta-campaigns": cyc3})
    app = a.pg.inner_text("#app")
    check("9e 15/18 le matin du J4 : manque « J4 matin 0/3 »", "15/18" in a.text(".camp-meta")
          and "J4 matin 0/3" in a.text(".verdict-sub") and "J1 matin" not in app, a.text(".verdict-sub"))
    check("9f prochaine série : ce matin", "Prochaine série : ce matin" in app, app[:300])
    a.ctx.close()
    a = App(b, {"pock-hta-measures": eve, "pock-hta-campaigns": cyc3}, now="2026-12-09T21:00:00+01:00")
    check("9g J3 soir fait : prochaine série demain matin", "Prochaine série : demain matin" in a.pg.inner_text("#app"),
          a.pg.inner_text("#app")[:300])
    a.ctx.close()

    # 10. Revue du 2026-12-15 : série guidée qui survit au rechargement, heure
    #     d'une mesure corrigeable, pause visible sur la courbe, grille lisible.
    cyc = {"pock-hta-measures": [], "pock-hta-campaigns": [{"id": "c1", "startedAt": ts(10, 7), "endedAt": None}]}
    a = App(b, cyc, clock=True)
    a.pg.click("text=Série guidée")
    a.pg.clock.fast_forward("01:05")
    a.pg.fill("#inSys", "127"); a.pg.fill("#inDia", "81"); a.pg.click(".mf-btn")
    a.pg.reload()
    check("10a rechargement pendant l'intervalle : série reprise à la mesure 2",
          a.pg.locator(".guided").count() == 1 and "mesure 2" in a.text(".guided-phase").lower()
          and len(json.loads(a.stored())) == 1, (a.text(".guided-phase"), a.stored()))
    a.pg.clock.fast_forward("00:35")
    check("10b minuteur repris sur l'heure de fin : phase mesure 2 sur 3",
          a.pg.locator("#guidedTimer").count() == 0 and "mesure 2 sur 3" in a.text(".guided-phase").lower(), a.text(".guided"))
    a.accept = True
    a.pg.click("text=Arrêter la série"); a.pg.reload()
    check("10c série arrêtée : pas reprise au rechargement", a.pg.locator(".guided").count() == 0, a.text(".guided"))
    a.ctx.close()
    a = App(b, {"pock-hta-measures": slot3(9, 7, "c1"), "pock-hta-campaigns": cyc["pock-hta-campaigns"]})
    a.pg.evaluate("sessionStorage.setItem('pock-hta-guided', JSON.stringify({cid:'c1',phase:'gap',idx:1,endsAt:Date.now(),phaseStart:Date.now(),savedAt:Date.now()-31*60e3}))")
    a.pg.reload()
    check("10d série de plus de 30 min : pas reprise", a.pg.locator(".guided").count() == 0, a.text(".guided"))
    a.ctx.close()
    # Série du matin saisie à 12 h 30 : rangée « soir », corrigée à 8 h 30.
    a = App(b, {"pock-hta-measures": [meas(ts(9, 12, 30), 128, 80, None, "c1")], "pock-hta-campaigns": cyc["pock-hta-campaigns"]})
    a.pg.click("text=Détail des 1 mesures")
    a.pg.click("button[aria-label=Modifier]")
    check("10j ✎ dans le cycle en cours : ligne d'édition visible", a.pg.locator("#emSys").is_visible(), "masquée")
    a.pg.fill("#emWhen", "2026-12-09T08:30"); a.pg.click("button[aria-label=Valider]")
    m = json.loads(a.stored())[0]
    check("10e heure corrigée : horodatage 8 h 30 enregistré", m["ts"] == ts(9, 8, 30), m)
    slots = a.pg.locator(".day-row").first.locator(".slot .sr-only").all_inner_texts()
    check("10f grille : texte lecteur d'écran par créneau", slots == ["matin 1 sur 3", "soir 0 sur 3"], slots)
    a.ctx.close()
    a = App(b, {"pock-hta-measures": [meas(ts(9, 12, 30), 128, 80)]})
    a.pg.click("button[aria-label=Modifier]")
    a.pg.fill("#emWhen", "2026-12-11T08:30"); a.pg.click("button[aria-label=Valider]")
    check("10g heure dans le futur refusée", json.loads(a.stored())[0]["ts"] == ts(9, 12, 30)
          and any("futur" in d for d in a.dialogs), (a.stored(), a.dialogs))
    a.ctx.close()
    pts_ = slot3(1, 7, None) + slot3(1, 19, None) + slot3(2, 7, None) + slot3(9, 7, None)
    a = App(b, {"pock-hta-measures": pts_})
    # 3 points puis 1 point isolé : 1 segment tracé par courbe (sys, dia), plus la marque.
    nline = a.pg.locator(".chart-wrap polyline").count()
    gap = [t.text_content() for t in a.pg.locator(".ch-gap text").all()]
    pts_x = a.pg.locator(".chart-wrap polyline").first.get_attribute("points").count(",")
    check("10h pause de 7 j : courbe coupée et marquée", nline == 2 and pts_x == 3 and gap == ["7 j"], (nline, pts_x, gap))
    a.ctx.close()
    a = App(b, {"pock-hta-measures": slot3(1, 7, None) + slot3(1, 19, None) + slot3(3, 7, None)})
    check("10i écart de 2 j : courbe continue, pas de marque",
          a.pg.locator(".chart-wrap polyline").count() == 2 and a.pg.locator(".ch-gap").count() == 0,
          a.pg.locator(".chart-wrap polyline").count())
    a.ctx.close()

    b.close()

print(f"\n{'OK' if not fails else 'ÉCHEC'} — {len(fails)} échec(s)")
sys.exit(1 if fails else 0)
