# Extraction en LECTURE SEULE de dh_ui_db, aux formes des routes de l'API, pour
# rejouer les vues sur d'autres exécutions (interception Playwright) et
# mesurer la logique pure sur toutes les formes.
import json, os, re, psycopg2
url = open('/root/workspace/wt-ui-adaptative/backend/.env').read().split('DATABASE_URL=')[1].split('\n')[0]
conn = psycopg2.connect(url); conn.set_session(readonly=True); c = conn.cursor()
TYPES = re.compile(r'^(ba_use_cases|pm_br_extraction|br_extraction|architect_solution_design.*|research_analyst_coverage_report|architect_gap_analysis)$')
c.execute("select id, execution_id, deliverable_type, content from agent_deliverables order by id")
par = {}
for i, e, t, ct in c.fetchall():
    if TYPES.match(t): par.setdefault(e, []).append((i, t, ct))
n = 0
for e, ls in par.items():
    d = f'donnees/{e}'; os.makedirs(d, exist_ok=True)
    json.dump([{'id': i, 'deliverable_type': t} for i, t, _ in ls], open(f'{d}/previews.json', 'w'))
    for i, t, ct in ls:
        json.dump({'id': i, 'deliverable_type': t, 'content': ct}, open(f'{d}/d_{i}.json', 'w'))
    c.execute("select item_id, parent_ref, item_type, parse_success, content_parsed, content_raw from deliverable_items where execution_id=%s and item_type in ('use_case','use_case_raw') order by item_id", (e,))
    json.dump({'use_cases': [{'item_id': a, 'parent_ref': b, 'item_type': t, 'parse_success': bool(p), 'content': cp if p else None, 'content_raw': None if p else cr} for a, b, t, p, cp, cr in c.fetchall()]}, open(f'{d}/use_cases.json', 'w'))
    n += 1
print('exécutions extraites :', n)
