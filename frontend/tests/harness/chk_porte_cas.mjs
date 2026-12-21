// Mission porte des cas d'usage (20/12/2026) — contrôle Chromium de l'écran de la porte.
// Serveur simulé ici (état des cas, coût de la suite par nombre de cas retenus, corps de /resume).
// Les montants 1604 / 1448 / 1291 sont ceux du calcul indépendant de test_porte_uc_2_revue.py
// (6, 5, 4 cas) ; le harnais vérifie l'interface, pas la formule.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';

let ko = 0;
const verifier = (ok, libelle) => { console.log(ok ? 'OK ' : 'KO ', libelle); if (!ok) ko++; };
const nb = (n) => n.toLocaleString('fr-FR');
const COUT = { 6: 1604, 5: 1448, 4: 1291 };
const ST = (n) => ({ uc: n, agents: ['emma', 'marcus'], parts_agents: { emma: 100 * n, marcus: 150 * n }, credits_agents: 250 * n,
  credits_reserve_juge: 751, credits: 250 * n + 751, credits_repli: 50 * n, modele: 'claude-opus-4-7', modele_repli: 'claude-sonnet-4-6',
  texte_version: 'gl22-v5-porte-uc-20261220', agents_concernes: ['emma', 'marcus', 'juge'] });

function serveur() {
  const cas = [
    ['UC-001-01', 'BR-001', 'Créer une session'], ['UC-001-02', 'BR-001', 'Dupliquer une session'],
    ['UC-001-03', 'BR-001', 'Clore une session'], ['UC-002-01', 'BR-002', 'Facturer une session'],
    ['UC-002-02', 'BR-002', 'Relancer une facture'], ['UC-003-01', 'BR-003', 'Exporter les présences'],
  ].map(([id, br, titre]) => ({ id, br, brs: [br], titre, acteur: 'Gestionnaire', parse_success: true, statut: 'retenu', fusion: null, fusion_de: null, commentaires: [] }));
  const etat = { cas, fusion: null, journal: [], resume: null, ouverte: true };
  const corps = () => {
    const n = etat.cas.filter((c) => c.statut === 'retenu').length;
    const couvertes = new Set(etat.cas.filter((c) => c.statut === 'retenu').flatMap((c) => c.brs));
    return {
      execution_id: 9, porte_ouverte: etat.ouverte, porte_franchie: !etat.ouverte, revue_ouverte: true, uc_initiaux: 6, uc_retenus: n, cas: etat.cas,
      estimation: { choix: 'a_decider', retenue: { uc: n, credits: COUT[n] ?? 300 * n, parts: { juge: 751 }, modeles: {}, credits_par_uc: 140, variante: 'opus' },
        repli: { uc: n, credits: 120 * n, parts: { juge: 90 }, modeles: {}, credits_par_uc: 100, variante: 'repli' } },
      estimation_indisponible: null,
      brs_sans_cas: ['BR-001', 'BR-002', 'BR-003'].filter((b) => !couvertes.has(b)).map((b) => ({ id: b, titre: `Exigence ${b}` })),
      fusion_en_attente: etat.fusion, second_temps: etat.ouverte ? ST(n) : null, second_temps_indisponible: null, journal: etat.journal,
    };
  };
  return { etat, corps };
}

async function ouvrir(b, vue, s) {
  const p = await b.newPage({ viewport: { width: 1400, height: 1000 }, locale: 'fr-FR' });
  const appels = [];
  const consoles = [];
  p.on('pageerror', (e) => consoles.push(`pageerror ${e.message}`));
  await p.addInitScript(() => window.localStorage.setItem('studio.lang', 'fr'));
  await p.route('**/api/**', async (route) => {
    const r = route.request();
    const chemin = new URL(r.url()).pathname;
    const c = r.postData() ? JSON.parse(r.postData()) : null;
    appels.push([r.method(), chemin, c]);
    const json = (o, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(o) });
    const base = '/api/pm-orchestrator/execute/9/revue-cas-usage';
    const e = s.etat;
    if (chemin === '/api/deliverables/executions/9/use-cases') {
      return json({ use_cases: e.cas.map((x) => ({ item_id: x.id, parent_ref: x.br, item_type: 'use_case', parse_success: true,
        content: { title: x.titre, actor: x.acteur, parent_br: x.br } })) });
    }
    if (chemin === base) return json(s.corps());
    if (chemin === `${base}/retirer`) { for (const id of c.ids) e.cas.find((x) => x.id === id).statut = 'retire'; return json(s.corps()); }
    if (chemin === `${base}/retablir`) { e.cas.find((x) => x.id === c.id).statut = 'retenu'; return json(s.corps()); }
    if (chemin === `${base}/commentaires`) { e.cas.find((x) => x.id === c.id).commentaires.push({ texte: c.texte }); return json(s.corps()); }
    if (chemin === `${base}/fusion`) {
      e.fusion = { sources: c.ids, cas: { title: 'Créer et dupliquer une session' }, id_prevu: 'UC-001-04', explication: 'Un seul parcours.', modele: 'claude-sonnet-4-6', at: null };
      return json(s.corps());
    }
    if (chemin === `${base}/fusion/decision`) {
      if (c.decision === 'accepter') {
        for (const id of e.fusion.sources) Object.assign(e.cas.find((x) => x.id === id), { statut: 'fondu', fusion: 'UC-001-04' });
        e.cas.push({ id: 'UC-001-04', br: 'BR-001', brs: ['BR-001'], titre: e.fusion.cas.title, acteur: 'Gestionnaire', parse_success: true, statut: 'retenu', fusion: null, fusion_de: e.fusion.sources, commentaires: [] });
      }
      e.fusion = null;
      return json(s.corps());
    }
    if (chemin === `${base}/propositions/41/decision`) {
      if (c.decision === 'accepter') {
        Object.assign(e.cas.find((x) => x.id === 'UC-002-01'), { statut: 'fondu', fusion: 'UC-002-03' });
        Object.assign(e.cas.find((x) => x.id === 'UC-002-02'), { statut: 'fondu', fusion: 'UC-002-03' });
        e.cas.push({ id: 'UC-002-03', br: 'BR-002', brs: ['BR-002'], titre: 'Facturer et relancer une session', acteur: 'Gestionnaire', parse_success: true, statut: 'retenu', fusion: null, fusion_de: ['UC-002-01', 'UC-002-02'], commentaires: [] });
      }
      return json(s.corps());
    }
    if (chemin === '/api/pm-orchestrator/execute/9/resume') { e.resume = c; e.ouverte = false; return json({ execution_id: 9, status: 'resumed' }); }
    if (chemin === '/api/studio/executions/9/consentement-complementaire') return json({ ok: true });
    appels.push(['INATTENDU', chemin]);
    return json({}, 200);
  });
  await p.goto(`http://127.0.0.1:8199/index.html?vue=${vue}`);
  return { p, appels, consoles };
}

const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });

// 1. Écran d'Olivia pendant la porte : coût en tête, proposition d'Olivia, validation.
{
  const s = serveur();
  const { p, appels, consoles } = await ouvrir(b, 'revue_cas', s);
  const cout = p.getByTestId('cout-suite');
  await cout.waitFor({ timeout: 8000 });
  verifier((await cout.innerText()) === `6 cas d’usage → environ ${nb(1604)} crédits pour la suite (Emma, Marcus, Elena, juge)`, `coût en tête : « ${await cout.innerText()} »`);
  await p.screenshot({ path: 'chk_porte_cas_ouverte.png', fullPage: true });
  verifier((await p.getByTestId('cout-suite-repli').innerText()).startsWith('Avec Sonnet pour Emma, Marcus et le juge : environ 720 crédits'), 'variante Sonnet dite');
  verifier(await p.getByTestId('second-temps-porte').innerText().then((t) => t.includes('Emma et Marcus sur Opus') && t.includes('juge de qualité')), 'second temps : agents nommés');
  // Valider sans choix du second temps : rien n'est envoyé, le manque est dit.
  await p.getByTestId('valider-cas').click();
  await p.getByText('Choisissez la suite sur Opus ou sur Sonnet avant de valider.').waitFor({ timeout: 3000 });
  verifier(!appels.some(([, c]) => c.endsWith('/resume')), 'sans choix du second temps : /resume non appelé');
  // Proposition d'Olivia acceptée : la liste change, le coût en tête suit (6 → 5).
  verifier(await p.getByTestId('gain-proposition').innerText().then((t) => t === '6 → 5 cas d’usage : environ 156 crédits de moins pour la suite.'), 'carte : gain en crédits');
  await p.getByRole('button', { name: 'Accepter la proposition' }).click();
  await p.getByText('Acceptée : la liste a changé.').waitFor({ timeout: 3000 });
  await p.waitForFunction(() => document.querySelector('[data-testid=cout-suite]')?.textContent?.startsWith('5 cas'));
  verifier((await cout.innerText()) === `5 cas d’usage → environ ${nb(1448)} crédits pour la suite (Emma, Marcus, Elena, juge)`, `coût recalculé après la proposition : « ${await cout.innerText()} »`);
  // Choix Opus puis validation : corps de /resume avec le montant servi pour 5 cas.
  await p.getByLabel(/Suite sur Opus/).check();
  await p.getByTestId('valider-cas').click();
  await p.waitForFunction(() => !document.querySelector('[data-testid=porte-cas-usage]'), null, { timeout: 5000 }).catch(() => {});
  const resume = s.etat.resume;
  verifier(JSON.stringify(resume) === JSON.stringify({ action: 'approve_use_cases', second_temps: { decision: 'supplement_accepte', credits: 250 * 5 + 751, texte_version: 'gl22-v5-porte-uc-20261220' } }),
    `corps de /resume : ${JSON.stringify(resume)}`);
  verifier(!appels.some(([m, c]) => m === 'POST' && c.endsWith('/chat')), 'aucun message au chat d’Olivia (ancien faux bouton)');
  verifier(consoles.length === 0, `aucune erreur de page ${consoles.join(' | ')}`);
  await p.screenshot({ path: 'chk_porte_cas_revue.png', fullPage: true });
  await p.close();
}

// 2. Atelier « cas » en mode décision : retirer (coût baisse), BR sans cas, fusion, commentaire.
{
  const s = serveur();
  const { p, appels, consoles } = await ouvrir(b, 'atelier_cas', s);
  await p.getByTestId('cout-suite').waitFor({ timeout: 8000 });
  verifier((await p.getByTestId('bandeau-atelier').getAttribute('data-mode')) === 'decision', 'atelier « cas » en mode décision pendant la porte');
  // Retirer UC-003-01 : coût 6 → 5, BR-003 sans cas signalée, la validation exige la confirmation.
  await p.getByRole('button', { name: /UC-003-01/ }).click();
  await p.getByRole('button', { name: 'Retirer', exact: true }).click();
  await p.waitForFunction(() => document.querySelector('[data-testid=cout-suite]')?.textContent?.startsWith('5 cas'));
  verifier(JSON.stringify(appels.find(([, c]) => c.endsWith('/retirer'))?.[2]) === '{"ids":["UC-003-01"]}', 'retirer : un appel, le bon identifiant');
  verifier(await p.getByTestId('brs-sans-cas').innerText().then((t) => t.includes('BR-003')), 'BR-003 sans cas : signalée');
  verifier((await p.getByRole('button', { name: /UC-003-01/ }).getAttribute('data-statut')) === 'retire', 'UC-003-01 marqué retiré, pas renuméroté');
  // Fusionner UC-001-01 + UC-001-02 : sélection, Olivia rédige, accepter.
  await p.getByRole('button', { name: /UC-001-01/ }).click();
  await p.getByRole('button', { name: 'Fusionner avec…' }).click();
  await p.getByLabel('Fusionner UC-001-02').check();
  verifier(await p.getByTestId('selection-fusion').innerText().then((t) => t.startsWith('2 cas choisis')), 'sélection de fusion : 2 cas');
  await p.getByRole('button', { name: 'Demander la fusion à Olivia' }).click();
  await p.getByTestId('fusion-en-attente').waitFor({ timeout: 3000 });
  verifier(await p.getByTestId('fusion-en-attente').innerText().then((t) => t.includes('UC-001-04') && t.includes('UC-001-01 + UC-001-02')), 'fusion montrée avant application, sources dites');
  // Valider pendant la fusion en attente : refusé sans appel.
  await p.getByTestId('valider-cas').click();
  await p.getByText('Une fusion rédigée par Olivia attend votre réponse : acceptez-la ou refusez-la d’abord.').waitFor({ timeout: 3000 });
  await p.getByRole('button', { name: 'Accepter la fusion' }).click();
  await p.waitForFunction(() => document.querySelector('[data-testid=cout-suite]')?.textContent?.startsWith('4 cas'));
  verifier((await p.getByTestId('cout-suite').innerText()) === `4 cas d’usage → environ ${nb(1291)} crédits pour la suite (Emma, Marcus, Elena, juge)`, 'coût après fusion : 4 cas');
  verifier(await p.getByRole('button', { name: /UC-001-01/ }).innerText().then((t) => t.includes('fusionné → UC-001-04')), 'source marquée « fusionné → UC-001-04 »');
  // Commenter UC-002-01.
  await p.getByRole('button', { name: /UC-002-01/ }).click();
  await p.getByRole('button', { name: 'Commenter', exact: true }).click();
  await p.getByLabel(/Votre commentaire sur UC-002-01/).fill('Préciser la TVA');
  await p.getByRole('button', { name: 'Enregistrer' }).click();
  await p.waitForTimeout(300);
  verifier(JSON.stringify(appels.find(([, c]) => c.endsWith('/commentaires'))?.[2]) === '{"id":"UC-002-01","texte":"Préciser la TVA"}', 'commentaire envoyé');
  // Valider : BR-003 non confirmée → refusé ; confirmée + Sonnet → corps complet.
  await p.getByLabel(/Suite sur Sonnet/).check();
  await p.getByTestId('valider-cas').click();
  await p.getByText(/exigence\(s\) n’ont plus aucun cas d’usage retenu : BR-003/).waitFor({ timeout: 3000 });
  verifier(!s.etat.resume, 'BR sans cas non confirmée : /resume non appelé');
  await p.getByLabel('Je confirme : continuer sans cas d’usage pour ces exigences.').check();
  await p.getByTestId('valider-cas').click();
  await p.waitForTimeout(500);
  verifier(JSON.stringify(s.etat.resume) === JSON.stringify({ action: 'approve_use_cases', confirmer_brs_sans_cas: true,
    second_temps: { decision: 'bascule_sonnet', credits: 0, texte_version: 'gl22-v5-porte-uc-20261220' } }), `corps de /resume : ${JSON.stringify(s.etat.resume)}`);
  verifier(consoles.length === 0, `aucune erreur de page ${consoles.join(' | ')}`);
  await p.screenshot({ path: 'chk_porte_cas_atelier.png', fullPage: true });
  await p.close();
}

// 3. Carte de bascule du premier temps : les agents qui passent sur Sonnet sont nommés.
{
  const { p, consoles } = await ouvrir(b, 'bascule', serveur());
  const t = await p.getByTestId('bascule-agents').innerText({ timeout: 5000 });
  verifier(t === 'Si vous passez sur Sonnet : Olivia, puis Emma, Marcus et le juge de qualité passeront sur Sonnet.', `carte de bascule : « ${t} »`);
  verifier(consoles.length === 0, `aucune erreur de page ${consoles.join(' | ')}`);
  await p.close();
}

await b.close();
console.log(ko ? `${ko} contrôle(s) en échec` : 'Tous les contrôles passent');
process.exit(ko ? 1 : 0);
