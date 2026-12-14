"""Recalcul hors ligne des crédits d'exécutions : ancien barème (base 419a738) et nouveau (032).
Lecture seule. Chaque charge est classée SDS / chat / BUILD par l'appel llm_interactions rapproché
(même clé que rapprochement2.py). Écritures du cache : répartition 5 min / 1 h inconnue sur ces lignes
(avant la migration 033) -> calcul « tout à 5 min » (durée du pipeline) et borne « tout à 1 h »."""
import sys, math, collections, json, psycopg2
from decimal import Decimal as D, ROUND_CEILING
dsn = sys.argv[1]; execs = [int(x) for x in sys.argv[2].split(',')]
ANCIEN = {"claude-opus-5-5": (D(5), D(25)), "claude-sonnet-5-5": (D(1), D(5)), "nemotron-bolt": (D("0.2"), D(1))}
NOUVEAU = {"claude-opus-5-5": (D(2), D(10), D("0.1"), D("2.5"), D(4)),
           "claude-sonnet-5-5": (D(1), D(5), D("0.05"), D("1.25"), D(2)),
           "nemotron-bolt": (D("0.2"), D(1), None, None, None)}
USD = {"claude-opus-5-5": (D(4), D(20)), "claude-sonnet-5-5": (D(2), D(10)), "nemotron-bolt": (D(0), D(0))}
def plafond(x):
    if x <= 0: return 0
    return max(1, int(x.to_integral_value(rounding=ROUND_CEILING)))
def ancien(m, i, o, lu, ec):
    ri, ro = ANCIEN[m]; return plafond(((D(i) + D(ec) * D("1.25") + D(lu) * D("0.10")) * ri + D(o) * ro) / 1000)
def nouveau(m, i, o, lu, ec, a_1h=False):
    ri, ro, rl, r5, r1 = NOUVEAU[m]
    x = D(i) * ri + D(o) * ro
    if lu: x += D(lu) * rl
    if ec: x += D(ec) * (r1 if a_1h else r5)
    return plafond(x / 1000)
def dollars(m, i, o, lu, ec, a_1h=False):
    pi, po = USD[m]
    return (D(i) * pi + D(o) * po + D(lu) * pi * D("0.05") + D(ec) * pi * (D(2) if a_1h else D("1.25"))) / 1_000_000
cx = psycopg2.connect(dsn, options='-c default_transaction_read_only=on'); cur = cx.cursor()
BUILD = {"build", "build_v2_phase1", "test"}
res = {}
for ex in execs:
    cur.execute("""select id, agent_mode, model, coalesce(tokens_input,0), coalesce(tokens_output,0)
                   from llm_interactions where execution_id=%s and model not like '%%no LLM%%' order by id""", (ex,))
    llm = cur.fetchall()
    cur.execute("""select id, model_used, coalesce(tokens_input,0), coalesce(tokens_output,0),
                          coalesce(cache_read_tokens,0), coalesce(cache_creation_tokens,0), credits_consumed
                   from credit_transactions where execution_id=%s and transaction_type='charge' order by id""", (ex,))
    ch = cur.fetchall()
    idx = collections.defaultdict(list)
    for c in ch:
        idx[(c[1], c[2], c[3])].append(c); idx[('*', c[1], c[2] + c[3])].append(c)
    classe = {}; pris = set()
    for r in llm:
        for k in ((r[2], r[3], r[4]), (r[2], r[3], r[4] - r[3]), ('*', r[2], r[4])):
            c = next((c for c in idx.get(k, []) if c[0] not in pris), None)
            if c:
                pris.add(c[0])
                mode = r[1] or ''
                classe[c[0]] = 'build' if mode in BUILD else ('chat' if mode.startswith('chat') else 'sds')
                break
    t = collections.defaultdict(lambda: collections.defaultdict(D))
    for c in ch:
        cl = classe.get(c[0], 'non_rapproche'); m = c[1]
        if m not in NOUVEAU:
            t[cl]['stocke_non_recalculable'] += c[6]; t[cl][f'modele_sans_tarif:{m}'] += c[6]; continue
        a = ancien(m, *c[2:6]); n5 = nouveau(m, *c[2:6]); n1 = nouveau(m, *c[2:6], a_1h=True)
        for k, v in (('stocke', D(c[6])), ('ancien', D(a)), ('nouveau_5m', D(n5)), ('nouveau_1h', D(n1)),
                     ('usd_5m', dollars(m, *c[2:6])), ('usd_1h', dollars(m, *c[2:6], a_1h=True)),
                     (f'ancien:{m}', D(a)), (f'nouveau:{m}', D(n5)), (f'stocke:{m}', D(c[6])),
                     ('ecart_stocke_ancien', D(c[6] - a))):
            t[cl][k] += v
    res[ex] = {cl: {k: (float(v) if isinstance(v, D) else v) for k, v in d.items()} for cl, d in t.items()}
print(json.dumps(res, indent=1, ensure_ascii=False))
