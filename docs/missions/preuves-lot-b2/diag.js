const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{const BASE='http://127.0.0.1:3022';const pwd=fs.readFileSync('/tmp/lotA_scripts/mdp','utf8').trim();
const r=await fetch(BASE+'/api/auth/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({email:'lot-a-ui@example.com',password:pwd})});
const j=await r.json(); console.log('login',r.status, !!j.access_token);
const b=await chromium.launch();const p=await b.newPage();p.on('console',m=>{if(m.type()==='error')console.log('console:',m.text().slice(0,300))});p.on('pageerror',e=>console.log('pageerror:',e.message.slice(0,300)));
await p.addInitScript(t=>localStorage.setItem('token',t),j.access_token);await p.goto(BASE+'/execution/189/monitor',{waitUntil:'networkidle'});await p.waitForTimeout(3000);
await p.screenshot({path:'/tmp/lotB2/diag.png'});console.log((await p.locator('body').innerText()).slice(0,400));await b.close();})();
