// Contrôle de la mention « <Prénom> est une IA et peut se tromper. » (19/12/2026).
// Pour chaque vue : la ligne est visible, sous la zone de saisie (son haut sous le bas du
// textarea), avec le prénom attendu. Captures dans /tmp/parcours-captures/.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
import { mkdirSync } from 'node:fs';
mkdirSync('/tmp/parcours-captures', { recursive: true });
const CAS = [
  ['saisie', '', 'Marcus est une IA et peut se tromper.'],
  ['saisie', '@Zara peux-tu revoir le composant ?', 'Zara est une IA et peut se tromper.'],
  ['saisie', '@Marcus et @Olivia, regardez UC-012', 'Les agents de Digital·Humans sont des IA et peuvent se tromper.'],
  ['atelier', '', 'Olivia est une IA et peut se tromper.'],
  ['studio', '', 'Sophie est une IA et peut se tromper.'],
  ['saisie', '', 'Marcus is AI and can make mistakes.', 'en-US'],
  ['studio', '', 'Sophie is AI and can make mistakes.', 'en-US'],
];
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
let ko = 0;
for (const [i, [vue, brouillon, attendu, locale = 'fr-FR']] of CAS.entries()) {
  const p = await b.newPage({ viewport: { width: 1200, height: 800 }, locale });
  await p.goto(`http://127.0.0.1:8199/index.html?vue=${vue}&brouillon=${encodeURIComponent(brouillon)}`);
  const n = p.locator('[data-testid=ai-mistake-notice]');
  await n.waitFor();
  const texte = (await n.textContent())?.trim();
  const visible = await n.isVisible();
  const zone = await p.locator('textarea').first().boundingBox();
  const ligne = await n.boundingBox();
  const dessous = ligne.y >= zone.y + zone.height;
  const ok = visible && dessous && texte === attendu;
  if (!ok) ko++;
  const chemin = `/tmp/parcours-captures/mention-${i}-${vue}.png`;
  await p.screenshot({ path: chemin });
  console.log(ok ? 'OK ' : 'KO ', locale, vue, JSON.stringify(brouillon), '→', JSON.stringify(texte), `visible=${visible} dessous=${dessous}`, chemin);
  await p.close();
}
await b.close();
process.exit(ko ? 1 : 0);
