// S7 (23/12/2026) — choix de 1, 2 ou 3 cas par exigence, dans le studio et sur la page des exigences.
// Serveur simulé : le harnais vérifie l'affichage et ce qui est envoyé, pas la formule du coût.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';

let ko = 0;
const verifier = (ok, libelle) => { console.log(ok ? 'OK ' : 'KO ', libelle); if (!ok) ko++; };
const b = await chromium.launch();

async function ouvrir(vue, { lang = 'fr', indisponible = null, largeur = 1400 } = {}) {
  const p = await b.newPage({ viewport: { width: largeur, height: 1000 } });
  const etat = { brs: ['BR-001', 'BR-002', 'BR-003'], resume: null, erreurs: [] };
  p.on('pageerror', (e) => etat.erreurs.push(e.message));
  p.on('dialog', (d) => d.accept());
  await p.addInitScript((l) => window.localStorage.setItem('studio.lang', l), lang);
  await p.route('**/api/**', async (route) => {
    const r = route.request();
    const chemin = new URL(r.url()).pathname;
    const json = (o) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(o) });
    if (chemin === '/api/br/4') {
      return json({ total: etat.brs.length, pending: etat.brs.length, brs: etat.brs.map((id, i) => ({ id: i + 1, br_id: id, category: 'Other',
        requirement: `Exigence ${id}`, priority: 'must', status: 'pending', source: 'extracted', original_text: null, client_notes: null, order_index: i })) });
    }
    if (r.method() === 'DELETE') { etat.brs.pop(); return json({}); }
    if (chemin === '/api/pm-orchestrator/execute/9/choix-cas-usage') {
      const n = etat.brs.length;
      return json({ exigences: n, defaut: 2, indisponible, options: [1, 2, 3].map((c) => ({ cas_par_exigence: c, uc_max: n * c, credits: indisponible ? null : 1000 + 100 * n * c })) });
    }
    if (chemin === '/api/pm-orchestrator/execute/9/resume') { etat.resume = JSON.parse(r.postData()); return json({}); }
    return json({});
  });
  await p.goto(`http://127.0.0.1:8199/?vue=${vue}`);
  await p.getByTestId('choix-cas-par-exigence').waitFor({ timeout: 8000 });
  return { p, etat, bloc: p.getByTestId('choix-cas-par-exigence') };
}
const texte = async (bloc) => (await bloc.innerText()).replace(/\u00a0|\u202f/g, ' ');

for (const [vue, bouton] of [['salle_exigences', /Valider les exigences/i], ['page_exigences', /Approuver et continuer/i]]) {
  let { p, etat, bloc } = await ouvrir(vue);
  const t = await texte(bloc);
  verifier(await bloc.locator('input[value="2"]').isChecked(), `${vue} : 2 cas cochés par défaut`);
  verifier(/jusqu’à 3 cas, environ 1 300 crédits/.test(t) && /jusqu’à 6 cas, environ 1 600/.test(t) && /jusqu’à 9 cas, environ 1 900/.test(t), `${vue} : un coût par choix`);
  if (vue === 'salle_exigences') await p.screenshot({ path: '/tmp/choix_salle.png' });
  await bloc.getByText('3 cas maximum par exigence').click();
  verifier(await bloc.locator('input[value="3"]').isChecked() && !(await bloc.locator('input[value="2"]').isChecked()), `${vue} : le clic change le choix`);
  await p.getByRole('button', { name: bouton }).click();
  await p.waitForTimeout(400);
  verifier(etat.resume?.cas_par_exigence === 3, `${vue} : 3 transmis (${JSON.stringify(etat.resume)})`);
  verifier(etat.erreurs.length === 0, `${vue} : aucune erreur de page ${etat.erreurs}`);
  await p.close();

  ({ p, etat, bloc } = await ouvrir(vue));
  await bloc.locator('input[value="2"]').focus();
  await p.keyboard.press('ArrowLeft');
  verifier(await bloc.locator('input[value="1"]').isChecked(), `${vue} : choix au clavier`);
  await p.close();

  ({ p, etat, bloc } = await ouvrir(vue, { indisponible: 'x', lang: 'en' }));
  verifier(/The cost could not be estimated/.test(await texte(bloc)) && !/credits/.test(await texte(bloc)), `${vue} : coût indisponible dit, en anglais`);
  await p.getByRole('button', { name: /Validate the requirements|Approve and continue/i }).click();
  await p.waitForTimeout(400);
  verifier(etat.resume && !('cas_par_exigence' in etat.resume), `${vue} : sans choix, le serveur applique son défaut`);
  await p.close();
}
{
  const { p, bloc } = await ouvrir('page_exigences');
  await p.getByRole('button', { name: 'Supprimer' }).first().click({ force: true });
  await p.waitForTimeout(500);
  verifier(/jusqu’à 4 cas, environ 1 400/.test(await texte(bloc)), 'page : coût relu après la suppression d’une exigence');
  await bloc.screenshot({ path: '/tmp/choix_page.png' });
  await p.close();
  const m = await ouvrir('page_exigences', { largeur: 390 });
  verifier(await m.bloc.evaluate((e) => e.scrollWidth <= e.clientWidth + 1), 'page : pas de débordement à 390 px');
  await m.p.close();
}
await b.close();
console.log(ko ? `${ko} contrôle(s) en échec` : 'Tous les contrôles passent');
process.exit(ko ? 1 : 0);
