"""Mission F2 — score programmatique (sans modèle) sur les conceptions 196.
usage (depuis backend/) : python ../docs/missions/preuves-f2/calcul_programme.py 1217 1222
"""
import sys, json
sys.path.insert(0,'.')
from tests.f1_donnees import donnees_exec196, contenu_livrable
from app.services.couverture_typee import calculer
d=donnees_exec196()
ucs=[i['content_parsed'] for i in d['deliverable_items']]
brs=[{"id":b["br_id"],"priority":b["priority"]} for b in d['business_requirements']]
for lid in map(int, sys.argv[1:]):
    r=calculer(contenu_livrable(d,lid), ucs, brs)
    print('=====',lid, r['overall_score'], r['verdict'], {k:(v['score'],v.get('couverts'),v.get('total')) for k,v in r['by_category'].items()})
    for e in r['critical_gaps']: print('  ', e['id'], e['category'], e['element_type'], e['element_value'], e['severity'], e['uc_refs'][:4], e['exigences'])
    print(' erreurs ref', r['erreurs_referentiel'])
    print(' erreurs conc', r['erreurs_conception'])
    print(' fusions', r['fusions'])
    print(' non inv', r['sections_non_inventoriees'])
    print(' couverts par', __import__('collections').Counter(b['par'] for b in r['besoins']))
