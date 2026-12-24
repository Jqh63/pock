// Format : pock-v<génération>-<YYYY-MM-DD><lettre si 2e déploiement du jour>.
// La date bouge à CHAQUE déploiement ; la génération seulement sur une refonte
// de fond. Seul marqueur de version : common.js en dérive le libellé affiché
// (« v1 · 2026-11-07a », pied de page de chaque app). Convention : CLAUDE.md.
const CACHE_NAME = 'pock-v1-2026-12-24c';
// Sans l'un d'eux l'app ne marche pas hors ligne : tous présents, ou pas de
// nouvelle version.
const CORE = [
  './',
  './index.html',
  './suivi-km-loa.html',
  './covoiturage-rando.html',
  './bibliotheque.html',
  './hta.html',
  './common.css',
  './common.js',
  './manifest.json'
];
const ICONS = [
  './icon-192-v2.png',
  './icon-512-v2.png',
  './apple-touch-icon-v2.png',
  './icon-maskable-v2.png',
  './icon-monochrome-v2.png'
];

// Tout télécharger PUIS créer le cache : un fichier essentiel manqué fait
// échouer l'install, l'ancienne version et son cache restent en place et le
// navigateur réessaie à la prochaine recherche de mise à jour. Avant le
// 2026-12-24 l'échec était ignoré et l'ancien cache effacé ⇒ page blanche hors
// ligne. Le cache n'existe donc que complet : common.js en tire la version.
// Request{cache:'reload'} : lecture réseau fraîche, sinon le cache HTTP du
// navigateur peut servir une copie périmée (acquis de la PWA WoL).
function precache() {
  const get = f => fetch(new Request(f, { cache: 'reload' })).then(r => {
    if (!r.ok) throw new Error(f + ' : HTTP ' + r.status);
    return r;
  });
  const icons = ICONS.map(f => get(f).catch(() => null));
  return Promise.all(CORE.map(get)).then(core =>
    Promise.all(icons).then(ic => caches.open(CACHE_NAME).then(c => Promise.all(
      core.map((r, i) => c.put(CORE[i], r))
        .concat(ic.map((r, i) => r && c.put(ICONS[i], r).catch(() => {})))
    ))));
}

self.addEventListener('install', e => {
  // skipWaiting() : prendre la main sans attendre la fermeture des onglets.
  // L'activation attend quand même la fin du précache (waitUntil).
  e.waitUntil(precache());
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k))))
      // Self-heal : le navigateur peut évincer CacheStorage (pression
      // stockage, nettoyage partiel) en gardant la registration — re-précache
      // si le cache est vide. Le refill sur miss (fetch ci-dessous) couvre le
      // reste de la vie du SW.
      .then(() => caches.open(CACHE_NAME))
      .then(c => c.keys().then(keys => keys.length ? null : precache().catch(() => {})))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  // sw.js jamais servi ni mis en cache ici : la marque ✓ « dernière version
  // publiée » (common.js) le relit pour comparer au serveur. Servi depuis ce
  // cache, il donnait la version qui tourne ⇒ ✓ à tort après un déploiement.
  if (new URL(e.request.url).pathname.endsWith('/sw.js')) return;
  e.respondWith(
    caches.match(e.request).then(cached => {
      if (cached) return cached;
      // cache:'reload' : sur miss, bypass du cache HTTP navigateur (copie
      // potentiellement périmée) — on veut le réseau réel avant de re-cacher.
      return fetch(e.request, { cache: 'reload' }).then(resp => {
        // Ne cacher que les réponses same-origin OK (évite les opaques cross-origin)
        if (resp && resp.status === 200 && resp.type === 'basic') {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then(c => c.put(e.request, clone));
        }
        return resp;
      });
    }).catch(() => e.request.mode === 'navigate' ? caches.match('./index.html') : undefined)
  );
});
