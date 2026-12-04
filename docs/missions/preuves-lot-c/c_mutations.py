import subprocess, shutil
P='src/components/vues/modele.ts'; orig=open(P).read()
M=[("cite insensible à la casse", "([^A-Za-z0-9_]|$)`).test(texte)", "([^A-Za-z0-9_]|$)`, 'i').test(texte)"),
   ("cleObjet sensible à la casse", "return m ? m[1].toLowerCase() : '';", "return m ? m[1] : '';"),
   ("tri sans sévérité", "RANG[a.severite] - RANG[b.severite] || triNaturel(a.id, b.id)", "triNaturel(a.id, b.id)"),
   ("objet ADD_FLOW compté", "action === 'ADD_OBJECT' ? pickText(contenu, 'api_name') : ''", "pickText(contenu, 'api_name')"),
   ("sévérité Marcus = complexité", "severite: severite(g.priority),", "severite: severite(g.priority ?? g.complexity),"),
   ("brs devinées depuis le nom d'UC", "ctx.brDeUc.get(u) || ''", "ctx.brDeUc.get(u) || u.replace(/^UC-(\\d+).*/, 'BR-$1')")]
try:
  for nom,a,b in M:
    assert a in orig, nom
    open(P,'w').write(orig.replace(a,b))
    r=subprocess.run(['node','--test','--experimental-strip-types','tests/vuesInteractives.test.ts'],capture_output=True,text=True).stdout
    fails=[l for l in r.splitlines() if l.startswith('not ok')]
    print(f"{nom}: {len(fails)} échec(s)", fails[:3])
finally:
  open(P,'w').write(orig)
