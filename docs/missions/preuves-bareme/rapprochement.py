"""Rapprochement tolérant : llm_interactions.tokens_output a pu contenir le TOTAL (entrée+sortie),
et tokens_input 0 (BUILD). Une charge est cherchée d'abord dans l'exécution, puis parmi les charges
sans execution_id du même modèle à +/- 5 min. Lecture seule."""
import sys, collections, datetime, psycopg2
dsn = sys.argv[1]; execs = [int(x) for x in sys.argv[2].split(',')]
cx = psycopg2.connect(dsn, options='-c default_transaction_read_only=on'); cur = cx.cursor()
def cles(model, ti, to):
    return [(model, ti, to), (model, ti, to - ti), ('*total', model, to)]
for ex in execs:
    cur.execute("""select id, agent_id, agent_mode, model, coalesce(tokens_input,0), coalesce(tokens_output,0), created_at
                   from llm_interactions where execution_id=%s and model not like '%%no LLM%%' order by id""", (ex,))
    llm = cur.fetchall()
    cur.execute("""select id, model_used, coalesce(tokens_input,0), coalesce(tokens_output,0), credits_consumed, created_at, user_id
                   from credit_transactions where execution_id=%s and transaction_type='charge' order by id""", (ex,))
    ch = cur.fetchall()
    idx = collections.defaultdict(list)
    for c in ch:
        idx[(c[1], c[2], c[3])].append(c); idx[('*total', c[1], c[2] + c[3])].append(c)
    utilisees = set(); mode = collections.Counter(); sans = []
    for r in llm:
        trouve = None
        for i, k in enumerate(cles(r[3], r[4], r[5])):
            for c in idx.get(k, []):
                if c[0] not in utilisees:
                    trouve = c; mode[['exact', 'sortie=total', 'entrée 0, sortie=total'][i]] += 1; break
            if trouve: break
        if trouve: utilisees.add(trouve[0])
        else: sans.append(r)
    hors = []
    for r in sans:
        cur.execute("""select id, execution_id, model_used, tokens_input, tokens_output, credits_consumed, created_at, note
                       from credit_transactions where transaction_type='charge' and model_used=%s and execution_id is null
                       and created_at between %s and %s and (tokens_input=%s or tokens_input+tokens_output=%s)""",
                    (r[3], r[6] - datetime.timedelta(minutes=5), r[6] + datetime.timedelta(minutes=1), r[4], r[5]))
        hors.append((r, cur.fetchall()))
    orph = [c for c in ch if c[0] not in utilisees]
    print(f"== {ex} : appels={len(llm)} charges={len(ch)} rapprochés={len(utilisees)} {dict(mode)} ; appels sans charge dans l'exécution={len(sans)} ; charges orphelines={len(orph)}")
    for r, cands in hors:
        print("   sans charge :", r[0], r[1], r[2], r[3], r[4], r[5], r[6].strftime('%H:%M:%S'), "-> charges hors exécution candidates :", [(c[0], c[1], c[3], c[4], c[5]) for c in cands])
    for c in orph: print("   orpheline :", c[:5])
