// Mission UI-S — interception Playwright : sert au navigateur les réponses de l'exécution 196
// produites par le code des routes (rejeu_196.py), et intercepte toute écriture.
// Option « à l'instant T » : ne garde que les événements, livrables et messages réels
// antérieurs à T, et pose un statut (simulé, dit comme tel dans le rapport).
const fs = require('fs');
const path = require('path');

const DIR = '/tmp/uis_rejeu196';

function charger() {
  const index = JSON.parse(fs.readFileSync(path.join(DIR, 'index.json'), 'utf8'));
  const lire = (u) => JSON.parse(fs.readFileSync(path.join(DIR, index[u].fichier), 'utf8'));
  return { index, lire };
}

const ms = (at) => Date.parse(/(?:[zZ]|[+-]\d\d:?\d\d)$/.test(at) ? at : `${at}Z`);

/**
 * @param page Playwright
 * @param opts { instant?: ISO, statut?: {status, execution_state}, enCours?: [], surcharge?: (u, corps) => corps }
 * @returns journal { servis: [], ecritures: [], nonServis: [] }
 */
async function installer(page, opts = {}) {
  const { index, lire } = charger();
  const journal = { servis: [], ecritures: [], nonServis: [] };
  const T = opts.instant ? ms(opts.instant) : null;
  const avant = (at) => T === null || !at || ms(at) <= T;

  const transformer = (u, corps) => {
    if (T === null && !opts.statut) return corps;
    if (u.endsWith('/progress') && opts.statut) return { ...corps, ...opts.statut };
    if (u.endsWith('/activite')) {
      return {
        ...corps,
        evenements: corps.evenements.filter((e) => avant(e.fin || e.at)),
        en_cours: opts.enCours ?? [],
      };
    }
    if (u.endsWith('/previews')) return corps.filter((p) => avant(p.created_at));
    if (u.includes('/chat/history')) return { ...corps, messages: corps.messages.filter((m) => avant(m.timestamp)) };
    return corps;
  };

  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const u = url.pathname + url.search;
    const concerne = /\/(196|135)(\/|$|\?)/.test(u) || u.includes('/deliverables/12');
    if (req.method() !== 'GET') {
      if (concerne) {
        journal.ecritures.push(`${req.method()} ${u} ${req.postData() || ''}`);
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(opts.reponseEcriture?.(u, req.postData()) ?? { intercepte: true }) });
      }
      return route.continue();
    }
    if (index[u]) {
      journal.servis.push(u);
      const corps = lire(u);
      const servi = opts.surcharge ? opts.surcharge(u, transformer(u, corps)) : transformer(u, corps);
      return route.fulfill({ status: index[u].statut, contentType: 'application/json', body: JSON.stringify(servi) });
    }
    if (concerne) {
      journal.nonServis.push(u);
      return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ detail: 'non rejoué' }) });
    }
    return route.continue();
  });
  return journal;
}

module.exports = { installer, charger };
