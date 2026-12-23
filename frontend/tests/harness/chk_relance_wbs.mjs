// Relancer un SDS terminé à partir du WBS (demande de Sam du 23/12/2026) : bouton, confirmation
// qui dit ce qui sera remplacé, refus du serveur affiché tel quel, puis lancement.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const p = await b.newPage({ viewport: { width: 1200, height: 800 } });
const erreurs = [];
p.on('pageerror', (e) => erreurs.push(String(e)));
let ok = true;
const verifier = (c, m) => { console.log(c ? 'OK ' : 'ECHEC', m); ok = ok && !!c; };
await p.goto('http://127.0.0.1:8199/index.html?vue=relance_wbs');
await p.waitForSelector('[data-testid=relance-wbs]', { timeout: 5000 });
verifier(await p.$('[data-testid=relance-wbs-bouton]') && !(await p.$('[data-testid=relance-wbs-avertissement]')), 'bouton seul, sans avertissement');
await p.click('[data-testid=relance-wbs-bouton]');
const avert = await p.textContent('[data-testid=relance-wbs-avertissement]');
verifier(/WBS/.test(avert) && /SDS/.test(avert), `confirmation : ce qui sera remplacé est dit (« ${avert.trim().slice(0, 60)}… »)`);
verifier(await p.evaluate(() => window.relances) === 0, 'aucun appel avant la confirmation');
await p.click('[data-testid=relance-wbs-confirmer]');
await p.waitForSelector('[data-testid=relance-wbs-erreur]', { timeout: 3000 });
const err = await p.textContent('[data-testid=relance-wbs-erreur]');
verifier(/build_queued/.test(err) && await p.evaluate(() => !window.lancee), 'refus du serveur affiché tel quel, rien de lancé');
await p.click('[data-testid=relance-wbs-confirmer]');
await p.waitForFunction(() => window.lancee === true, null, { timeout: 3000 });
verifier(await p.evaluate(() => window.relances) === 2, 'second essai : relance lancée');
verifier(!(await p.$('[data-testid=relance-wbs-erreur]')), "l'erreur précédente est effacée");
verifier(erreurs.length === 0, `aucune erreur de page ${erreurs.join(' | ')}`);
console.log(ok ? 'Tous les contrôles passent' : 'DES CONTRÔLES ÉCHOUENT');
await b.close();
process.exit(ok ? 0 : 1);
