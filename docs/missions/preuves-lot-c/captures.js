// Lot C — captures et vérifications des vues interactives.
// usage : node captures.js <lang en|fr> <largeur> <dossier> [exécution rejouée]
// Sans exécution rejouée : exécution 187 via l'API réelle (backend 8022, lecture seule).
// Avec : les réponses de l'API sont servies depuis /tmp/lotC/donnees/<X> (extraction en lecture seule).
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3024';
const [lang, largeur, out, rejeu] = process.argv.slice(2);
const W = Number(largeur);
const EX = rejeu || '187';
const tag = `${rejeu ? 'rejeu' + rejeu : 'ex187'}_${lang}_${W}`;
const log = [];
const ok = (cond, msg) => { if (!cond) throw new Error('ÉCHEC : ' + msg); log.push('ok  ' + msg); };
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token; if (!tok) throw new Error('login ' + r.status);
  const fr = lang === 'fr';
  const L = (en, frs) => (fr ? frs : en);
  const b = await chromium.launch();
  const page = await b.newPage({ viewport: { width: W, height: 1000 } });
  const erreurs = [];
  page.on('pageerror', e => erreurs.push('pageerror: ' + e));
  page.on('console', m => { if (m.type() === 'error') erreurs.push('console: ' + m.text()); });
  await page.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, lang]);
  if (rejeu) {
    const dir = `/tmp/lotC/donnees/${rejeu}`;
    await page.route(new RegExp(`/api/deliverables/executions/${rejeu}/previews$`), rt => rt.fulfill({ path: `${dir}/previews.json`, contentType: 'application/json' }));
    await page.route(new RegExp(`/api/deliverables/executions/${rejeu}/use-cases$`), rt => rt.fulfill({ path: `${dir}/use_cases.json`, contentType: 'application/json' }));
    await page.route(/\/api\/deliverables\/(\d+)$/, rt => {
      const id = rt.request().url().match(/(\d+)$/)[1];
      const f = `${dir}/d_${id}.json`;
      return fs.existsSync(f) ? rt.fulfill({ path: f, contentType: 'application/json' }) : rt.fulfill({ status: 404, body: '{}' });
    });
  }
  const shot = async (nom) => { await page.waitForTimeout(400); await page.screenshot({ path: `${out}/${tag}_${nom}.png` }); };
  const url = (q) => `${BASE}/execution/${EX}/vues${q}`;
  const attendreVue = async (v) => { await page.locator(`[data-vue="${v}"]`).first().waitFor({ timeout: 20000 }); };

  // Entrée depuis le suivi (exécution réelle seulement, une fois)
  if (!rejeu && W === 1440) {
    await page.goto(`${BASE}/execution/${EX}/monitor`, { waitUntil: 'networkidle' });
    await page.getByText(fr ? /^acte ii · cas d.usage$/i : /^act ii · use cases$/i).first().click();
    const lien = page.locator('[data-lien-vues]');
    await lien.waitFor({ timeout: 15000 });
    ok((await lien.innerText()).includes(L('Interactive views', 'Vues interactives')), 'lien « vues interactives » dans le visualiseur de livrables');
    await lien.click();
    await attendreVue('carte');
    ok(page.url().includes(`/execution/${EX}/vues?vue=carte`), 'le lien mène à la carte');
  }

  // C1 — carte non filtrée
  await page.goto(url('?vue=carte'), { waitUntil: 'networkidle' });
  await attendreVue('carte');
  const nCartes = await page.locator('[data-uc-carte]').count();
  await shot('C1_carte');
  if (nCartes === 0) log.push(`--  carte : aucun UC (${(await page.locator('[data-vue="carte"], main p').first().innerText()).slice(0, 160)})`);
  else {
  ok(nCartes > 0, `carte : ${nCartes} UC affichés`);
  // C1 — filtrée : objet le plus cité, puis recherche
  const objOpts = await page.locator('select[aria-label="' + L('Filter by object', 'Filtrer par objet') + '"] option').allInnerTexts();
  const meilleur = objOpts.slice(1).map(o => [o.replace(/ \(\d+\)$/, ''), Number((o.match(/\((\d+)\)$/) || [])[1])]).sort((a, b) => b[1] - a[1])[0];
  if (meilleur) {
    await page.selectOption('select[aria-label="' + L('Filter by object', 'Filtrer par objet') + '"]', meilleur[0]);
    await page.waitForTimeout(500);
    const n = await page.locator('[data-uc-carte]').count();
    ok(n === meilleur[1], `filtre objet ${meilleur[0]} : ${n} UC affichés = ${meilleur[1]} annoncés dans la liste`);
    ok(new URL(page.url()).searchParams.get('objet') === meilleur[0], 'le filtre est dans l\'URL');
    await shot('C1_carte_filtree');
  }
  // C1 — UC ouverte
  const premiere = page.locator('[data-uc-carte]').first();
  const idUc = await premiere.getAttribute('data-uc-carte');
  await premiere.click();
  await page.locator('[data-panneau]').waitFor();
  ok((await page.locator('[data-panneau]').innerText()).includes(idUc), `panneau ouvert sur ${idUc}, carte toujours là (${await page.locator('[data-uc-carte]').count()} cartes)`);
  await shot('C1_uc_ouverte');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  ok(await page.locator('[data-panneau]').count() === 0, 'Échap ferme le panneau');
  }

  // C2 — schéma : clic réel sur un nœud du SVG
  await page.goto(url('?vue=schema'), { waitUntil: 'networkidle' });
  await attendreVue('schema');
  const noeuds = page.locator('[data-schema-erd] g.node[id*="-entity-"]');
  await page.waitForTimeout(1500);
  const nN = await noeuds.count();
  if (nN > 0) {
    // objet du modèle le plus cité par les UC, s'il est dessiné ; sinon le premier nœud
    const ids = await noeuds.evaluateAll(gs => gs.map(g => g.id));
    let cible = ids[0];
    for (const nom of ['Case', 'Asset', 'Account', 'Opportunity', 'Contact']) { const f = ids.find(i => i.includes(`-entity-${nom}-`)); if (f) { cible = f; break; } }
    const nom = cible.match(/-entity-([A-Za-z0-9_]+)-\d+$/)[1];
    await page.locator(`[id="${cible}"]`).click();
    await page.locator('[data-panneau]').waitFor();
    ok(new URL(page.url()).searchParams.get('objet') !== null, `clic sur le nœud ${nom} : objet dans l'URL (${new URL(page.url()).searchParams.get('objet')})`);
    ok(await page.locator(`[id="${cible}"]`).getAttribute('aria-pressed') === 'true', 'nœud choisi mis en évidence (aria-pressed)');
    const panneau = await page.locator('[data-panneau]').textContent();
    ok(panneau.includes(L('Relationships', 'Relations')) && panneau.includes(L('Automation touching it', 'Automatisations qui le touchent')) && panneau.includes(L("Olivia's use cases citing it", "Use cases d'Olivia qui le citent")), 'panneau : champs, relations, automatisations, UC');
    await shot('C2_schema_objet');
    // Clavier : Échap, puis focus sur un nœud et Entrée
    await page.keyboard.press('Escape'); await page.waitForTimeout(300);
    const autre = ids.find(i => i !== cible) || cible;
    await page.locator(`[id="${autre}"]`).focus(); await page.keyboard.press('Enter');
    await page.locator('[data-panneau]').waitFor();
    ok((await page.locator('[data-panneau]').innerText()).includes(autre.match(/-entity-([A-Za-z0-9_]+)-\d+$/)[1]), 'clavier : Entrée sur un nœud ouvre son panneau');
    await page.keyboard.press('Escape'); await page.waitForTimeout(300);
    await page.locator(`[id="${cible}"]`).click(); await page.locator('[data-panneau]').waitFor();
    // Lien vers la carte filtrée sur l'objet
    const bouton = page.getByRole('button', { name: L('Open the map filtered on this object', 'Ouvrir la carte filtrée sur cet objet') });
    if (await bouton.count()) {
      const annonce = Number((panneau.match(new RegExp(L("Olivia's use cases citing it \\((\\d+)\\)", "Use cases d'Olivia qui le citent \\((\\d+)\\)"), 'i')) || [])[1]);
      await bouton.click(); await attendreVue('carte'); await page.waitForTimeout(400);
      const n = await page.locator('[data-uc-carte]').count();
      ok(n === annonce, `schéma → carte filtrée sur ${nom} : ${n} UC = ${annonce} annoncés dans le panneau`);
      await page.goBack(); await attendreVue('schema');
      ok(await page.locator('[data-panneau]').count() === 1, 'retour arrière : schéma et panneau de l\'objet rétablis');
    } else log.push(`--  ${nom} : aucun UC ne le cite (pas de lien vers la carte)`);
  } else {
    log.push(`--  schéma : aucun nœud cliquable (${await page.locator('[data-vue="schema"]').innerText().then(s => s.slice(0, 160).replace(/\n/g, ' '))})`);
    await shot('C2_schema_sans_erd');
    const btn = page.locator('[data-objet-liste]').first();
    if (await btn.count()) { await btn.click(); await page.locator('[data-panneau]').waitFor(); ok(true, 'sans ERD : la liste ouvre le panneau'); await shot('C2_schema_objet_liste'); }
  }

  // C3 — couverture
  await page.goto(url('?vue=couverture'), { waitUntil: 'networkidle' });
  await attendreVue('couverture');
  await page.waitForTimeout(500);
  await shot('C3_couverture');
  const ecarts = page.locator('[data-ecart]');
  const nE = await ecarts.count();
  ok(true, `couverture : ${nE} écarts listés`);
  if (nE > 0) {
    // ordre : aucune sévérité plus grave après une moins grave
    const sev = await page.locator('[data-ecart] > button span.uppercase').allInnerTexts();
    const rang = L(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'NOT STATED'], ['CRITIQUE', 'ÉLEVÉE', 'MOYENNE', 'FAIBLE', 'NON PRÉCISÉE']);
    const r = sev.map(s => rang.indexOf(s.toUpperCase()));
    ok(r.every((x, i) => i === 0 || r[i - 1] <= x), `écarts triés par sévérité (${[...new Set(sev)].join(' > ')})`);
    // écart relié à une UC de préférence
    // De préférence un écart relié à une BR et à une UC ; sinon au moins deux liens.
    const cles = await ecarts.evaluateAll(es => es.map(e => e.getAttribute('data-ecart')));
    let choisi = null, repli = null;
    for (const c of cles.slice(0, 120)) {
      const e = page.locator(`[data-ecart="${c}"]`); await e.locator(':scope > button').click(); await page.waitForTimeout(120);
      const nav = e.locator('[data-navigation-ecart] > section');
      if (await nav.count() && await nav.nth(0).locator('button').count() && await nav.nth(1).locator('button').count()) { choisi = e; break; }
      if (!repli && await e.locator('[data-navigation-ecart] button').count() >= 2) repli = c;
      await e.locator(':scope > button').click(); await page.waitForTimeout(80);
    }
    if (!choisi && repli) { choisi = page.locator(`[data-ecart="${repli}"]`); await choisi.locator(':scope > button').click(); await page.waitForTimeout(200); }
    if (choisi) {
      const cle = await choisi.getAttribute('data-ecart');
      await choisi.scrollIntoViewIfNeeded();
      await shot('C3_ecart_ouvert');
      ok(new URL(page.url()).searchParams.get('ecart') === cle, `écart ${cle} ouvert, dans l'URL`);
      const liens = choisi.locator('[data-navigation-ecart] button');
      const texte = await liens.first().innerText();
      await liens.first().click();
      await page.waitForTimeout(600);
      const v = new URL(page.url()).searchParams.get('vue');
      ok(v === 'carte' || v === 'schema', `navigation depuis l'écart (${texte}) → vue ${v}`);
      await shot('C3_navigation_resultat');
      await page.goBack(); await attendreVue('couverture'); await page.waitForTimeout(300);
      ok(await page.locator(`[data-ecart="${cle}"] [data-navigation-ecart]`).count() === 1, 'retour arrière : l\'écart est rouvert');
      // section de Marcus
      const sec = page.locator(`[data-ecart="${cle}"] [data-navigation-ecart] section`).nth(3).locator('button');
      if (await sec.count()) {
        await sec.click(); await attendreVue('schema'); await page.waitForTimeout(600);
        ok(await page.locator('[data-section-cible]').count() === 1, `lien de section → section ${await page.locator('[data-section-cible]').getAttribute('data-section-cible')} affichée sur le schéma`);
        await shot('C3_navigation_section');
      }
    } else log.push('--  aucun écart avec au moins deux liens');
  }
  fs.writeFileSync(`${out}/${tag}_verifications.txt`, log.join('\n') + `\n\nerreurs console/page (${erreurs.length}) :\n` + erreurs.join('\n') + '\n');
  console.log(log.join('\n')); console.log('ERREURS', erreurs.length, erreurs.slice(0, 5));
  await b.close();
})().catch(e => { console.error(log.join('\n')); console.error(e); process.exit(1); });
