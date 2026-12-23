// Panneau Détail élargi (demande de Sam du 23/12/2026, modèle : panneau de document de Claude) : bouton
// « Agrandir » ; panneau d'environ la moitié de l'écran, fil visible ET utilisable à gauche (non recouvert),
// tableaux en vrais tableaux ; Échap et le bouton le remettent en colonne.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
const erreurs = [];
p.on('pageerror', (e) => erreurs.push(String(e)));
let ok = true;
const verifier = (c, m) => { console.log(c ? 'OK ' : 'ECHEC', m); ok = ok && !!c; };
const etat = () => p.$eval('[data-testid=panneau-detail]', (e) => ({
  l: e.getBoundingClientRect().width, tables: e.querySelectorAll('table').length,
  large: e.dataset.large, texte: e.innerText.includes('GAP-001-04') }));
await p.goto('http://127.0.0.1:8199/index.html?vue=detail_plein');
await p.waitForSelector('[data-testid=panneau-detail]', { timeout: 5000 });
let s = await etat();
verifier(s.l <= 360 && s.large === 'false', `colonne étroite (${Math.round(s.l)} px)`);
verifier(s.tables === 0, 'colonne : tableaux empilés en cartes');
await p.click('[data-testid=detail-plein-ecran]');
await p.waitForSelector('[data-testid=panneau-detail][data-large=true]', { timeout: 3000 });
s = await etat();
verifier(s.l >= 700 && s.l <= 1000, `panneau large (${Math.round(s.l)} px sur 1 440)`);
verifier(s.tables >= 1 && s.texte, 'panneau large : vrais tableaux, contenu du livrable');
const fil = await p.$eval('[data-testid=fil-derriere]', (e) => {
  const r = e.getBoundingClientRect();
  const dessus = document.elementFromPoint(r.left + 20, r.top + 20);
  return { l: r.width, accessible: e.contains(dessus) };
});
verifier(fil.l >= 400 && fil.accessible, `fil visible et utilisable à gauche (${Math.round(fil.l)} px, non recouvert)`);
await p.fill('[data-testid=saisie-fil]', 'Marcus, peux-tu préciser GAP-001-02 ?');
verifier(await p.inputValue('[data-testid=saisie-fil]') !== '', 'on peut écrire dans le fil pendant la lecture');
await p.screenshot({ path: 'chk_detail_plein_large.png' });
await p.keyboard.press('Escape');
await p.waitForTimeout(200);
s = await etat();
verifier(s.large === 'false' && s.l <= 360, 'Échap : retour à la colonne');
await p.click('[data-testid=detail-plein-ecran]');
await p.click('[data-testid=detail-plein-ecran]');
s = await etat();
verifier(s.large === 'false', 'le bouton remet en colonne');
verifier(erreurs.length === 0, `aucune erreur de page ${erreurs.join(' | ')}`);
console.log(ok ? 'Tous les contrôles passent' : 'DES CONTRÔLES ÉCHOUENT');
await b.close();
process.exit(ok ? 0 : 1);
