"""Consommation Opus par agent et par exécution, au nouveau barème (032), sur dh_ui_correctifs.
Lecture seule. Rapprochement charge <-> appel llm_interactions identique à preuves-bareme/recalcul.py
(modèle + jetons). Écritures du cache : « tout à 5 min » (répartition inconnue avant 033).
Deuxième mesure, « demande » : les appels des agents routés sur Opus (sophie, olivia, emma, marcus),
hors chat* et wbs* (WBS routé sur Sonnet par tâche depuis le 06/12), servis par Sonnet faute de
plafond (repli annoncé ``opus_repli_sonnet``), sont recomptés au tarif Opus avec leurs jetons —
approximation : Opus aurait produit les mêmes jetons. C'est ce que l'exécution aurait coûté en Opus
sans le plafond.
Sortie : JSON {exec: {agent: {appels, credits, entree, sortie, lus, ecrits, modes}}} + contexte connu
au consentement (palier du compte, longueur du brief, nombre de BR et d'UC produits)."""
import sys, collections, json, psycopg2
from decimal import Decimal as D, ROUND_CEILING
dsn = sys.argv[1]; execs = [int(x) for x in sys.argv[2].split(',')]
OPUS = "claude-opus-5-5"
T = (D(2), D(10), D("0.1"), D("2.5"))
def credits(i, o, lu, ec):
    x = (D(i) * T[0] + D(o) * T[1] + D(lu) * T[2] + D(ec) * T[3]) / 1000
    return 0 if x <= 0 else max(1, int(x.to_integral_value(rounding=ROUND_CEILING)))
cx = psycopg2.connect(dsn, options='-c default_transaction_read_only=on'); cur = cx.cursor()
res = {}
for ex in execs:
    cur.execute("""select id, agent_id, agent_mode, model, coalesce(tokens_input,0), coalesce(tokens_output,0)
                   from llm_interactions where execution_id=%s and model not like '%%no LLM%%' order by id""", (ex,))
    llm = cur.fetchall()
    cur.execute("""select id, model_used, coalesce(tokens_input,0), coalesce(tokens_output,0),
                          coalesce(cache_read_tokens,0), coalesce(cache_creation_tokens,0), credits_consumed, agent_type
                   from credit_transactions where execution_id=%s and transaction_type='charge' order by id""", (ex,))
    ch = cur.fetchall()
    idx = collections.defaultdict(list)
    for c in ch:
        idx[(c[1], c[2], c[3])].append(c); idx[('*', c[1], c[2] + c[3])].append(c)
    agent_de = {}; pris = set()
    for r in llm:
        for k in ((r[3], r[4], r[5]), (r[3], r[4], r[5] - r[4]), ('*', r[3], r[5])):
            c = next((c for c in idx.get(k, []) if c[0] not in pris), None)
            if c:
                pris.add(c[0]); agent_de[c[0]] = (r[1] or '?', r[2] or '?'); break
    AGENTS_OPUS = {"sophie", "olivia", "emma", "marcus"}
    demande = collections.defaultdict(lambda: {"appels": 0, "credits": 0, "dont_repli": 0, "entree": 0, "sortie": 0,
                                               "lus": 0, "ecrits": 0, "modes": collections.Counter()})
    for c in ch:
        ag, mode = agent_de.get(c[0], (None, '?'))
        if ag not in AGENTS_OPUS or mode.startswith(("chat", "wbs")) or c[1] not in (OPUS, "claude-sonnet-5-5"):
            continue
        d = demande[ag]; d["appels"] += 1; d["credits"] += credits(*c[2:6]); d["modes"][mode] += 1
        d["entree"] += c[2]; d["sortie"] += c[3]; d["lus"] += c[4]; d["ecrits"] += c[5]
        if c[1] != OPUS:
            d["dont_repli"] += 1
    par_agent = collections.defaultdict(lambda: {"appels": 0, "credits": 0, "entree": 0, "sortie": 0,
                                                 "lus": 0, "ecrits": 0, "modes": collections.Counter()})
    non_rapproche = 0
    for c in ch:
        if c[1] != OPUS:
            continue
        ag, mode = agent_de.get(c[0], (c[7] or None, '?'))
        if ag is None:
            non_rapproche += 1; ag = '?'
        d = par_agent[ag]; d["appels"] += 1; d["credits"] += credits(*c[2:6])
        d["entree"] += c[2]; d["sortie"] += c[3]; d["lus"] += c[4]; d["ecrits"] += c[5]; d["modes"][mode] += 1
    cur.execute("""select u.subscription_tier, length(coalesce(p.business_requirements,'')),
                          (select count(*) from business_requirements b where b.execution_id=e.id),
                          (select count(*) from deliverable_items d where d.execution_id=e.id and d.item_type='use_case')
                   from executions e join projects p on p.id=e.project_id join users u on u.id=e.user_id where e.id=%s""", (ex,))
    palier, brief, nb_br, nb_uc = cur.fetchone()
    res[ex] = {"contexte": {"palier_compte_aujourdhui": palier, "caracteres_brief": brief, "br": nb_br, "uc": nb_uc,
                            "charges_opus_non_rapprochees": non_rapproche},
               "opus_total": sum(d["credits"] for d in par_agent.values()),
               "par_agent": {a: {**d, "modes": dict(d["modes"])} for a, d in sorted(par_agent.items())},
               "demande_par_agent": {a: {**d, "modes": dict(d["modes"])} for a, d in sorted(demande.items())}}
print(json.dumps(res, indent=1, ensure_ascii=False))
