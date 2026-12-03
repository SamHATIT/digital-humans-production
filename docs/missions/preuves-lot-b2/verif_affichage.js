// Lot B2 — état de l'affichage d'un historique OpenUI après rechargement (F2 langues, F3 réponses réaffichées).
// Usage : node verif_affichage.js <BASE> <EXEC> <en|fr> <dossier_captures> <prefixe>
const { chromium } = require('playwright');
const fs = require('fs');
const [BASE, EXEC, LANG, OUT, PREFIXE] = process.argv.slice(2);
// Textes portés par les composants (pas écrits par le modèle).
const FR = ['Arbitrage', 'Choisir', 'recommandé', 'Recommandation :', 'Choix : ', "Point d'étape", 'Envoyer', 'Oui', 'Non', 'Choix retenu', 'retenu'];
const EN = ['Decision', 'Choose', 'recommended', 'Recommendation:', 'Choice: ', 'Status update', 'Send', 'Yes', 'No', 'Chosen', 'chosen'];
// Insensible à la casse (text-transform: uppercase change innerText), mot entier.
const echappe = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const trouve = (texte, x) => new RegExp(`(^|[^\\p{L}])${echappe(x.trim())}($|[^\\p{L}])`, 'iu').test(texte);
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token; if (!tok) throw new Error('login ' + r.status);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1500, height: 1600 } });
  const externes = [];
  page.on('request', (q) => { const u = new URL(q.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname)) externes.push(u.host); });
  await page.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, LANG]);
  await page.goto(`${BASE}/execution/${EXEC}/monitor`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: /^Chat$/ }).first().click();
  await page.waitForTimeout(1500);
  const choisirAgent = async (nom) => {
    await page.locator('aside header button').first().click();
    await page.locator('aside').getByText(nom, { exact: false }).last().click();
    await page.waitForTimeout(2000);
  };
  const mesure = async (agent) => {
    await choisirAgent(agent);
    const ui = page.locator('[data-testid=openui-message]');
    const texteUi = (await ui.allInnerTexts()).join('\n');
    const resumes = await page.locator('[data-testid=openui-resume-reponse] li').allInnerTexts();
    const m = {
      messages_openui: await ui.count(),
      deja_repondu: await page.locator('[data-testid=openui-deja-repondu]').allInnerTexts(),
      cases_cochees: await page.locator('[data-testid=openui-question-form] input:checked').count(),
      champs_remplis: await page.locator('[data-testid=openui-question-form] input[type=number], [data-testid=openui-question-form] textarea')
        .evaluateAll((els) => els.filter((e) => e.value !== '').length),
      reponses_marquees_visibles: await page.locator('[data-testid=openui-reponse-retenue]').count(),
      option_retenue: await page.locator('[data-testid=openui-option-retenue]').count(),
      boutons_actifs: await page.locator('[data-testid=openui-message] button:not([disabled])').count(),
      resume_bulle_client: resumes,
      libelles_fr: FR.filter((x) => trouve(texteUi, x)),
      libelles_en: EN.filter((x) => trouve(texteUi, x)),
      // Où apparaît chaque libellé (pour distinguer texte du composant et texte du modèle).
      extraits: Object.fromEntries([...FR, ...EN].filter((x) => trouve(texteUi, x)).map((x) => {
        const m = new RegExp(`(^|[^\\p{L}])${echappe(x.trim())}($|[^\\p{L}])`, 'iu').exec(texteUi);
        const i = m ? m.index : 0;
        return [x, texteUi.slice(Math.max(0, i - 40), i + 40).replace(/\n/g, ' ⏎ ')];
      })),
    };
    if (await ui.count()) await ui.last().evaluate((e) => e.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${OUT}/${PREFIXE}_${agent.toLowerCase()}_${LANG}.png` });
    return m;
  };
  const sortie = { base: BASE, exec: EXEC, lang: LANG, Sophie: await mesure('Sophie'), Marcus: await mesure('Marcus') };
  sortie.externes = [...new Set(externes)];
  console.log(JSON.stringify(sortie));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
