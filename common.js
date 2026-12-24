// common.js — utilitaires partagés entre les apps Pock

// Escape user-generated content before injecting into innerHTML
function esc(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  // innerHTML n'échappe que & < > : les guillemets doivent l'être aussi, sinon
  // une valeur injectée dans value="${esc(x)}" ferme l'attribut (troncature
  // d'un titre contenant ", ou injection d'attributs depuis un blob partagé).
  return d.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Champs que les apps interpolent BRUTS dans du HTML : onclick="f('${x.id}')",
// style="color:${x.color}", value="${e.date}", startEdit(…,${e.km},…). esc()
// n'y est pas appliqué (~30 sites) ; on garde donc la FRONTIÈRE : tout ce qui
// entre depuis l'extérieur (import de fichier, blob de sync partagé) est refusé
// si l'un de ces champs peut sortir de sa chaîne ou de son attribut. Liste
// blanche de caractères, pas de format : les dates de covoiturage sont en
// « 08/10/2026 », celles du km en ISO — seuls guillemets, parenthèses, ; < > &
// \ ` = sont exclus.
const POCK_SAFE_FIELDS = { id: 1, color: 1, bg: 1, date: 1, startDate: 1, returnedOn: 1 };
const POCK_SAFE_RE = /^[A-Za-z0-9 _#.\/:+-]{0,64}$/;
// Champs numériques interpolés bruts (km-loa : km, durée, km/an, coût ;
// hta : sys/dia/pouls, horodatage) : nombre fini, ou chaîne numérique (anciens
// relevés km). Pentest T12 (2026-10-30) : seul `km` était contrôlé.
const POCK_NUM_FIELDS = { km: 1, kmPerYear: 1, kmTotal: 1, startKm: 1, durationMonths: 1, excessCostPerKm: 1,
                          sys: 1, dia: 1, pulse: 1, ts: 1 };
const POCK_NUM_RE = /^-?\d+(\.\d+)?$/;

// Profondeur max d'une valeur stockée : les apps n'imbriquent pas au-delà de
// 4 niveaux. Au-delà = refus (scan sécurité 2026-12-10, F2 : une valeur
// imbriquée ~100k fois épuisait la pile de walk() et bloquait toute la sync).
const POCK_MAX_DEPTH = 32;

// Chemin du premier champ dangereux d'une valeur localStorage, ou null si sûre.
function pockUnsafeField(str) {
  let v;
  try { v = JSON.parse(str); } catch (_) { return null; } // scalaire brut : jamais interpolé
  const walk = (o, path, depth) => {
    if (!o || typeof o !== 'object') return null;
    if (depth > POCK_MAX_DEPTH) return path + ' (imbrication > ' + POCK_MAX_DEPTH + ')';
    for (const k of Object.keys(o)) {
      const x = o[k], at = path + (Array.isArray(o) ? '[' + k + ']' : '.' + k);
      if (x != null && POCK_SAFE_FIELDS[k] && typeof x !== 'number'
          && !(typeof x === 'string' && POCK_SAFE_RE.test(x))) return at;
      if (x != null && POCK_NUM_FIELDS[k] && !(typeof x === 'number' && isFinite(x))
          && !(typeof x === 'string' && (x === '' || POCK_NUM_RE.test(x)))) return at;
      const r = walk(x, at, depth + 1);
      if (r) return r;
    }
    return null;
  };
  return walk(v, '', 0);
}

// Liste stockée par une app : un tableau d'objets, sinon `fallback`. Une valeur
// mal formée (sync, import, ancienne version) ne doit pas empêcher la page de
// s'afficher (scan sécurité 2026-12-10, F1) ; les entrées non-objets sont
// écartées, le reste est gardé.
function pockLoadList(key, fallback) {
  const def = fallback === undefined ? [] : fallback;
  let v;
  try { v = JSON.parse(localStorage.getItem(key)); } catch (_) { return def; }
  if (!Array.isArray(v)) return def;
  return v.filter(x => x && typeof x === 'object' && !Array.isArray(x));
}

// Unique id: timestamp base36 + random suffix (no collision even in same ms)
function genId() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

// Service worker registration with reload-loop guard
if ('serviceWorker' in navigator) {
  // hadController : skip the very first install (no prior controller) — sinon
  // clients.claim() au premier chargement émet controllerchange et déclenche
  // un reload en plein démarrage. updateViaCache:'none' : ne pas servir un
  // sw.js périmé depuis le cache HTTP (sinon le bump CACHE peut tarder).
  const hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' })
    .then(reg => { if (reg && reg.update) reg.update(); })
    .catch(() => {});
  // Détection d'update active (portée de la PWA WoL) — aucun déclencheur seul
  // n'est fiable sur Android PWA standalone : le focus ne se déclenche souvent
  // pas au retour depuis le sélecteur d'apps, les events de navigation sont
  // rares. On empile donc plusieurs sondes pour forcer reg.update().
  const forceSwCheck = () => {
    navigator.serviceWorker.getRegistration()
      .then(reg => { if (reg && reg.update) reg.update(); })
      .catch(() => {});
  };
  window.addEventListener('focus', forceSwCheck);                       // desktop, parfois Android
  document.addEventListener('visibilitychange', () => {                 // plus fiable sur Android PWA
    if (!document.hidden) forceSwCheck();
  });
  setInterval(() => { if (!document.hidden) forceSwCheck(); }, 5 * 60 * 1000); // filet si l'app reste ouverte des heures
  // Rechargement automatique seulement si la page n'a pas encore été touchée :
  // il effaçait une saisie commencée pendant la mise à jour. Sinon un bouton le
  // propose ; la page suivante ouverte dans Pock est de toute façon à jour.
  let touched = false;
  ['pointerdown', 'keydown', 'input'].forEach(t =>
    window.addEventListener(t, () => { touched = true; }, { capture: true, passive: true }));
  let refreshing = false;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (refreshing || !hadController) return;
    refreshing = true;
    if (touched) pockOfferReload(); else window.location.reload();
  });
}

function pockOfferReload() {
  const b = document.createElement('button');
  b.type = 'button';
  b.id = 'pockUpdateReady';
  b.className = 'sync-pending update-ready';
  b.textContent = 'Nouvelle version · Recharger';
  b.addEventListener('click', () => window.location.reload());
  document.body.appendChild(b);
}

// Caches de la version qui tourne DANS CETTE PAGE : lus une fois au chargement.
// Relus plus tard, ils contiendraient la version suivante, déjà installée mais
// pas encore chargée ⇒ ✓ à tort. 1re visite (ou cache évincé) : lecture directe.
const pockBootCaches = window.caches && navigator.serviceWorker && navigator.serviceWorker.controller
  ? caches.keys().catch(() => []) : Promise.resolve([]);
function pockCacheNames() {
  return pockBootCaches.then(names => pockVersionLabel(names) ? names : caches.keys());
}

// ---------- Version affichée ----------
// Source unique : le nom du cache SW (sw.js), rien de codé en dur ici — même
// convention que la PWA WoL (version.js) et dash-pat : « v<gén> · <date> ».
// La date dit « mon téléphone a-t-il pris le nouveau code ? » ; la génération
// ne bouge que sur une refonte de fond.
// Clé de tri, la plus haute gagne : le format daté passe toujours devant
// l'ancien `pock-vN` (les deux caches coexistent un instant à l'update), et
// l'ancien est zéro-paddé (sinon le tri textuel met pock-v9 devant pock-v52).
function pockParseCacheName(n) {
  let m = /^pock-v(\d+)-(\d{4}-\d{2}-\d{2}[a-z]?)$/.exec(n);
  if (m) return { key: '1' + m[2], label: 'v' + m[1] + ' · ' + m[2] };
  m = /^pock-v(\d+)$/.exec(n);
  if (m) return { key: '0' + ('000000' + m[1]).slice(-6), label: 'v' + m[1] };
  return null;
}

// names → libellé, ou null si aucun cache à nous (l'appelant garde alors son
// placeholder plutôt que d'afficher une version fausse).
function pockVersionLabel(names) {
  let best = null;
  (names || []).forEach(n => {
    const c = typeof n === 'string' ? pockParseCacheName(n) : null;
    if (c && (!best || c.key > best.key)) best = c;
  });
  return best ? best.label : null;
}

// Passe le libellé à `paint` maintenant ET quand le SW est prêt : à la 1re
// visite le cache n'existe pas encore au chargement (même piège que la PWA).
function pockWithVersion(paint) {
  if (!window.caches) return;
  const emit = () => pockCacheNames()
    .then(names => { const l = pockVersionLabel(names); if (l) paint(l); })
    .catch(() => {});
  emit();
  if (navigator.serviceWorker && navigator.serviceWorker.ready) {
    navigator.serviceWorker.ready.then(emit).catch(() => {});
  }
}

// Icône ✦ « mis à jour » à côté de la version,
// visible 24 h après que CET appareil a pris une nouvelle version (assez long
// pour la voir sans guetter le pied de page au 1er lancement). Même règle dans
// la PWA WoL et dash-pat. Clé SANS préfixe `pock-` : ni synchronisée, ni
// exportée, ni effacée par « Tout supprimer » — c'est un état d'appareil.
const POCK_VERSION_SEEN = 'pockVersionSeen';
const POCK_UPDATED_MS = 24 * 3600 * 1000;

// (valeur stockée, libellé courant, maintenant) → { store, updated } :
// `store` = ce qu'il faut réécrire (null = rien), `updated` = {prev, at} si
// l'icône doit s'afficher. 1re visite : rien à signaler. Valeur d'avant le
// 2026-11-07b (libellé brut, pas du JSON) : lue comme { label }.
function pockVersionState(raw, label, now) {
  let s = null;
  if (raw) { try { s = JSON.parse(raw); } catch (e) { s = { label: raw }; } }
  if (!s || typeof s !== 'object' || !s.label) {
    return { store: { label }, updated: null };
  }
  if (s.label !== label) {
    const next = { label, prev: s.label, at: now };
    return { store: next, updated: { prev: next.prev, at: now } };
  }
  const fresh = s.prev && typeof s.at === 'number' && now - s.at < POCK_UPDATED_MS;
  return { store: null, updated: fresh ? { prev: s.prev, at: s.at } : null };
}

// Dernière version publiée ? Le serveur fait foi : sw.js relu sur le réseau
// (no-store), son CACHE_NAME comparé à celui qui tourne. (courant, serveur) →
// 'latest' (✓), 'newer' (⟳ : le SW la charge, ou elle attend un rechargement)
// ou null (pas de verdict : hors ligne, réponse illisible, ou serveur en
// retard sur l'appareil — le CDN de GitHub Pages peut servir l'ancien sw.js
// quelques minutes après un déploiement). Jamais de ✓ sans avoir vérifié.
function pockLatestState(current, server) {
  const c = current && pockParseCacheName(current);
  const s = server && pockParseCacheName(server);
  if (!c || !s) return null;
  if (s.key === c.key) return 'latest';
  return s.key > c.key ? 'newer' : null;
}

function pockServerCacheName() {
  return fetch('./sw.js', { cache: 'no-store' })
    .then(r => r.ok ? r.text() : '')
    .then(t => { const m = /const CACHE_NAME = '([^']+)'/.exec(t); return m ? m[1] : null; })
    .catch(() => null);
}

// Le nom de cache qui tourne (le plus haut des nôtres), pour la comparaison.
function pockCurrentCacheName() {
  if (!window.caches) return Promise.resolve(null);
  return pockCacheNames().then(names => {
    let best = null, bestKey = null;
    names.forEach(n => {
      const c = pockParseCacheName(n);
      if (c && (bestKey === null || c.key > bestKey)) { best = n; bestKey = c.key; }
    });
    return best;
  }).catch(() => null);
}

function pockFmtWhen(t, withDay) {
  const o = withDay ? { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }
                    : { hour: '2-digit', minute: '2-digit' };
  return new Date(t).toLocaleString('fr-FR', o);
}

// Pied de page : « Pock v1 · 2026-11-07b ✓ ✦ ». Chaque marque est un bouton :
// pas de survol sur mobile ⇒ un appui affiche son détail sous la version.
function pockShowVersion() {
  const foot = document.createElement('div');
  foot.className = 'pock-version';
  foot.id = 'pockVersion';
  const text = document.createElement('span');
  text.id = 'pockVersionText';
  text.textContent = 'Pock —';
  const detail = document.createElement('div');
  detail.id = 'pockVersionDetail';
  detail.hidden = true;
  const mark = (id, glyph, cls) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.id = id;
    b.className = 'pock-mark ' + cls;
    b.textContent = glyph;
    b.hidden = true;
    b.addEventListener('click', () => {
      // ⟳ : le SW recharge seul une page pas encore touchée ; l'appui recharge tout
      // de suite (même règle que la PWA WoL et dash-pat).
      if (id === 'pockNewer') { window.location.reload(); return; }
      const same = !detail.hidden && detail.dataset.from === id;
      detail.hidden = same;
      detail.dataset.from = id;
      detail.textContent = b.title;
    });
    return b;
  };
  const latest = mark('pockLatest', '✓', 'pock-mark-ok');
  const newer = mark('pockNewer', '⟳', 'pock-mark-new');
  const updated = mark('pockUpdated', '✦', 'pock-mark-new');
  foot.append(text, latest, newer, updated, detail);
  document.body.appendChild(foot);

  const setMark = (b, title) => {
    b.hidden = !title;
    b.title = title || '';
    if (title) b.setAttribute('aria-label', title); else b.removeAttribute('aria-label');
    if (!title && detail.dataset.from === b.id) detail.hidden = true;
    if (title && !detail.hidden && detail.dataset.from === b.id) detail.textContent = title;
  };

  pockWithVersion(label => {
    text.textContent = 'Pock ' + label;
    let raw = null;
    try { raw = localStorage.getItem(POCK_VERSION_SEEN); } catch (e) {}
    const st = pockVersionState(raw, label, Date.now());
    if (st.store) {
      try { localStorage.setItem(POCK_VERSION_SEEN, JSON.stringify(st.store)); } catch (e) {}
    }
    setMark(updated, st.updated &&
      ('Mis à jour le ' + pockFmtWhen(st.updated.at, true) + ' — avant : ' + st.updated.prev));
  });

  // À l'ouverture, au retour sur l'app, et toutes les 5 min si elle reste ouverte
  // (mêmes déclencheurs que la recherche de mise à jour du SW plus haut).
  const check = () => {
    Promise.all([pockCurrentCacheName(), pockServerCacheName()]).then(([cur, srv]) => {
      const v = pockLatestState(cur, srv);
      const now = pockFmtWhen(Date.now(), false);
      setMark(latest, v === 'latest' && ('Dernière version publiée (vérifié à ' + now + ')'));
      setMark(newer, v === 'newer' &&
        ('Version plus récente publiée : ' + pockVersionLabel([srv]) + ' — appuyer pour recharger'));
    });
  };
  check();
  if (navigator.serviceWorker && navigator.serviceWorker.ready) {
    navigator.serviceWorker.ready.then(check).catch(() => {});
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
  setInterval(() => { if (!document.hidden) check(); }, 5 * 60 * 1000);
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', pockShowVersion);
} else {
  pockShowVersion();
}

// Données = localStorage seul (Tension n'a pas d'autre copie sans sync) :
// demander au navigateur de ne pas les évincer (Safari efface le stockage
// d'un site non installé resté inutilisé quelques jours). Refus ou API
// absente : sans effet ; l'état se lit dans le diagnostic du hub.
if (navigator.storage && navigator.storage.persist) {
  navigator.storage.persist().catch(() => {});
}

// ---------- Export / Import of all Pock data ----------

const POCK_PREFIX = 'pock-';

function pockListKeys() {
  const keys = [];
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (k && k.startsWith(POCK_PREFIX)) keys.push(k);
  }
  return keys;
}

function pockExportAll() {
  const data = {};
  pockListKeys().forEach(k => { if (!POCK_DEVICE_LOCAL[k]) data[k] = localStorage.getItem(k); });
  return { version: 1, exportedAt: new Date().toISOString(), data };
}

function pockExportToFile() {
  const exp = pockExportAll();
  const blob = new Blob([JSON.stringify(exp, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const date = new Date().toISOString().split('T')[0];
  a.href = url;
  a.download = `pock-backup-${date}.json`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---------- Sync (opt-in) — cf. sync/README.md ----------
// One JSON blob per app on a personal server (Bearer token, configured
// from the hub). localStorage stays the source for the UI and offline:
// pull on load, debounced push on change; conditional writes + 3-way
// merge so two devices never erase each other's entries.
// Without pock-sync-url + pock-sync-token configured, nothing runs.

const POCK_SYNC_APPS = { km: 'pock-km-', covoit: 'pock-covoit-', biblio: 'pock-biblio-', hta: 'pock-hta-' };
// Apps PRIVÉES (par-appareil) : leur blob serveur est suffixé d'un id d'appareil
// aléatoire stable → chaque appareil a son propre blob, jamais partagé entre
// users/devices, mais toujours sauvegardé (le dump serveur ramasse tout). Les
// apps absentes d'ici sont PARTAGÉES : un seul blob commun à tous (km/covoit/
// biblio). HTA = santé, propre à l'appareil de saisie. Un seul token suffit :
// le cloisonnement vient du nom de blob, pas du scope du token.
const POCK_SYNC_PRIVATE = { hta: true };
const POCK_SYNC_DEBOUNCE_MS = 1500;

// Id d'appareil aléatoire stable (local, jamais synchronisé : la clé
// 'pock-device' ne matche aucun préfixe d'app donc n'est ni collectée ni
// écrasée par la sync).
function pockDeviceId() {
  let id = localStorage.getItem('pock-device');
  if (!id) {
    const a = new Uint8Array(6);
    (self.crypto || window.crypto).getRandomValues(a);
    id = Array.from(a, b => b.toString(16).padStart(2, '0')).join('');
    localStorage.setItem('pock-device', id);
  }
  return id;
}

// Nom du blob serveur : suffixé de l'id d'appareil pour les apps privées.
function pockSyncBlob(app) {
  return POCK_SYNC_PRIVATE[app] ? app + '-' + pockDeviceId() : app;
}
let pockSyncApplying = false;
const pockSyncTimers = {};
let pockSyncInflight = 0;

function pockSyncConfig() {
  const url = localStorage.getItem('pock-sync-url');
  const token = localStorage.getItem('pock-sync-token');
  if (!url || !token) return null;
  return { url: url.replace(/\/+$/, ''), token: token };
}

// État de sync par app, propre à l'appareil (jamais exporté ni synchronisé) :
//   base  = updatedAt de la dernière version serveur connue (null : pas de blob)
//   snap  = les données de cette version — ancêtre commun de la fusion
//   dirty = modifs locales pas encore poussées
// App absente = jamais synchronisée sur cet appareil (ou état d'avant le
// 2026-10-11) : sa 1ʳᵉ sync FUSIONNE local et serveur, rien n'est effacé.
// Pied de page des apps : ne pas dire « stockées localement » quand une copie
// part aussi vers le serveur de sync.
function pockStorageLabel() {
  return pockSyncConfig() ? 'Données sur cet appareil · synchronisées' : 'Données stockées localement';
}

function pockSyncState() {
  try { return JSON.parse(localStorage.getItem('pock-sync-state')) || {}; }
  catch (_) { return {}; }
}

function pockSyncSaveState(app, st) {
  const all = pockSyncState();
  all[app] = st;
  localStorage.setItem('pock-sync-state', JSON.stringify(all));
  pockSyncBadge();
}

function pockSyncAppFor(key) {
  for (const app in POCK_SYNC_APPS) {
    if (key.indexOf(POCK_SYNC_APPS[app]) === 0) return app;
  }
  return null;
}

function pockSyncCollect(app) {
  const prefix = POCK_SYNC_APPS[app];
  const data = {};
  pockListKeys().forEach(k => {
    if (k.indexOf(prefix) === 0) data[k] = localStorage.getItem(k);
  });
  return data;
}

// Égalité de deux jeux { clé: chaîne } indépendante de l'ordre des clés.
function pockSyncSame(a, b) {
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every(k => a[k] === b[k]);
}

// Fusion à 3 voies (b = version commune) : ce qu'un seul côté a changé est
// gardé ; les deux côtés ont changé ⇒ `both`, ou le serveur par défaut.
function pockSyncMerge3(b, l, r, both) {
  if (l === r) return l;
  if (l === b) return r;
  if (r === b) return l;
  return both ? both(b, l, r) : r;
}

// Même clé changée des deux côtés : si ce sont des listes d'objets à `id`
// (véhicules, relevés km, mesures, cycles, livres…), fusion élément par
// élément — deux saisies concurrentes sont toutes deux gardées, une
// suppression d'un côté s'applique si l'autre n'a pas modifié l'élément.
// Sinon (réglage scalaire) le serveur l'emporte.
function pockSyncMergeLists(b, l, r, nullIfNotList) {
  const byId = s => {
    let a;
    try { a = JSON.parse(s === undefined ? '[]' : s); } catch (_) { return null; }
    if (!Array.isArray(a) || !a.every(x => x && typeof x === 'object' && 'id' in x)) return null;
    return new Map(a.map(x => [String(x.id), JSON.stringify(x)]));
  };
  const mb = byId(b), ml = byId(l), mr = byId(r);
  if (!mb || !ml || !mr) return nullIfNotList ? null : r;
  const out = [];
  new Set([...ml.keys(), ...mr.keys()]).forEach(id => {
    const v = pockSyncMerge3(mb.get(id), ml.get(id), mr.get(id));
    if (v !== undefined) out.push(JSON.parse(v));
  });
  return JSON.stringify(out);
}

function pockSyncMerge(base, local, remote) {
  const out = {};
  new Set([...Object.keys(local), ...Object.keys(remote)]).forEach(k => {
    const v = pockSyncMerge3(base[k], local[k], remote[k], pockSyncMergeLists);
    if (v !== undefined) out[k] = v;
  });
  return out;
}

function pockSyncRequest(cfg, method, app, body, keepalive) {
  const opts = {
    method: method,
    headers: { 'Authorization': 'Bearer ' + cfg.token },
    keepalive: !!keepalive
  };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  pockSyncInflight++;
  return fetch(cfg.url + '/pock/' + pockSyncBlob(app), opts)
    .finally(() => { pockSyncInflight--; pockSyncBadge(); });
}

// Écriture conditionnelle : `base` dit au serveur sur quelle version on a
// travaillé ; s'il a bougé entre-temps (autre appareil) → 409 → on relit et
// on fusionne au lieu d'écraser. `depth` borne la boucle 409 → relecture.
function pockSyncPush(app, keepalive, depth) {
  const cfg = pockSyncConfig();
  if (!cfg) return Promise.resolve();
  const st = pockSyncState()[app];
  if (!st || !('base' in st)) return pockSyncRun(app, depth); // jamais synchronisée : fusionner d'abord
  const data = pockSyncCollect(app);
  const updatedAt = Math.max(Date.now(), (st.base || 0) + 1);
  return pockSyncRequest(cfg, 'PUT', app, { version: 2, base: st.base, updatedAt: updatedAt, data: data }, keepalive)
    .then(resp => {
      if (resp.status === 409 && (depth || 0) < 3) {
        return pockSyncRun(app, (depth || 0) + 1).then(changed => { if (changed) pockSyncReload(); });
      }
      if (!resp.ok) return;
      pockSyncSaveState(app, { base: updatedAt, snap: data, dirty: !pockSyncSame(pockSyncCollect(app), data) });
    })
    .catch(() => { /* offline / serveur down : dirty reste, re-push au prochain load */ });
}

function pockSyncMarkDirty(app) {
  if (pockSyncApplying || !pockSyncConfig()) return;
  const st = pockSyncState()[app] || {};
  if (!st.dirty) { st.dirty = true; pockSyncSaveState(app, st); }
  clearTimeout(pockSyncTimers[app]);
  pockSyncTimers[app] = setTimeout(() => {
    pockSyncTimers[app] = null;
    pockSyncPush(app);
  }, POCK_SYNC_DEBOUNCE_MS);
  pockSyncBadge();
}

// Hook every localStorage write so any save path in any app marks its
// group dirty — no per-app wiring, new save sites are covered for free.
// Guard on `this` so sessionStorage is untouched.
//
// Page périmée (panel 2026-12-21) : une fusion de sync réécrit localStorage
// mais la page garde sa copie en mémoire tant qu'elle n'a pas rechargé
// (rechargement en fin de boucle, sauté s'il a eu lieu il y a < 10 s). Une
// sauvegarde qui réécrit la liste entière effaçait alors le relevé reçu, et la
// sync poussait cette suppression. Pour chaque clé qu'une fusion a changée, on
// retient ce que la page pouvait avoir en mémoire (`pockSyncPageView`) ; une
// écriture de la page sur cette clé est fusionnée à 3 voies avec le stocké
// (listes à `id` : élément par élément ; réglage scalaire : l'écriture gagne).
const pockSyncPageView = {};

function pockSyncMergeWrite(view, written, stored) {
  return pockSyncMerge3(view, written, stored, (b, l, r) => {
    const m = pockSyncMergeLists(b, l, r, true);
    return m === null ? l : m;
  });
}

(function () {
  const origSet = Storage.prototype.setItem;
  const origRemove = Storage.prototype.removeItem;
  Storage.prototype.setItem = function (k, v) {
    k = String(k);
    const mine = this === window.localStorage && !pockSyncApplying;
    const stale = mine && Object.prototype.hasOwnProperty.call(pockSyncPageView, k);
    const stored = stale ? this.getItem(k) : null;
    origSet.call(this, k, stale && stored !== null ? pockSyncMergeWrite(pockSyncPageView[k], String(v), stored) : v);
    if (stale) pockSyncPageView[k] = String(v); // la page détient maintenant ce qu'elle a écrit
    if (this === window.localStorage) {
      const app = pockSyncAppFor(k);
      if (app) pockSyncMarkDirty(app);
    }
  };
  Storage.prototype.removeItem = function (k) {
    origRemove.call(this, k);
    if (this === window.localStorage) {
      const app = pockSyncAppFor(String(k));
      if (app) pockSyncMarkDirty(app);
    }
  };
})();

// Replace the local group keys with `data`. Returns true if anything
// actually changed (drives the reload).
// Blob partagé = entrée externe : un seul champ dangereux et rien n'est
// appliqué (le local reste, et remplace le blob au push qui suit).
function pockSyncUnsafe(app, data) {
  for (const k of Object.keys(data)) {
    const bad = typeof data[k] === 'string' && pockUnsafeField(data[k]);
    if (bad) { console.warn('pock sync: blob ' + app + ' refusé (' + k + bad + ')'); return true; }
  }
  return false;
}

// Écrire d'abord, supprimer ensuite : une écriture refusée (quota) lève avant
// tout effacement — l'état de sync n'est pas enregistré, le cycle suivant
// refusionne depuis des données intactes (panel 2026-12-21).
function pockSyncApply(app, data) {
  const current = pockSyncCollect(app);
  if (pockSyncSame(current, data) || pockSyncUnsafe(app, data)) return false;
  const keep = k => typeof data[k] === 'string' && pockSyncAppFor(k) === app;
  pockSyncApplying = true;
  try {
    Object.keys(data).forEach(k => {
      if (!keep(k) || current[k] === data[k]) return;
      if (!Object.prototype.hasOwnProperty.call(pockSyncPageView, k)) pockSyncPageView[k] = current[k];
      localStorage.setItem(k, data[k]);
    });
    Object.keys(current).forEach(k => {
      if (keep(k)) return;
      if (!Object.prototype.hasOwnProperty.call(pockSyncPageView, k)) pockSyncPageView[k] = current[k];
      localStorage.removeItem(k);
    });
  } finally {
    pockSyncApplying = false;
  }
  return true;
}

// Un cycle pour une app : relire le serveur, fusionner si un autre appareil
// a écrit depuis notre dernière sync, pousser s'il reste du local. Renvoie
// true si les données locales ont changé (la page doit recharger).
async function pockSyncRun(app, depth) {
  const cfg = pockSyncConfig();
  if (!cfg) return false;
  let remote = null;
  try {
    const resp = await pockSyncRequest(cfg, 'GET', app);
    if (resp.status !== 404) {
      if (!resp.ok) return false;
      remote = await resp.json();
    }
  } catch (_) { return false; } // offline / serveur down : l'app reste 100 % fonctionnelle
  const st = pockSyncState()[app];
  const synced = !!st && 'base' in st;
  const local = pockSyncCollect(app);
  const remoteAt = remote ? remote.updatedAt : null;
  if (synced && st.base === remoteAt) {            // serveur inchangé depuis notre dernière sync
    if (st.dirty) await pockSyncPush(app, false, depth);
    return false;
  }
  if (!remote) {                                    // pas (plus) de blob : pousser le local
    if (Object.keys(local).length) {
      pockSyncSaveState(app, { base: null, snap: {}, dirty: true });
      await pockSyncPush(app, false, depth);
    }
    return false;
  }
  const remoteData = remote.data || {};
  const merged = pockSyncUnsafe(app, remoteData) ? local
    : (synced && !st.dirty) ? remoteData
    : pockSyncMerge((synced && st.snap) || {}, local, remoteData);
  const changed = pockSyncApply(app, merged);
  const dirty = !pockSyncSame(merged, remoteData);
  pockSyncSaveState(app, { base: remoteAt, snap: remoteData, dirty: dirty });
  if (dirty) await pockSyncPush(app, false, depth);
  return changed;
}

// Les apps rendent depuis localStorage au chargement et gardent leurs données
// en mémoire : après une fusion, recharger — sinon la prochaine sauvegarde
// repartirait de la copie en mémoire. Garde anti-boucle : 1 reload / 10 s.
function pockSyncReload() {
  const last = +sessionStorage.getItem('pock-sync-reloaded') || 0;
  if (Date.now() - last < 10000) return;
  sessionStorage.setItem('pock-sync-reloaded', String(Date.now()));
  window.location.reload();
}

async function pockSyncPullAll() {
  if (!pockSyncConfig()) return;
  pockSyncLastPull = Date.now();
  let changed = false;
  for (const app in POCK_SYNC_APPS) {
    // Une app en erreur ne bloque pas le pull des suivantes (scan 2026-12-10, F2).
    try { if (await pockSyncRun(app)) changed = true; }
    catch (e) { console.warn('pock sync: ' + app + ' en erreur', e); }
  }
  if (changed) pockSyncReload();
}

// Mobile usage = open, add an entry, close: flush pending pushes when
// the tab goes hidden so the debounce can't swallow the last write.
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'hidden') return;
  for (const app in pockSyncTimers) {
    if (pockSyncTimers[app]) {
      clearTimeout(pockSyncTimers[app]);
      pockSyncTimers[app] = null;
      pockSyncPush(app, true);
    }
  }
});

// Retour au premier plan / retour du réseau : une PWA restée ouverte en
// mémoire (Android) ne recharge pas ses pages — sans relecture, la saisie
// d'un autre appareil n'apparaîtrait qu'au prochain chargement, et un envoi
// raté attendrait lui aussi. Au plus 1 relecture / 30 s. Jamais pendant une
// saisie : une fusion recharge la page (cf. pockSyncReload) et perdrait le
// champ en cours ; la relecture se fera au prochain retour.
const POCK_SYNC_FOREGROUND_MS = 30000;
let pockSyncLastPull = 0;

function pockSyncEditing() {
  const el = document.activeElement;
  if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return true;
  return Array.from(document.querySelectorAll('textarea, input:not([type]), input[type=text], input[type=number], input[type=search]'))
    .some(f => f.value !== f.defaultValue);
}

function pockSyncPullIfStale() {
  if (Date.now() - pockSyncLastPull < POCK_SYNC_FOREGROUND_MS || pockSyncEditing()) return;
  pockSyncPullAll();
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') pockSyncPullIfStale();
});
window.addEventListener('online', () => { pockSyncLastPull = 0; pockSyncPullIfStale(); });

// Bandeau « pas encore synchronisé » : une modif locale qu'aucun envoi n'a pu
// porter au serveur (hors ligne, serveur coupé). Masqué tant qu'un envoi est
// programmé ou en vol — il ne signale que l'échec, pas l'attente normale.
function pockSyncBadge() {
  if (!document.body) return;
  const st = pockSyncState();
  const pending = !!pockSyncConfig() && pockSyncInflight === 0
    && !Object.keys(pockSyncTimers).some(a => pockSyncTimers[a])
    && Object.keys(st).some(a => st[a] && st[a].dirty);
  let el = document.getElementById('pockSyncPending');
  if (!pending) { if (el) el.hidden = true; return; }
  if (!el) {
    el = document.createElement('button');
    el.type = 'button';
    el.id = 'pockSyncPending';
    el.className = 'sync-pending';
    el.textContent = '⏳ Pas encore synchronisé · Réessayer';
    el.addEventListener('click', () => { el.hidden = true; pockSyncPullAll(); });
    document.body.appendChild(el);
  }
  el.hidden = false;
}

pockSyncPullAll();

// État propre à l'appareil, ni exporté ni restauré par un import : un vieil
// état de sync ferait croire l'appareil à jour (la sync écraserait alors les
// données importées), un pock-device importé ferait partager le blob privé
// (hta) entre deux appareils, et le token de sync dans un fichier de
// sauvegarde partagé ouvrirait tous les blobs (audit 2026-10-11).
// pock-sync-meta : état d'avant 2026-10-11.
const POCK_DEVICE_LOCAL = {
  'pock-device': true, 'pock-sync-state': true, 'pock-sync-meta': true,
  'pock-sync-url': true, 'pock-sync-token': true
};

function pockImportFromJSON(json, mode) {
  mode = mode || 'merge'; // 'merge' | 'replace'
  let obj;
  try { obj = typeof json === 'string' ? JSON.parse(json) : json; }
  catch (_) { throw new Error('JSON invalide'); }
  if (!obj || typeof obj !== 'object' || !obj.data || typeof obj.data !== 'object') {
    throw new Error('Format invalide — ce fichier ne ressemble pas à un export Pock');
  }
  // Validé AVANT toute écriture (et avant l'effacement du mode replace).
  for (const [k, v] of Object.entries(obj.data)) {
    const bad = typeof v === 'string' && pockUnsafeField(v);
    if (bad) throw new Error('Import refusé — champ non sûr : ' + k + bad);
  }
  if (mode === 'replace') {
    pockListKeys().forEach(k => { if (!POCK_DEVICE_LOCAL[k]) localStorage.removeItem(k); });
  }
  // Fusion : une liste à `id` déjà présente est fusionnée élément par élément
  // (le fichier gagne sur un même id, ce qu'il n'a pas est gardé) ; avant le
  // 2026-12-21 la clé était remplacée et un relevé absent du fichier effacé.
  let count = 0;
  Object.entries(obj.data).forEach(([k, v]) => {
    if (typeof k === 'string' && k.startsWith(POCK_PREFIX) && !POCK_DEVICE_LOCAL[k] && typeof v === 'string') {
      const cur = mode === 'merge' ? localStorage.getItem(k) : null;
      const merged = cur === null ? null : pockSyncMergeLists(undefined, cur, v, true);
      localStorage.setItem(k, merged === null ? v : merged);
      count++;
    }
  });
  return count;
}
