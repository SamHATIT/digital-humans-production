"""Mission porte des cas d'usage (20/12/2026) — mesure du coût de « la suite » par cas d'usage.

Lecture seule de dh_ui_db (psql, `default_transaction_read_only=on`), exécutions 200, 201, 202.
« La suite » = ce qui part après Olivia : Emma, Marcus (conception, Opus), le WBS de Marcus
(Sonnet, routage_par_tache), les experts (Elena = qa_tester, data_migration, devops, trainer) et
le juge de qualité. Les appels de chat (réservations à 4 000 jetons) ne sont pas la suite.

Passes retenues (identifiants du grand livre, lus le 20/12/2026) :
- 200 : l'exécution a été reprise au WBS (mission WBS reprise du 16/12) ; on compte la DERNIÈRE
  passe, celle qui a produit le SDS : WBS 834–848, experts 862–878, juge 879 ; Emma 790, 795 ;
  Marcus Opus 793, 794, 799, 801. La passe abandonnée (WBS 825–833, experts 849–861) est
  rapportée à part (« reprise ») : elle a été payée, elle ne fait pas partie d'une suite normale.
- 201 : une seule passe (895–932).
- 202 : en cours le 20/12 (Marcus) : rien de la suite n'est complet, rapportée telle quelle.

Usage : python3 mesure_suite_par_uc.py  (affiche du JSON)
"""
import json
import subprocess

SQL_UC = ("select e.id, (select count(*) from deliverable_items d where d.execution_id=e.id "
          "and d.agent_id='ba' and d.item_type='use_case') from executions e where e.id in (200,201,202)")
SQL_TX = ("select execution_id, id, agent_type, model_used, credits_consumed, coalesce(tokens_input,0), "
          "coalesce(tokens_output,0), coalesce(cache_read_tokens,0), coalesce(cache_creation_tokens,0), "
          "note from credit_transactions where execution_id in (200,201,202) and transaction_type='charge' "
          "order by id")


def q(sql):
    sortie = subprocess.run(
        ["sudo", "-u", "postgres", "env", "PGOPTIONS=-c default_transaction_read_only=on",
         "psql", "-d", "dh_ui_db", "-At", "-F", "\t", "-c", sql],
        check=True, capture_output=True, text=True).stdout
    return [ligne.split("\t") for ligne in sortie.splitlines() if ligne]


def composante(ex, ident, agent, modele, note):
    """Composante de la suite d'un appel ; None hors suite (Sophie, Olivia, chat, passe abandonnée)."""
    if agent in ("pm", "ba", "sophie"):
        return None
    if "max_tokens=4000 " in (note or ""):
        return None  # chat
    if ex == 200 and (825 <= ident <= 833 or 849 <= ident <= 861):
        return "reprise_200"
    if agent == "research_analyst":
        return "emma"
    if agent == "architect":
        return "marcus" if modele.startswith("claude-opus") else "wbs"
    if agent == "qa_tester":
        return "elena"
    if agent in ("data_migration", "devops", "trainer"):
        return "autres_experts"
    if agent == "juge_qualite":
        return "juge"
    return "autre:" + agent


uc = {int(e): int(n) for e, n in q(SQL_UC)}
mesure = {}
for ex, ident, agent, modele, credits, ti, to, lus, ecrits, note in q(SQL_TX):
    ex, ident = int(ex), int(ident)
    c = composante(ex, ident, agent, modele, note)
    if c is None:
        continue
    m = mesure.setdefault(ex, {}).setdefault(c, {"appels": 0, "credits": 0, "entree": 0, "sortie": 0,
                                                  "lus": 0, "ecrits": 0, "modeles": []})
    m["appels"] += 1
    m["credits"] += int(credits)
    m["entree"] += int(ti)
    m["sortie"] += int(to)
    m["lus"] += int(lus)
    m["ecrits"] += int(ecrits)
    if modele not in m["modeles"]:
        m["modeles"].append(modele)

rapport = {}
for ex, comps in sorted(mesure.items()):
    rapport[ex] = {"uc": uc.get(ex), "composantes": {}}
    for c, m in sorted(comps.items()):
        m["credits_par_uc"] = round(m["credits"] / uc[ex], 2) if uc.get(ex) else None
        rapport[ex]["composantes"][c] = m
    rapport[ex]["suite_credits"] = sum(m["credits"] for c, m in comps.items() if c != "reprise_200")
print(json.dumps(rapport, indent=1, ensure_ascii=False))
