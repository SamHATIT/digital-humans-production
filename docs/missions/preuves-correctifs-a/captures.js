// Captures des correctifs du lot A — usage : node captures.js <tag avant|apres> <outDir> [ecrans...]
// Écrans : br, archi, revue, experts, uc. Langues en/fr, largeurs 1440/768.
// Statuts simulés par interception réseau (aucune écriture en base) :
//   188 -> waiting_architecture_validation ; 189 -> waiting_expert_validation + porte after_expert_specs.
// Le remplissage de la revue BR est purement local (aucun envoi).
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3023';
const RX_MODIF = /À modifier|To change/;
const RX_OK = /^\s*OK\s*$/;
const RX_DETAILS = /View details|Voir le détail/;
const RX_REVISE = /Revise Architecture|Réviser l.architecture/i;

(async () => {
  const [tag, outDir, ...wanted] = process.argv.slice(2);
  const ecrans = wanted.length ? wanted : ['br', 'archi', 'revue', 'experts', 'uc'];
  fs.mkdirSync(outDir, { recursive: true });
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token; if (!tok) throw new Error('login ' + r.status);
  const browser = await chromium.launch();
  const mesures = {};
  const erreurs = {};

  for (const lang of ['en', 'fr']) for (const width of [1440, 768]) {
    const cle = `${lang}_${width}`;
    mesures[cle] = {}; erreurs[cle] = [];
    const nouvelle = async () => {
      const p = await browser.newPage({ viewport: { width, height: 1000 } });
      p.on('pageerror', e => erreurs[cle].push('pageerror: ' + String(e)));
      p.on('console', m => { if (m.type() === 'error') erreurs[cle].push(m.text()); });
      await p.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, lang]);
      return p;
    };
    const nom = (e) => `${outDir}/${tag}_${e}_${lang}_${width}.png`;

    // ---------------------------------------------------------------- BR (mode revue)
    if (ecrans.includes('br')) {
      const page = await nouvelle();
      await page.goto(`${BASE}/br-validation/129?executionId=190`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(2000);
      const c1 = page.locator('article').filter({ hasText: 'BR-001' }).first();
      await c1.locator('[data-review-element="BR-001"] button').filter({ hasText: RX_MODIF }).click();
      await c1.locator('[data-review-element="BR-001"] textarea').fill('Also handle emails sent to billing@ (correctifs A).');
      const c2 = page.locator('article').filter({ hasText: 'BR-002' }).first();
      await c2.locator('[data-review-element="BR-002"] button').filter({ hasText: RX_OK }).click();
      await page.waitForTimeout(300);
      const barre = page.locator('div.border-y').first();
      await barre.evaluate(el => { el.scrollIntoView(); window.scrollBy(0, -110); });
      await page.waitForTimeout(400);
      await page.screenshot({ path: nom('br'), fullPage: false });
      mesures[cle].br_compteurs = (await barre.innerText()).replace(/\s+/g, ' ');
      const aide = page.locator('[data-revue-br]');
      mesures[cle].br_aide = (await aide.count()) ? (await aide.innerText()).replace(/\s+/g, ' ') : null;
      await page.close();
    }

    // ---------------------------------------------------------------- Architecture (187, conception)
    if (ecrans.includes('archi') || ecrans.includes('uc')) {
      const page = await nouvelle();
      await page.goto(`${BASE}/execution/187/monitor`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(2000);
      const viewer = () => page.locator('div.bg-ink-2.border.rounded-2xl').filter({ has: page.locator('h3') }).last();
      const ouvrir = async (acte, titre) => {
        await page.getByText(acte).first().click(); await page.waitForTimeout(1500);
        const card = viewer().locator(':scope > div.space-y-3 > div').filter({ has: page.locator('h4', { hasText: titre }) }).first();
        await card.getByRole('button', { name: RX_DETAILS }).click(); await page.waitForTimeout(3000);
        return card;
      };
      if (ecrans.includes('archi')) {
        const card = await ouvrir(/^acte? ii · architecture$/i, 'Architect Solution Design');
        const dm = card.locator('[data-section="data_model"]');
        await dm.screenshot({ path: nom('archi_modele') });
        // Fenêtre réelle après défilement jusqu'au tableau (question de la barre de navigation).
        await dm.locator('table').first().evaluate(el => el.scrollIntoView({ block: 'center' }));
        await page.waitForTimeout(400);
        await page.screenshot({ path: nom('archi_fenetre'), fullPage: false });
        const diag = dm.locator('svg[id^="mermaid"]').first();
        if (await diag.count()) {
          await diag.evaluate(el => el.scrollIntoView({ block: 'center' }));
          await page.waitForTimeout(300);
          await page.screenshot({ path: nom('archi_schema'), fullPage: false });
        }
        mesures[cle].archi = await dm.evaluate((sec) => {
          const tables = [...sec.querySelectorAll('table')].map((t) => {
            const sc = t.parentElement; const tr = t.getBoundingClientRect(); const pr = sc.getBoundingClientRect();
            const coupes = [...t.querySelectorAll('td span, td')].filter((e) => getComputedStyle(e).webkitLineClamp !== 'none' && e.scrollHeight > e.clientHeight + 1).length;
            return { table_w: Math.round(tr.width), parent_w: Math.round(pr.width), parent_scrollW: sc.scrollWidth, parent_clientW: sc.clientWidth, parent_overflowX: getComputedStyle(sc).overflowX, cellules_tronquees: coupes };
          });
          const svg = sec.querySelector('svg[id^="mermaid"]');
          const vb = svg?.viewBox?.baseVal;
          const sr = svg?.getBoundingClientRect();
          return { tables, svg: svg ? { rendu_w: Math.round(sr.width), rendu_h: Math.round(sr.height), viewBox_w: vb ? Math.round(vb.width) : null, echelle: vb && vb.width ? +(sr.width / vb.width).toFixed(3) : null } : null };
        });
        // Les ancêtres qui coupent (overflow hidden/auto/clip) entre la section et le body.
        mesures[cle].archi_ancetres = await dm.evaluate((sec) => {
          const out = []; let e = sec.parentElement;
          while (e && e !== document.body) {
            const cs = getComputedStyle(e);
            if (cs.overflowX !== 'visible' || cs.overflow !== 'visible') out.push(`${e.tagName.toLowerCase()}.${[...e.classList].slice(0, 6).join('.')} overflowX=${cs.overflowX} w=${Math.round(e.getBoundingClientRect().width)}`);
            e = e.parentElement;
          }
          return out;
        });
        const agrandir = dm.getByRole('button', { name: /Enlarge|Agrandir/ });
        if (await agrandir.count()) {
          await agrandir.first().click(); await page.waitForTimeout(800);
          await page.screenshot({ path: nom('archi_plein_ecran'), fullPage: false });
          const dlg = page.locator('[role="dialog"]');
          mesures[cle].plein_ecran = (await dlg.count()) ? await dlg.evaluate((d) => {
            const s = d.querySelector('svg[id^="mermaid"]'); const vb = s?.viewBox?.baseVal; const r = s?.getBoundingClientRect();
            return { rendu_w: Math.round(r?.width || 0), viewBox_w: vb ? Math.round(vb.width) : null };
          }) : null;
          await page.keyboard.press('Escape'); await page.waitForTimeout(300);
          mesures[cle].plein_ecran_ferme_par_echap = (await page.locator('[role="dialog"]').count()) === 0;
        }
        await card.getByRole('button', { name: /Collapse|Replier/ }).click();
        await page.getByText(/^acte? ii · architecture$/i).first().click(); await page.waitForTimeout(500);
      }
      if (ecrans.includes('uc')) {
        const card = await ouvrir(/^acte? ii · (use cases|cas d.usage)$/i, 'Ba Use Cases');
        await card.locator('[data-uc="UC-004-02"] > button').click(); await page.waitForTimeout(500);
        await card.locator('[data-br="BR-004"]').screenshot({ path: nom('uc') });
        mesures[cle].uc_texte = (await card.locator('[data-br="BR-004"]').innerText()).slice(0, 1500);
      }
      await page.close();
    }

    // ---------------------------------------------------------------- Revue d'architecture (188, statut simulé)
    if (ecrans.includes('revue')) {
      const page = await nouvelle();
      await page.route('**/api/pm-orchestrator/execute/188/progress', async (route) => {
        try {
          const resp = await route.fetch(); const j = await resp.json();
          j.status = 'waiting_architecture_validation';
          await route.fulfill({ response: resp, json: j });
        } catch { /* page fermée pendant un rafraîchissement */ }
      });
      await page.goto(`${BASE}/execution/188/monitor`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(3000);
      const panneau = page.locator('div.bg-indigo\\/10.border').filter({ has: page.getByRole('button', { name: RX_REVISE }) }).first();
      await panneau.evaluate(el => el.setAttribute('data-capture-panneau', '1'));
      await panneau.screenshot({ path: nom('revue_onglet') });
      mesures[cle].revue_svg = await panneau.evaluate((p) => {
        const s = p.querySelector('svg[id^="mermaid"]'); const vb = s?.viewBox?.baseVal; const r = s?.getBoundingClientRect();
        return s ? { rendu_w: Math.round(r.width), viewBox_w: vb ? Math.round(vb.width) : null, echelle: vb && vb.width ? +(r.width / vb.width).toFixed(3) : null } : null;
      });
      await page.locator('[data-capture-panneau]').getByRole('button', { name: RX_REVISE }).click(); await page.waitForTimeout(1500);
      const zone = page.locator('[data-revue-architecture]');
      await zone.locator('[data-review-element="security_model"] button').filter({ hasText: RX_MODIF }).click();
      await zone.locator('[data-review-element="security_model"] textarea').fill('Add a dedicated permission set for support supervisors (correctifs A).');
      await zone.locator('[data-review-element="data_model"] button').filter({ hasText: RX_OK }).click();
      await page.waitForTimeout(300);
      await page.locator('[data-capture-panneau]').screenshot({ path: nom('revue_remplie') });
      const mesureTables = (racine) => [...racine.querySelectorAll('table')].filter(t => t.offsetParent).map(t => {
        const sc = t.parentElement; return { table_w: Math.round(t.getBoundingClientRect().width), scrollW: sc.scrollWidth, clientW: sc.clientWidth, overflowX: getComputedStyle(sc).overflowX };
      });
      mesures[cle].revue_tables_zone = await zone.evaluate(mesureTables);
      mesures[cle].revue_tables_onglet = await page.locator('[data-capture-panneau] div.min-h-\\[200px\\]').evaluate(mesureTables);
      mesures[cle].revue_texte = (await zone.locator(':scope > div').first().innerText()).replace(/\s+/g, ' ');
      await page.close();
    }

    // ---------------------------------------------------------------- Porte des experts (189, statut simulé)
    if (ecrans.includes('experts')) {
      const page = await nouvelle();
      await page.route('**/api/pm-orchestrator/execute/189/progress', async (route) => {
        try {
          const resp = await route.fetch(); const j = await resp.json();
          j.status = 'waiting_expert_validation';
          await route.fulfill({ response: resp, json: j });
        } catch { /* page fermée pendant un rafraîchissement */ }
      });
      await page.route('**/api/pm-orchestrator/execute/189/validation-gate', route => route.fulfill({ json: {
        execution_id: 189, history: [],
        pending: { gate: 'after_expert_specs', gate_label: 'Expert Specifications Review', paused_at: '2026-12-02T17:00:00Z',
          deliverables: { phase: 'phase4', completed_experts: ['qa', 'devops', 'data', 'trainer'] } } } }));
      await page.goto(`${BASE}/execution/189/monitor`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(3000);
      const z = page.locator('[data-revue-experts]');
      await z.locator('[data-review-element="qa"] button').filter({ hasText: RX_MODIF }).click();
      await z.locator('[data-review-element="qa"] textarea').fill('Add load tests at 10,000 requests/day (correctifs A).');
      await z.locator('[data-review-element="devops"] button').filter({ hasText: RX_OK }).click();
      await z.locator('[data-expert="qa"] > div > button').first().click();
      await page.waitForTimeout(2000);
      const gate = page.locator('div.bg-plum\\/10').first();
      await gate.screenshot({ path: nom('experts') });
      mesures[cle].experts_texte = (await gate.innerText()).slice(0, 1500).replace(/\s+/g, ' ');
      await page.close();
    }
  }
  fs.writeFileSync(`${outDir}/${tag}_mesures.json`, JSON.stringify(mesures, null, 2));
  fs.writeFileSync(`${outDir}/${tag}_console_errors.json`, JSON.stringify(erreurs, null, 2));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
