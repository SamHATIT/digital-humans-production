// F1.7(c) — visionneuse SDS du studio : scripts actifs (impression, Mermaid, accordéons), origine opaque conservée.
// usage : node visionneuse.js <dossier captures> [execution=189]
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3022';
const out = process.argv[2] || '/tmp/f1sess/pw';
const EX = process.argv[3] || '189';
const SONDE = `<script>
(function(){
  var r = {};
  try { r.localStorage = String(window.localStorage.getItem('token')); } catch (e) { r.localStorage = 'refuse:' + e.name; }
  try { r.cookie = String(document.cookie); } catch (e) { r.cookie = 'refuse:' + e.name; }
  try { r.parentLocalStorage = String(window.parent.localStorage.getItem('token')); } catch (e) { r.parentLocalStorage = 'refuse:' + e.name; }
  try { r.origin = String(window.origin); } catch (e) { r.origin = 'refuse:' + e.name; }
  var p = window.print; window.print = function(){ window.parent.postMessage({sonde:'print'}, '*'); return p.apply(window, arguments); };
  window.parent.postMessage({sonde:'acces', r: r}, '*');
})();
</script>`;
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const lr = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await lr.json()).access_token; if (!tok) throw new Error('login ' + lr.status);
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1400, height: 1000 } });
  await ctx.addCookies([{ name: 'studio_secret', value: 'cookie-du-studio', url: BASE }]);
  const page = await ctx.newPage();
  const consoles = [];
  page.on('console', m => consoles.push(m.type() + ': ' + m.text()));
  await page.addInitScript(t => { localStorage.setItem('token', t); }, tok);
  // Le vrai SDS HTML de la route, plus la sonde injectée juste après <head>.
  await page.route(new RegExp(`/api/pm-orchestrator/execute/${EX}/sds-html$`), async rt => {
    const rep = await rt.fetch();
    const html = (await rep.text()).replace(/<head([^>]*)>/i, m => m + SONDE);
    await rt.fulfill({ response: rep, body: html });
  });
  await page.goto(BASE + '/projects');
  await page.waitForTimeout(1500);
  await page.evaluate(() => { window.__sondes = []; window.addEventListener('message', e => window.__sondes.push(e.data)); });
  await page.evaluate(async (ex) => { const m = await import('/src/services/api.ts'); await m.files.openAuthenticated(`/api/pm-orchestrator/execute/${ex}/sds-html`); }, EX);
  const cadre = page.frameLocator('iframe');
  await page.waitForTimeout(6000);
  const sandbox = await page.locator('iframe').getAttribute('sandbox');
  const frame = page.frames().find(f => f !== page.mainFrame());
  const svgMermaid = await frame.evaluate(() => document.querySelectorAll('.mermaid svg, pre.mermaid svg, div.mermaid svg').length).catch(e => 'erreur:' + e.message);
  const blocsMermaid = await frame.evaluate(() => document.querySelectorAll('.mermaid').length).catch(() => -1);
  await page.screenshot({ path: `${out}/f17c_visionneuse_ex${EX}.png` });
  // Bouton Imprimer · PDF
  await cadre.locator('button.print-btn').click({ timeout: 5000 }).catch(e => consoles.push('clic: ' + e.message));
  await page.waitForTimeout(2000);
  const sondes = await page.evaluate(() => window.__sondes);
  const acces = (sondes.find(s => s && s.sonde === 'acces') || {}).r || null;
  const print = sondes.some(s => s && s.sonde === 'print');
  const printIgnore = consoles.some(c => /Ignored call to 'print\(\)'/.test(c));
  const res = { sandbox, acces, svgMermaid, blocsMermaid, print_appele: print, print_ignore_par_sandbox: printIgnore };
  console.log(JSON.stringify(res, null, 1));
  console.log(consoles.filter(c => /sandbox|print|Blocked|refused/i.test(c)).slice(0, 8).join('\n'));
  await b.close();
  const opaque = acces && /^refuse/.test(acces.localStorage) && /^refuse/.test(acces.cookie) && /^refuse/.test(acces.parentLocalStorage) && acces.origin === 'null';
  const ok = opaque && print && !printIgnore && svgMermaid > 0 && !/allow-same-origin/.test(sandbox || '');
  console.log('origine_opaque=' + !!opaque + ' ; RESULTAT: ' + (ok ? 'VERT' : 'ROUGE'));
  process.exit(ok ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });
