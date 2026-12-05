// F1.8 — un 401 sur /api/auth/login affiche « identifiants incorrects » ; un 401 sur une route authentifiée renvoie vers /login.
const { chromium } = require('playwright');
const BASE = 'http://127.0.0.1:3022';
const out = process.argv[2] || '/tmp/f1sess/pw';
(async () => {
  const b = await chromium.launch();
  const res = [];
  // Cas 1 : mauvais mot de passe sur la page de connexion (FR)
  const page = await b.newPage({ viewport: { width: 1280, height: 900 } });
  await page.addInitScript(() => localStorage.setItem('studio.lang', 'fr'));
  let rechargements = 0;
  page.on('framenavigated', f => { if (f === page.mainFrame()) rechargements++; });
  await page.goto(BASE + '/login');
  await page.waitForSelector('input[type="email"]');
  const avant = rechargements;
  await page.fill('input[type="email"]', 'personne-f1@example.com');
  await page.fill('input[type="password"]', 'mauvais-mot-de-passe');
  const rep = page.waitForResponse(r => r.url().includes('/api/auth/login'));
  await page.click('button[type="submit"]');
  const r = await rep;
  await page.waitForTimeout(1500);
  const texte = await page.locator('body').innerText();
  await page.screenshot({ path: `${out}/f18_login_401.png` });
  const message = /identifiants incorrects/i.test(texte);
  res.push(`cas1 statut=${r.status()} rechargements_apres_clic=${rechargements - avant} message_identifiants_incorrects=${message}`);
  // Cas 2 : jeton invalide sur une route authentifiée -> /login
  const p2 = await b.newPage();
  await p2.addInitScript(() => localStorage.setItem('token', 'jeton-invalide'));
  await p2.goto(BASE + '/projects');
  await p2.waitForTimeout(3000);
  res.push(`cas2 url_finale=${new URL(p2.url()).pathname} token_restant=${await p2.evaluate(() => localStorage.getItem('token'))}`);
  console.log(res.join('\n'));
  await b.close();
  const ok = message && (rechargements - avant) === 0 && new URL(p2.url()).pathname === '/login';
  console.log(ok ? 'RESULTAT: VERT' : 'RESULTAT: ROUGE');
  process.exit(ok ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });
