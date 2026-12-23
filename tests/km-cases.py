#!/usr/bin/env python3
"""Cas d'usage réels du suivi km (voiture neuve en LOA), horloge figée.

Chaque cas reproduit un geste réel et vérifie que tous les écrans disent la même
chose. Cas 1-7 rouges avant fix/km-coherence, 8-11 avant feat/km-ux (2026-11-07).
Données fictives. Single-engine comme km-anchor.py.
Usage: python3 tests/km-cases.py [repo_dir]
"""
import os, re, sys
from playwright.sync_api import sync_playwright
from browser_guard import ensure as _ensure_browser

_ensure_browser()
ENGINE = os.environ.get("PWA_ENGINES", "chromium").split(",")[0].strip()
repo = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = "2026-11-07T10:00:00+01:00"
fails = []


def check(name, cond, got):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" — obtenu : {got}"))
    if not cond:
        fails.append(name)


def vehicle(start, months=37, km_year=10000, rate=0.15):
    return [{"id": "t1", "name": "Voiture", "color": "#3563e9", "startDate": start,
             "durationMonths": months, "kmPerYear": km_year, "excessCostPerKm": rate}]


def num(txt):
    t = txt.replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-")
    m = re.search(r"[+-]?\d+", t)
    return int(m.group()) if m else None


def open_app(browser, veh, entries, now=NOW, answers=None):
    ctx = browser.new_context(timezone_id="Europe/Paris", locale="fr-FR")
    pg = ctx.new_page()
    pg.clock.set_fixed_time(now)
    dialogs = []
    # prompt() : accepté avec sa valeur proposée (accept() nu rend une chaîne vide)
    # answers : réponses imposées aux prompt() suivants, dans l'ordre.
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept(answers.pop(0) if answers else d.default_value) if d.type == "prompt" else d.accept()))
    pg.goto(f"file://{repo}/suivi-km-loa.html")
    pg.evaluate("""([v, e]) => {
        localStorage.setItem('pock-km-vehicles', JSON.stringify(v));
        localStorage.setItem('pock-km-active', 't1');
        localStorage.setItem('pock-km-t1', JSON.stringify(e));
    }""", [veh, entries])
    pg.reload()
    return pg, dialogs


def stored(pg):
    return pg.evaluate("JSON.parse(localStorage.getItem('pock-km-t1'))")


with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()

    # 1. Saisie au clavier d'ordinateur avec séparateur de milliers.
    pg, _ = open_app(b, vehicle("2025-03-15"), [])
    pg.fill("#inputKm", "12 345"); pg.click(".qa-btn")
    s = stored(pg)
    check("1a « 12 345 » enregistré 12345", len(s) == 1 and s[0]["km"] == 12345, s)
    pg2, dialogs = open_app(b, vehicle("2025-03-15"), [])
    pg2.fill("#inputKm", "12a45"); pg2.click(".qa-btn")
    check("1b saisie invalide : message, rien d'enregistré",
          stored(pg2) == [] and any("invalide" in d for d in dialogs), (stored(pg2), dialogs))
    pg2.click(".sel-add")
    pg2.fill("#vName", "Neuve"); pg2.fill("#vStart", "2026-10-01")
    pg2.fill("#vMonths", "37"); pg2.fill("#vKmYear", "15 000"); pg2.fill("#vExcessCost", "0,12")
    pg2.click(".btn-dark")
    vs = pg2.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("1c véhicule « 15 000 » km/an enregistré 15000", vs[-1]["kmPerYear"] == 15000, vs[-1])

    # 2. Relevé saisi juste après minuit : la date proposée est celle du jour.
    pg, _ = open_app(b, vehicle("2025-03-15"), [], now="2026-11-07T00:30:00+01:00")
    check("2 date par défaut à 00:30 = 2026-11-07", pg.input_value("#inputDate") == "2026-11-07",
          pg.input_value("#inputDate"))

    # 3. Voiture livrée, aucun relevé encore : pas de « marge » inventée.
    pg, _ = open_app(b, vehicle("2025-03-15"), [])
    hero = pg.locator(".hero-delta").inner_text()
    check("3 sans relevé : pas de marge affichée", "marge" not in hero and "aucun relevé" in hero.lower(), hero)

    # 4. Relevé de restitution 3 jours après la fin du contrat (24 mois, 20 000 km).
    pg, _ = open_app(b, vehicle("2023-01-01", months=24), [
        {"id": "a", "date": "2024-12-20", "km": 19500},
        {"id": "b", "date": "2025-01-03", "km": 20100}])
    hero_d = num(pg.locator(".hero-delta-value").inner_text())
    list_d = num(pg.locator(".entry-delta").first.inner_text())
    check("4a restitution : écart liste = écart principal", hero_d == list_d == 100, (hero_d, list_d))
    cx = max(float(c.get_attribute("cx")) for c in pg.locator(".chart-wrap circle").all())
    check("4b restitution : point dans le graphique", cx <= 670.5, cx)

    # 5. Forfait déjà dépassé avant la fin : les deux tuiles disent 0.
    pg, _ = open_app(b, vehicle("2025-01-01"), [{"id": "a", "date": "2026-11-01", "km": 32000}])
    kpis = [num(k.inner_text()) for k in pg.locator(".kpi-value").all()]
    check("5 forfait dépassé : 0 km/jour et 0 km/mois", kpis == [0, 0], kpis)

    # 6. Relevé vieux de 16 mois : tout est daté du relevé, pas d'aujourd'hui.
    pg, _ = open_app(b, vehicle("2025-01-01", rate=0), [{"id": "a", "date": "2025-07-01", "km": 8000}])
    allowed = num(pg.locator(".kpi-value").first.inner_text())
    total_days = (1126)  # 2025-01-01 → 2028-02-01
    exp_allowed = round((30833 - 8000) / (total_days - 181))
    check("6a « Tu peux rouler » calculé depuis le relevé", allowed == exp_allowed, (allowed, exp_allowed))
    # 7. … et l'alerte de relevé ancien s'affiche même sans coût au km.
    body = pg.locator("#app").inner_text()
    check("7 alerte relevé ancien sans coût au km", "il y a 494 j" in body and "mettre à jour" in body, body[:300])

    # 6b. Léger dépassement (+300 km) : barre km rouge comme l'écart principal.
    kpd = 30833 / 1126
    pg, _ = open_app(b, vehicle("2025-01-01"), [{"id": "a", "date": "2026-01-01", "km": round(kpd * 365) + 300}])
    hero_cls = pg.locator(".hero-delta").get_attribute("class")
    bar = pg.locator(".progress-bar").nth(1).get_attribute("style")
    check("6b écart rouge ⇔ barre km rouge", "danger" in hero_cls and "#e5393f" in bar, (hero_cls, bar))

    # 8. Suppression d'un relevé : confirmation, et « Annuler » ne supprime rien.
    ctx = b.new_context(timezone_id="Europe/Paris"); pg = ctx.new_page(); pg.clock.set_fixed_time(NOW)
    asked = []
    pg.on("dialog", lambda d: (asked.append(d.message), d.dismiss()))
    pg.goto(f"file://{repo}/suivi-km-loa.html")
    pg.evaluate("""() => { localStorage.setItem('pock-km-vehicles', JSON.stringify([{id:'t1',name:'V',color:'#3563e9',startDate:'2025-03-15',durationMonths:37,kmPerYear:10000,excessCostPerKm:0.15}]));
        localStorage.setItem('pock-km-active','t1'); localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2026-10-01',km:15000}])); }""")
    pg.reload(); pg.click(".entry-actions .del")
    check("8 suppression : confirmation demandée, Annuler garde le relevé",
          len(asked) == 1 and len(stored(pg)) == 1, (asked, stored(pg)))

    # 9. Correction d'un relevé avec une faute de frappe (15000 → 1500).
    pg.evaluate("""() => localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2026-09-01',km:14000},{id:'b',date:'2026-10-01',km:15000}]))""")
    pg.reload(); asked.clear()
    pg.locator(".entry").first.locator("button").first.click()  # le plus récent (b)
    pg.fill("#editInput", "1500"); pg.locator(".entry").first.locator("button").first.click()
    check("9 édition : compteur qui baisse ⇒ confirmation, Annuler ne modifie rien",
          len(asked) == 1 and "baisse" in asked[0] and stored(pg)[1]["km"] == 15000, (asked, stored(pg)))

    # 10. Relevé oublié saisi après coup, avec un compteur supérieur au relevé suivant.
    asked.clear()
    pg.fill("#inputDate", "2026-08-01"); pg.fill("#inputKm", "16000"); pg.click(".qa-btn")
    check("10 ajout dans le passé au-dessus du relevé suivant ⇒ confirmation",
          len(asked) == 1 and len(stored(pg)) == 2, (asked, stored(pg)))

    # 11. Mode sombre : la zone de dépassement du graphique n'est pas un aplat clair.
    ctx = b.new_context(color_scheme="dark", timezone_id="Europe/Paris"); pg = ctx.new_page(); pg.clock.set_fixed_time(NOW)
    pg.goto(f"file://{repo}/suivi-km-loa.html")
    pg.evaluate("""() => { localStorage.setItem('pock-km-vehicles', JSON.stringify([{id:'t1',name:'V',color:'#3563e9',startDate:'2025-01-01',durationMonths:37,kmPerYear:10000,excessCostPerKm:0.15}]));
        localStorage.setItem('pock-km-active','t1'); localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2025-06-01',km:6000},{id:'b',date:'2026-10-01',km:21000}])); }""")
    pg.reload()
    lum = pg.evaluate(r"""() => { const f = getComputedStyle(document.querySelector('.chart-wrap svg rect')).fill;
        const [r,g,b] = f.match(/\d+/g).map(Number); return (r+g+b)/3; }""")
    check("11 mode sombre : zone de dépassement sombre", lum < 80, lum)

    # 12. Revue du 2026-12-15 : ✕ annule l'édition, graphique lisible sur téléphone,
    #     libellés reliés, pied de page qui suit la sync.
    pg, dialogs = open_app(b, vehicle("2025-01-15"), [{"id": "a", "date": "2025-06-01", "km": 5200}])
    pg.click("button[aria-label^='Modifier le relevé']"); pg.fill("#editInput", "9999")
    pg.click("button[aria-label='Annuler']")
    check("12a ✕ en édition : annule, relevé intact, aucune confirmation",
          stored(pg) == [{"id": "a", "date": "2025-06-01", "km": 5200}] and not dialogs, (stored(pg), dialogs))
    pg.click(".sel-add")
    bad = pg.evaluate("[...document.querySelectorAll('.form-field label')].filter(l => !l.control).length")
    check("12b formulaire véhicule : 6 libellés reliés", bad == 0, bad)
    check("12c sans sync : « stockées localement »", "stockées localement" in pg.inner_text(".footer"), pg.inner_text(".footer"))
    pg.evaluate("localStorage.setItem('pock-sync-url','https://sync.example.com'); localStorage.setItem('pock-sync-token','x')")
    pg.route("**/*", lambda r: r.abort() if "example.com" in r.request.url else r.continue_())
    pg.reload()
    check("12d sync configurée : pied de page le dit", "synchronisées" in pg.inner_text(".footer"), pg.inner_text(".footer"))
    ctx = b.new_context(**p.devices["Galaxy S24"], timezone_id="Europe/Paris"); pm = ctx.new_page(); pm.clock.set_fixed_time(NOW)
    pm.goto(f"file://{repo}/suivi-km-loa.html")
    pm.evaluate("""() => { localStorage.setItem('pock-km-vehicles', JSON.stringify([{id:'t1',name:'V',color:'#3563e9',startDate:'2025-01-01',durationMonths:37,kmPerYear:10000,excessCostPerKm:0.15}]));
        localStorage.setItem('pock-km-active','t1'); localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2025-06-01',km:6000},{id:'b',date:'2026-10-01',km:21000}])); }""")
    pm.reload()
    px = pm.evaluate("""() => { const s = document.querySelector('.chart-wrap svg'); const vb = s.viewBox.baseVal.width;
        const fs = +document.querySelector('.chart-wrap svg text').getAttribute('font-size'); return fs * s.getBoundingClientRect().width / vb; }""")
    check("12e téléphone : libellés du graphique ≥ 9 px", px >= 9, round(px, 1))
    # 13 (2026-12-15, irritants mobiles) : ✎/✕ à 29×25 px collés à 2 px, textes à 9-10 px.
    btn = pm.evaluate("""() => [...document.querySelectorAll('.entry-actions button')].slice(0, 2)
        .map(b => b.getBoundingClientRect()).map(r => [r.width, r.height, r.left, r.right])""")
    check("13a téléphone : ✎/✕ ≥ 40×40 px", all(w >= 40 and h >= 40 for w, h, _, _ in btn), btn)
    check("13b téléphone : ✎ et ✕ espacés ≥ 6 px", len(btn) == 2 and btn[1][2] - btn[0][3] >= 6, btn)
    tiny = pm.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => !e.closest('svg, .footer, .pock-version')
        && e.getBoundingClientRect().height && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())
        && parseFloat(getComputedStyle(e).fontSize) < 11).map(e => e.className || e.tagName)""")
    check("13c téléphone : aucun texte informatif < 11 px (hors graphique, pied de page)", not tiny, tiny)
    ctx.close()
    # 15. Véhicule rendu (2026-12-21) : archivé avec sa date, relevés conservés,
    #     plus de saisie ni de coût projeté, dans « Rendus » ; désarchivable.
    two = vehicle("2023-12-05", rate=0.12) + [{"id": "t2", "name": "Autre", "color": "#00796b",
          "startDate": "2025-12-31", "durationMonths": 37, "kmPerYear": 10000, "excessCostPerKm": 0.15}]
    ents = [{"id": "a", "date": "2026-06-01", "km": 25000}, {"id": "b", "date": "2026-12-20", "km": 30123}]
    pg, dialogs = open_app(b, two, ents, now="2026-12-21T12:00:00+01:00")
    pg.get_by_role("button", name="Archiver (véhicule rendu)").click()
    vs = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("15a date de restitution = jour proposé par défaut", vs[0].get("returnedOn") == "2026-12-21", vs[0])
    check("15b relevés conservés", len(stored(pg)) == 2, stored(pg))
    pg.evaluate("switchVehicle('t1')")  # l'archivage bascule sur le véhicule en cours (cas 16)
    body = pg.inner_text("#app").replace("\u202f", " ").replace("\xa0", " ")
    check("15c bandeau « Rendu le 21 déc. 2026 — archivé »", "Rendu le 21 déc. 2026" in body and "30 123 km" in body, body[:300])
    check("15d plus de saisie ni de coût projeté", pg.locator("#inputKm").count() == 0 and "Projeté fin de contrat" not in body, body[:300])
    top, low = pg.locator(".selector").first.inner_text().lower(), pg.inner_text(".returned").lower()
    check("15e véhicule rendu hors du sélecteur du haut, listé en bas", "autre" in top and "voiture" not in top and "voiture" in low and "rendu le" in low, (top, low))
    pg.get_by_role("button", name="Désarchiver").click()
    vs = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("15f désarchiver retire la date, saisie revenue", "returnedOn" not in vs[0] and pg.locator("#inputKm").count() == 1, vs[0])

    # 16. Panel du 2026-12-21 : archivé cohérent, suppression confirmée par le nom.
    answers = []
    pg, dialogs = open_app(b, two, ents, now="2026-12-21T12:00:00+01:00", answers=answers)
    answers[:] = ["2026-06-01"]  # avant le dernier relevé (2026-12-20)
    pg.evaluate("archiveVehicle('t1')")
    vs = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("16a restitution avant le dernier relevé refusée", "returnedOn" not in vs[0] and any("dernier relevé" in m for m in dialogs), dialogs[-1:])
    answers[:] = ["2023-01-01"]  # avant le début du contrat
    pg.evaluate("archiveVehicle('t1')")
    vs = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("16b restitution avant le début du contrat refusée", "returnedOn" not in vs[0] and any("début du contrat" in m for m in dialogs), dialogs[-1:])
    answers[:] = ["2026-12-20"]
    pg.evaluate("archiveVehicle('t1')")
    check("16c le prompt d'archivage rappelle le relevé de restitution", any("relevé de restitution" in m for m in dialogs), dialogs[-1:])
    check("16d après archivage : bascule sur le véhicule en cours", pg.evaluate("activeId") == "t2", pg.evaluate("activeId"))
    pg.evaluate("switchVehicle('t1')")
    body = pg.inner_text("#app").replace("\u202f", " ").replace("\xa0", " ")
    check("16e bandeau : hors conditions de restitution anticipée", "restitution anticipée" in body, body[:300])
    check("16f relevés en lecture seule (ni ✎ ni ✕)", pg.locator("[aria-label^='Modifier le relevé'], [aria-label^='Supprimer le relevé']").count() == 0,
          pg.locator("[aria-label^='Modifier le relevé']").count())
    # Temps arrêté à la restitution : le même jour rendu, vu 6 mois plus tard, ne bouge pas.
    t_now = pg.inner_text("#app")
    pg.clock.set_fixed_time("2027-06-21T12:00:00+02:00"); pg.evaluate("render()")
    check("16g temps arrêté à la restitution (rien ne change 6 mois après)", pg.inner_text("#app") == t_now, "écran différent")
    # Suppression : nom mal tapé ⇒ rien supprimé ; bon nom ⇒ supprimé, bascule sur l'autre.
    answers[:] = ["voiture x"]
    pg.evaluate("deleteVehicle('t1')")
    n_v = len(pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))"))
    check("16h suppression : nom différent ⇒ rien supprimé", n_v == 2 and len(stored(pg)) == 2, n_v)
    check("16i la confirmation donne le nombre de relevés", any("2 relevés" in m for m in dialogs), dialogs[-2:])
    answers[:] = ["Voiture"]
    pg.evaluate("deleteVehicle('t1')")
    vs = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))")
    check("16j bon nom ⇒ supprimé, relevés retirés, bascule sur l'autre",
          [v["id"] for v in vs] == ["t2"] and pg.evaluate("localStorage.getItem('pock-km-t1')") is None and pg.evaluate("activeId") == "t2", vs)

    # 17 (2026-12-21) : compteur à la livraison, forfait au total, pastilles.
    scenic = [dict(vehicle("2026-12-21", rate=0.0944)[0], kmPerYear=9730)]
    pg, dialogs = open_app(b, scenic, [], now="2026-12-21T22:00:00+01:00")
    txt = lambda: pg.inner_text("#app").replace("\u202f", " ").replace("\xa0", " ")
    pg.get_by_role("button", name="Modifier le véhicule").click()
    pg.select_option("#vKmMode", "total"); pg.fill("#vKmYear", "30 000"); pg.fill("#vStartKm", "14")
    check("17a équivalent par an affiché", "9 730 km par an" in txt(), txt()[:400])
    pg.locator(".swatch").nth(4).click()
    pg.click(".btn-dark")
    v = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))[0]")
    check("17b forfait total, compteur et couleur enregistrés",
          (v.get("kmTotal"), v.get("startKm"), v["color"], v["kmPerYear"]) == (30000, 14, "#dc2626", 9730), v)
    check("17c total exact et compteur de livraison affichés", "30 000 km total" in txt() and "livré à 14 km" in txt(), txt()[:400])
    check("17d tarif non arrondi au centime", "0,0944 €/km" in txt(), txt()[:600])
    pg.fill("#inputKm", "14"); pg.click(".qa-btn")
    check("17e relevé de livraison : 0 km parcouru, relevé affiché 14 km",
          "0 parcourus" in txt() and pg.locator(".entry-km").inner_text().startswith("14") and "km pile" in txt(), txt()[:600])
    pg.clock.set_fixed_time("2027-03-01T12:00:00+01:00"); pg.reload()
    pg.fill("#inputKm", "2014"); pg.click(".qa-btn")
    check("17f relevé 2 014 ⇒ 2 000 parcourus, même écart en liste",
          "2 000 parcourus" in txt() and num(pg.locator(".hero-delta-value").inner_text()) == abs(num(pg.locator(".entry-delta").first.inner_text())), txt()[:600])
    pg.get_by_role("button", name="Modifier le véhicule").click()
    check("17g réouverture : total, 30000, 14 et rouge repris",
          (pg.input_value("#vKmMode"), pg.input_value("#vKmYear"), pg.input_value("#vStartKm"),
           pg.locator("input[name=vColor]:checked").get_attribute("value")) == ("total", "30000", "14", "#dc2626"), "formulaire")
    pg.select_option("#vKmMode", "year"); pg.fill("#vKmYear", "10000"); pg.fill("#vStartKm", ""); pg.click(".btn-dark")
    v = pg.evaluate("JSON.parse(localStorage.getItem('pock-km-vehicles'))[0]")
    check("17h retour à « par an » : ni total ni compteur résiduels", "kmTotal" not in v and "startKm" not in v and v["kmPerYear"] == 10000, v)
    check("17i relevés intacts", [e["km"] for e in stored(pg)] == [14, 2014], stored(pg))
    pg.click(".sel-add")
    check("17j nouveau véhicule : couleur libre proposée", pg.locator("input[name=vColor]:checked").get_attribute("value") == "#3563e9", "couleur")
    pg, dialogs = open_app(b, [dict(scenic[0], startKm=14)], [], now="2026-12-21T22:00:00+01:00")
    pg.fill("#inputKm", "5"); pg.click(".qa-btn")
    check("17k relevé sous le compteur de livraison ⇒ confirmation", any("livraison" in d for d in dialogs), dialogs)
    ctx = b.new_context(viewport={"width": 320, "height": 700}, has_touch=True, timezone_id="Europe/Paris"); pm = ctx.new_page()
    pm.goto(f"file://{repo}/suivi-km-loa.html"); pm.click(".sel-add")
    geo = pm.evaluate("""() => ({over: document.documentElement.scrollWidth - innerWidth,
        sw: [...document.querySelectorAll('.swatch')].map(e => e.getBoundingClientRect()).every(r => r.width >= 40 && r.height >= 40)})""")
    check("17l 320 px : pastilles ≥ 40 px, aucun débordement", geo["over"] <= 0 and geo["sw"], geo)
    ctx.close()

    # 18 (2026-12-21, refonte de l'écran) : rendus en bas, saisie en haut, gestes
    #    rares en bas, date de saisie entière à 320 px, aucun relevé caché sans le dire.
    many = [{"id": f"e{i}", "date": f"2026-{i:02d}-01", "km": 20000 + i * 900} for i in range(1, 9)]
    three = [dict(two[1], id="t0", name="Rendue", returnedOn="2026-11-30")] + two
    pg, _ = open_app(b, three, many, now="2026-12-21T12:00:00+01:00")
    pg.set_viewport_size({"width": 320, "height": 640}); pg.reload()
    y = pg.evaluate("""() => { const t = s => document.querySelector(s).getBoundingClientRect().top + scrollY;
        return [t('.sel-add'), t('#inputKm'), t('.hero-delta'), t('.manage'), t('.returned')]; }""")
    check("18a ordre : + , saisie, écart, gestion, véhicules rendus", y == sorted(y) and len(set(y)) == 5, y)
    check("18b 320 px : saisie visible sans défiler", y[1] + 44 < 640, y[1])
    w = pg.evaluate("[document.querySelector('#inputDate').getBoundingClientRect().width, document.documentElement.scrollWidth - innerWidth]")
    check("18c 320 px : date de saisie entière (≥ 160 px), aucun débordement", w[0] >= 160 and w[1] <= 0, w)
    n5 = pg.locator(".entry").count(); pg.get_by_role("button", name="Voir les 8 relevés").click()
    check("18d 5 relevés puis les 8 à la demande", (n5, pg.locator(".entry").count()) == (5, 8), n5)
    pg.locator("[aria-label^='Modifier le relevé']").first.click()
    g = pg.evaluate("""() => { const r = s => document.querySelector(s).getBoundingClientRect(), d = r('#editDateInput'), k = r('#editInput');
        return [d.width, d.right <= k.left || d.bottom <= k.top, document.documentElement.scrollWidth - innerWidth]; }""")
    check("18e 320 px : édition d'un relevé, date entière, sans chevauchement", g[0] >= 130 and g[1] and g[2] <= 0, g)
    pg.click("button[aria-label='Annuler']")
    pg.get_by_role("button", name="Modifier le véhicule").click()
    top = pg.evaluate("document.getElementById('vName').getBoundingClientRect().top")
    check("18f « Modifier » : le formulaire s'ouvre en haut de l'écran", 0 <= top < 120, top)
    pg.get_by_role("button", name="Annuler").click()
    pg.locator(".returned .sel-btn").click()
    check("18g ouvrir un véhicule rendu : haut de page, son nom", pg.evaluate("scrollY") == 0 and "Rendue" in pg.inner_text(".vehicle"), pg.inner_text(".vehicle"))
    check("18h véhicule rendu : pas de tuile vide", pg.locator(".kpi").count() == 0, pg.locator(".kpi").count())
    check("18i relevés de l'autre véhicule intacts", stored(pg) == many, stored(pg))
    pg.evaluate("localStorage.setItem('pock-km-active', 'inconnu')"); pg.reload()
    check("18j véhicule actif inconnu : un véhicule en cours, pas un rendu", "Voiture" in pg.inner_text(".vehicle"), pg.inner_text(".vehicle"))
    pg, _ = open_app(b, scenic, [{"id": "a", "date": "2026-12-21", "km": 0}], now="2026-12-21T22:00:00+01:00")
    check("18k véhicule neuf : pas de graphique vide ni de coût à 0 €", pg.locator(".chart-wrap").count() == 0 and "disponible après 30 jours" in pg.inner_text(".cost-card"), pg.inner_text(".cost-card"))

    # 19 (2026-12-21, panel de la refonte) : chiffres cohérents aux bornes, saisie
    #    jamais effacée ni perdue de vue, « Réinitialiser » confirmé par le nom.
    low = lambda pg: pg.inner_text("#app").replace("\u202f", " ").replace("\xa0", " ").lower()
    NOW2 = "2026-12-21T12:00:00+01:00"
    pg, _ = open_app(b, vehicle("2023-12-31", months=36), [{"id": "a", "date": "2026-12-21", "km": 29000}], now=NOW2)
    t = low(pg)
    check("19a dernier mois : « reste à rouler 1 000 », pas un rythme mensuel", "reste à rouler" in t and "km/mois" not in t, t[:700])
    pg, _ = open_app(b, vehicle("2024-06-01", months=36), [{"id": "a", "date": "2026-12-01", "km": 29880}], now=NOW2)
    check("19b 120 km restants : 99,6 %, pas 100 %", "99,6 %" in low(pg) and "120 km restants" in low(pg), low(pg)[:700])
    pg, _ = open_app(b, vehicle("2027-02-01", months=36), [], now=NOW2)
    check("19c contrat pas commencé : 36 mois restants sur 36", "36 mois restants sur 36" in low(pg), low(pg)[:500])
    pg, _ = open_app(b, vehicle("2025-12-31"), many, now=NOW2)
    pg.fill("#inputKm", "28000"); pg.click(".entries-more")
    check("19d déplier la liste garde le compteur en cours de saisie", pg.input_value("#inputKm") == "28000", pg.input_value("#inputKm"))
    pg.reload(); pg.fill("#inputDate", "2026-01-15"); pg.fill("#inputKm", "21000"); pg.click(".qa-btn")
    check("19e relevé ancien ajouté : visible dans la liste, champs remis à neuf",
          "15 janv. 2026" in low(pg) and pg.input_value("#inputKm") == "" and pg.input_value("#inputDate") == "2026-12-21", low(pg)[-900:])
    pg, _ = open_app(b, two, ents, now=NOW2)
    pg.fill("#inputKm", "777"); pg.locator(".sel-btn", has_text="Autre").click()
    check("19f changer de véhicule vide la saisie", pg.input_value("#inputKm") == "", pg.input_value("#inputKm"))
    pg, _ = open_app(b, vehicle("2023-12-05"), ents, now=NOW2)
    pg.locator("[aria-label^='Modifier le relevé']").first.click()
    pg.get_by_role("button", name="Archiver (véhicule rendu)").click()
    check("19g archiver pendant une édition : pas de champ resté ouvert", pg.locator("#editInput").count() == 0, pg.locator("#editInput").count())
    check("19h véhicule rendu : « rendu », pas « terminé »", "terminé" not in low(pg), low(pg)[:700])
    pg, _ = open_app(b, [dict(vehicle("2023-12-05")[0], returnedOn="2026-12-01")], [], now=NOW2)
    check("19i rendu sans relevé : aucune invite à saisir", "saisis ton compteur" not in low(pg), low(pg)[:700])
    pg, _ = open_app(b, [dict(vehicle("2026-10-01")[0], startKm=14)], [{"id": "a", "date": "2026-12-01", "km": 14}], now=NOW2)
    check("19j aucun km parcouru après 61 jours : message juste", "aucun km parcouru" in low(pg) and "disponible après" not in low(pg), low(pg)[:900])
    pg, _ = open_app(b, vehicle("2026-01-01"), [{"id": "a", "date": "2026-12-01", "km": 2000}], now=NOW2)
    hv = pg.inner_text(".hero-delta-value")
    check("19k marge sans signe moins", "-" not in hv and "−" not in hv and "de marge" in low(pg), hv)
    ans = ["autre nom"]; pg, dialogs = open_app(b, vehicle("2023-12-05"), ents, now=NOW2, answers=ans)
    pg.get_by_role("button", name="Réinitialiser les relevés").click()
    check("19l réinitialiser : nom différent ⇒ rien supprimé", len(stored(pg)) == 2 and any("définitif" in d for d in dialogs), dialogs)
    ans[:] = ["Voiture"]; pg.get_by_role("button", name="Réinitialiser les relevés").click()
    check("19m réinitialiser : bon nom ⇒ relevés vidés, véhicule gardé", stored(pg) == [] and "Voiture" in pg.inner_text(".vehicle"), stored(pg))
    # Non couverts par le cas 18 (mutations du panel).
    pg, _ = open_app(b, vehicle("2023-01-01", months=24), [{"id": "a", "date": "2024-06-01", "km": 25000}, {"id": "b", "date": "2025-01-03", "km": 26000}], now=NOW2)
    check("19n contrat fini : pas de projection au graphique", "projeté" not in low(pg), low(pg)[-900:])
    pg, _ = open_app(b, vehicle("2025-01-01"), [{"id": "a", "date": "2026-11-01", "km": 32000}], now=NOW2)
    check("19o forfait dépassé avant la fin : coût actuel affiché", "actuel" in pg.inner_text(".cost-grid").lower(), pg.inner_text(".cost-grid"))
    check("19p sélecteur : compteur du dernier relevé", "32 000 km" in pg.inner_text(".sel-btn").replace("\u202f", " "), pg.inner_text(".sel-btn"))
    pg, _ = open_app(b, [two[1]] + vehicle("2025-12-31"), many, now=NOW2)
    pg.click(".entries-more"); pg.locator(".sel-btn").first.click(); pg.locator(".sel-btn", has_text="Voiture").click()
    check("19q liste repliée au changement de véhicule", pg.locator(".entry").count() == 5, pg.locator(".entry").count())

    # 20 (2026-12-23, scan de sécurité) : date illisible reçue par sync ou import :
    #    la page restait blanche à chaque ouverture, sans moyen de corriger.
    for label, veh, entries in (
        ("relevé", vehicle("2025-01-01"), [{"id": "a", "date": "2025-06-01", "km": 6000}, {"id": "b", "date": "abc", "km": 9000}]),
        ("début de contrat", vehicle("abc"), [{"id": "a", "date": "2025-06-01", "km": 6000}]),
    ):
        pg, _ = open_app(b, veh, entries)
        txt = pg.locator("#app").inner_text()
        check(f"20a {label} illisible : page affichée, date signalée", "date invalide" in txt.lower(), txt[:80])
        check(f"20b {label} illisible : relevés toujours supprimables", pg.locator(".entry").count() == len(entries), pg.locator(".entry").count())
        pg.context.close()

    # 14 (2026-12-15, « très long à s'ouvrir ») : le graphique à la largeur du cadre
    # (#80) dessinait la page 2 fois à chaque ouverture, et chaque date/nombre
    # recréait un formateur Intl (~100 par rendu).
    probe = """window.__app = 0; window.__loc = 0;
      const d = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML');
      Object.defineProperty(Element.prototype, 'innerHTML', {get: d.get, set(v) { if (this.id === 'app') window.__app++; d.set.call(this, v); }});
      for (const [o, m] of [[Number.prototype, 'toLocaleString'], [Date.prototype, 'toLocaleDateString']]) {
        const f = o[m]; o[m] = function () { window.__loc++; return f.apply(this, arguments); }; }"""
    # 14c (2026-12-15, encore > 6 s chez Yann) : cadre plus étroit que le minimum
    # du graphique (300) ⇒ render() se rappelait jusqu'au débordement de pile.
    for label, opts in (("téléphone", p.devices["Galaxy S24"]), ("960 px", {"viewport": {"width": 960, "height": 1000}}),
                        ("320 px", {"viewport": {"width": 320, "height": 700}})):
        ctx = b.new_context(**opts, timezone_id="Europe/Paris"); pm = ctx.new_page(); pm.clock.set_fixed_time(NOW)
        errs = []; pm.on("pageerror", lambda e: errs.append(str(e)[:60]))
        pm.goto(f"file://{repo}/suivi-km-loa.html")
        pm.evaluate("""() => { localStorage.setItem('pock-km-vehicles', JSON.stringify([{id:'t1',name:'V',color:'#3563e9',startDate:'2025-01-01',durationMonths:37,kmPerYear:10000,excessCostPerKm:0.15}]));
            localStorage.setItem('pock-km-active','t1'); localStorage.setItem('pock-km-t1', JSON.stringify([{id:'a',date:'2025-06-01',km:6000},{id:'b',date:'2026-10-01',km:21000}])); }""")
        pm.add_init_script(probe); pm.reload()
        n = pm.evaluate("[window.__app, window.__loc]")
        check(f"14a {label} : un seul rendu à l'ouverture", n[0] == 1, n[0])
        check(f"14b {label} : aucun formateur recréé par date/nombre", n[1] == 0, n[1])
        check(f"14c {label} : aucune erreur JS à l'ouverture", not errs, errs[:1])
        ctx.close()

    b.close()

print("PASS" if not fails else f"FAIL ({len(fails)}) : {', '.join(fails)}")
sys.exit(0 if not fails else 1)
