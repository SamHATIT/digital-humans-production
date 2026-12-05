// Mission UI-S — captures de preuve (§5), sur mon Vite 127.0.0.1:3023.
// Exécution 196 rejouée par interception (rejeu.js) ; la @mention est en direct sur
// l'exécution 193 du compte de test (seule exception, dite dans le rapport).
// Usage : NODE_PATH=… node captures.js <répertoire de sortie>
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { installer } = require('./rejeu');

const BASE = 'http://127.0.0.1:3023';
const SORTIE = process.argv[2];
fs.mkdirSync(SORTIE, { recursive: true });
const BRIEF_135 = JSON.parse(fs.readFileSync(path.join('/tmp/uis_rejeu196',
  JSON.parse(fs.readFileSync('/tmp/uis_rejeu196/index.json', 'utf8'))['/api/projects/135'].fichier), 'utf8')).description;

const journal = {};

async function scene(browser, tok, nom, { chemin, w = 1440, h = 900, rejeu = {}, direct = false, action, plein = false }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: 'dark' });
  const page = await ctx.newPage();
  const erreurs = []; const externes = new Set(); const ecrituresDirectes = [];
  page.on('console', (m) => { if (m.type() === 'error') erreurs.push(m.text()); });
  page.on('pageerror', (e) => erreurs.push(String(e)));
  page.on('request', (q) => {
    const x = new URL(q.url());
    if (!['127.0.0.1', 'localhost'].includes(x.hostname)) externes.add(x.host);
    if (direct && q.method() !== 'GET' && x.pathname.startsWith('/api/')) ecrituresDirectes.push(`${q.method()} ${x.pathname}`);
  });
  await page.addInitScript((t) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', 'fr'); }, tok);
  const j = direct ? null : await installer(page, rejeu);
  // À un instant T simulé, l'horloge du navigateur est figée sur T (durées « en cours »).
  if (rejeu.instant) await page.clock.setFixedTime(new Date(`${rejeu.instant}Z`));
  await page.goto(BASE + chemin, { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  const note = action ? await action(page) : undefined;
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(SORTIE, `${nom}.png`), fullPage: plein });
  journal[nom] = {
    chemin, viewport: `${w}x${h}`, mode: direct ? 'direct (exécution 193, compte de test)' : 'rejeu 196',
    rejeu: direct ? undefined : { instant: rejeu.instant ?? null, statut_simule: rejeu.statut ?? null },
    erreurs_console: erreurs, hotes_externes: [...externes],
    non_servis: j?.nonServis ?? [], ecritures_interceptees: j?.ecritures ?? [], ecritures_reelles: ecrituresDirectes, note,
  };
  console.log(nom, JSON.stringify({ erreurs: erreurs.length, externes: [...externes], nonServis: j?.nonServis.length ?? 0 }));
  await ctx.close();
}

// Le fil suit la fin tant que le client ne remonte pas : une molette le « lâche ».
const lacher = async (page) => { await page.mouse.move(800, 400); await page.mouse.wheel(0, -400); await page.waitForTimeout(300); };

(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const browser = await chromium.launch();
  const seules = process.argv.slice(3);
  const faire = (n) => seules.length === 0 || seules.includes(n);
  const M = '/execution/196/monitor';

  if (faire('01_fil_defaut')) await scene(browser, tok, '01_fil_defaut', { chemin: M });

  if (faire('02_acte_passe_rouvert')) await scene(browser, tok, '02_acte_passe_rouvert', { chemin: M, action: async (p) => {
    await lacher(p);
    await p.locator('nav[aria-label="Actes de l’exécution"] button:visible', { hasText: 'Cas d’usage' }).first().click();
    await p.waitForTimeout(1500);
    return `panneau de détail ouvert : ${await p.locator('[data-testid="panneau-detail"]').count()}`;
  } });

  if (faire('03_lignes_activite')) await scene(browser, tok, '03_lignes_activite', {
    chemin: M,
    rejeu: { instant: '2026-12-05T16:40:00', statut: { status: 'running', execution_state: 'sds_phase3_running' },
      enCours: [{ agent: 'architect', message: null, progression: null, depuis: '2026-12-05T16:35:42' }],
      // La consommation rejouée est celle de FIN d'exécution : à 16:40 elle serait fausse, la carte est retirée.
      surcharge: (u, c) => (u.endsWith('/consommation-opus') ? { ...c, alerte: false } : c) },
    action: async (p) => {
      const blocs = p.locator('[data-testid="lignes-activite"]');
      const n = await blocs.count();
      // Déplie le bloc d'activité de l'acte en cours (le dernier) et celui de l'acte précédent.
      for (const i of [n - 2, n - 1]) if (i >= 0) await blocs.nth(i).locator('button').first().click();
      await p.waitForTimeout(800);
      await lacher(p);
      await blocs.nth(n - 2).scrollIntoViewIfNeeded();
      await blocs.nth(n - 2).evaluate((e) => e.scrollIntoView({ block: 'start' }));
      await p.evaluate(() => window.scrollBy(0, -80));
      return `${n} blocs d'activité ; carte de consentement retirée (consommation de fin d'exécution)`;
    },
  });

  if (faire('04_mention_reponse')) await scene(browser, tok, '04_mention_reponse', {
    chemin: '/execution/193/monitor', direct: true,
    action: async (p) => {
      const avant = await p.locator('[data-testid="message-agent"]').count();
      await p.locator('#studio-message').fill('@Marcus ');
      await p.locator('#studio-message').pressSequentially('peux-tu me montrer en un écran les grands choix d’architecture de ce projet ?', { delay: 5 });
      const t0 = Date.now();
      await p.locator('#studio-message').press('Enter');
      await p.waitForFunction((a) => document.querySelectorAll('[data-testid="message-agent"]').length > a, avant, { timeout: 300000 });
      await p.waitForTimeout(3000);
      await p.evaluate(() => window.scrollTo({ top: document.documentElement.scrollHeight }));
      return `réponse en ${Math.round((Date.now() - t0) / 1000)} s`;
    },
  });

  // Relecture (GET seulement) du même échange, cadrée sur la question du client.
  if (faire('04b_mention_question')) await scene(browser, tok, '04b_mention_question', {
    chemin: '/execution/193/monitor', direct: true,
    action: async (p) => {
      await lacher(p);
      const q = p.locator('[data-testid="message-client"]').last();
      await q.evaluate((e) => e.scrollIntoView({ block: 'start' }));
      await p.evaluate(() => window.scrollBy(0, -70));
      return (await q.innerText()).slice(0, 160);
    },
  });

  if (faire('05_livrable_olivia')) await scene(browser, tok, '05_livrable_olivia', { chemin: M, action: async (p) => {
    await lacher(p);
    const l = p.locator('[data-testid="livrable-fil"]', { hasText: /cas d’usage/i }).first();
    await l.evaluate((e) => e.scrollIntoView({ block: 'start' }));
    await p.evaluate(() => window.scrollBy(0, -140));
    return `livrables « cas d’usage » : ${await p.locator('[data-testid="livrable-fil"]', { hasText: /cas d’usage/i }).count()}`;
  } });

  if (faire('06_atelier_cas')) await scene(browser, tok, '06_atelier_cas', { chemin: M, action: async (p) => {
    await lacher(p);
    await p.getByRole('button', { name: /^Ouvrir les \d+ cas$/ }).first().click();
    await p.waitForSelector('[data-testid="atelier"]');
    await p.waitForTimeout(1500);
    return await p.locator('[data-testid="compte-atelier"]').first().innerText().catch(() => '');
  } });

  if (faire('07_salle_architecture')) await scene(browser, tok, '07_salle_architecture', {
    chemin: M,
    rejeu: { instant: '2026-12-05T16:50:00', statut: { status: 'waiting_architecture_validation', execution_state: 'waiting_architecture_validation' } },
    action: async (p) => { await p.waitForSelector('[data-testid="salle"]'); await p.waitForTimeout(1500); return 'salle affichée'; },
  });

  if (faire('08_carte_consentement')) await scene(browser, tok, '08_carte_consentement', {
    chemin: M,
    rejeu: { instant: '2026-12-05T17:10:00', statut: { status: 'running', execution_state: 'sds_phase3_running' } },
    action: async (p) => {
      await lacher(p);
      const c = p.locator('[data-testid="carte-consentement"]');
      await c.scrollIntoViewIfNeeded();
      await p.evaluate(() => window.scrollBy(0, 200));
      return `carte : ${await c.count()}, indisponible : ${await p.locator('[data-testid="consentement-indisponible"]').count()}`;
    },
  });

  if (faire('08b_carte_consentement_table_presente')) await scene(browser, tok, '08b_carte_consentement_table_presente', {
    chemin: M,
    rejeu: { instant: '2026-12-05T17:10:00', statut: { status: 'running', execution_state: 'sds_phase3_running' },
      surcharge: (u, c) => (u.endsWith('/consommation-opus') ? { ...c, complements: [], complements_indisponibles: null } : c) },
    action: async (p) => {
      await lacher(p);
      const c = p.locator('[data-testid="carte-consentement"]');
      await c.scrollIntoViewIfNeeded();
      await p.evaluate(() => window.scrollBy(0, 200));
      return 'simulé : table des compléments présente (la migration 030s n’est pas appliquée sur dh_ui_db)';
    },
  });

  for (const etape of ['09a_cadrage_prerempli', '09b_cadrage_contradiction']) {
    if (!faire(etape)) continue;
    await scene(browser, tok, etape, { chemin: '/projects/new', rejeu: {}, action: async (p) => {
      await p.locator('#brief').fill(BRIEF_135);
      await p.getByRole('button', { name: 'Lire le brief' }).click();
      await p.waitForSelector('[data-testid="formulaire-cadrage"]');
      if (etape === '09b_cadrage_contradiction') {
        // Le choix enregistré le 05/12 : greenfield, contre le brief.
        await p.getByRole('button', { name: 'Greenfield' }).click();
        await p.waitForSelector('[data-testid="contradiction"]');
      }
      return `contradictions : ${await p.locator('[data-testid="contradiction"]').count()}`;
    }, plein: true });
  }

  if (faire('10_mobile_390')) await scene(browser, tok, '10_mobile_390', { chemin: M, w: 390, h: 844 });

  await browser.close();
  const fichier = path.join(SORTIE, 'journal.json');
  const ancien = fs.existsSync(fichier) ? JSON.parse(fs.readFileSync(fichier, 'utf8')) : {};
  fs.writeFileSync(fichier, JSON.stringify({ ...ancien, ...journal }, null, 1));
})();
