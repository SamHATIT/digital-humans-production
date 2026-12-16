"""Contexte du projet donné à Sophie et Marcus dans le chat d'exécution (lot B2 UI adaptative, F1).

Constat du lot B (RAPPORT_UI_LOT_B.md §5, point 3) : le chat d'exécution ne donnait à
l'agent les données du projet que si un ``deliverable_id`` était passé ; les questions
de cadrage de Sophie redemandaient ce que le brief disait déjà.

Ce module construit un contexte BORNÉ :

- Sophie : le brief du projet et les BR extraites (identifiant, priorité, titre) ;
- Marcus : les BR et le résumé de sa conception (objets, décisions, risques), quand
  ils existent — le dire quand ils n'existent pas.

Chaque partie a un plafond en caractères ; le tout est mesuré (caractères, jetons
estimés). Une troncature est DITE dans le texte remis au modèle et au journal, jamais
silencieuse. Cloisonnement : le projet est celui que la route a déjà vérifié comme
appartenant à l'utilisateur ; BR et livrables sont filtrés sur ce projet ET cette
exécution.

Appelé seulement interrupteur ``DH_OPENUI_CHAT`` activé (``hitl_routes._tour_agent``) :
interrupteur coupé, le chat reste celui de la référence du lot B.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

PLAFOND_BRIEF = 4000
PLAFOND_BR = 4000
#: Mission plateforme Fontanel (§3) : mesuré sur la conception 1276 (exécution 200, 10 AD) :
#: 12 101 caractères, dont 9 450 pour l'en-tête et les décisions en entier. 16 000 laisse ~30 %
#: de marge : ≈ 4 000 jetons d'entrée estimés (4 car./jeton), ≈ 0,008 $ par tour de chat Sonnet
#: hors cache (2 $/MTok, llm_routing.yaml) ; avant : 3 000 caractères (≈ 750 jetons).
PLAFOND_CONCEPTION = 16000
PLAFOND_TOTAL = PLAFOND_BRIEF + PLAFOND_BR + PLAFOND_CONCEPTION
LONGUEUR_TITRE_BR = 110
LONGUEUR_DECISION = 240
#: Estimation, pas un comptage : ~4 caractères par jeton (ordre de grandeur pour le
#: français et l'anglais ; le comptage réel se fera sur Anthropic le 04/12).
CARACTERES_PAR_JETON = 4

LIVRABLE_CONCEPTION = "architect_solution_design"

# ── F1.5 (mission F1, 05/12/2026) : chat ancré pour TOUS les agents ─────────
ENTETE_ETAT = "ÉTAT RÉEL DE L'EXÉCUTION"
AUCUNE_DEGRADATION = "Dégradations tracées : aucune."
CONSIGNE_JE_NE_SAIS_PAS = (
    "Consigne : réponds uniquement à partir de l'état réel et du contexte ci-dessus. Si une "
    "information n'y figure pas, réponds « je ne sais pas » ou « je n'ai pas cette information » ; "
    "ne déduis pas, n'invente ni état, ni résultat, ni problème, ni absence de problème."
)
PLAFOND_FAITS = 6000
#: Agent du chat → clé de l'agent dans le pipeline (`agent_execution_status`).
AGENT_PIPELINE = {
    "sophie": "pm", "olivia": "ba", "emma": "research_analyst", "marcus": "architect",
    "diego": "apex", "zara": "lwc", "raj": "admin", "elena": "qa", "jordan": "devops",
    "aisha": "data", "lucas": "trainer",
}


@dataclass
class ContexteProjet:
    texte: str
    caracteres: int = 0
    jetons_estimes: int = 0
    troncatures: list[str] = field(default_factory=list)


def _couper(texte: str, longueur: int) -> str:
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= longueur else texte[: longueur - 1].rstrip() + "…"


def _brief(project, troncatures: list[str]) -> str:
    # Mission plateforme Fontanel (§2) : la source nommée du brief (`brief_projet`), même règle que
    # l'extraction des BR ; coupe au-delà de PLAFOND_BRIEF annoncée au modèle.
    from app.services.brief_projet import bloc_brief
    return bloc_brief(project, plafond=PLAFOND_BRIEF, troncatures=troncatures)


def _exigences(db: Session, project_id: int, execution_id: int, troncatures: list[str]) -> str:
    from app.models.business_requirement import BRStatus, BusinessRequirement

    brs = (
        db.query(BusinessRequirement)
        .filter(
            BusinessRequirement.project_id == project_id,
            BusinessRequirement.execution_id == execution_id,
            BusinessRequirement.status != BRStatus.DELETED,
        )
        .order_by(BusinessRequirement.order_index, BusinessRequirement.id)
        .all()
    )
    if not brs:
        return "Exigences (BR) : aucune exigence extraite pour cette exécution."
    lignes, taille = [], 0
    for br in brs:
        priorite = getattr(br.priority, "value", br.priority) or "?"
        ligne = f"- {br.br_id} | {str(priorite).upper()} | {_couper(br.requirement, LONGUEUR_TITRE_BR)}"
        if taille + len(ligne) + 1 > PLAFOND_BR:
            break
        lignes.append(ligne)
        taille += len(ligne) + 1
    entete = f"Exigences extraites ({len(brs)}) — identifiant | priorité | titre :\n"
    texte = entete + "\n".join(lignes)
    if len(lignes) < len(brs):
        manque = len(brs) - len(lignes)
        troncatures.append(f"BR : {manque} exigences sur {len(brs)} non montrées")
        texte += (f"\n[… {manque} exigences sur {len(brs)} non montrées "
                  f"(plafond de {PLAFOND_BR} caractères)]")
    return texte


def _objets(liste: Any) -> str:
    noms = []
    for o in liste or []:
        if isinstance(o, dict) and o.get("api_name"):
            noms.append(f"{o['api_name']} ({o['label']})" if o.get("label") else o["api_name"])
    return ", ".join(noms) or "aucun"


def _conception(db: Session, execution_id: int, troncatures: list[str]) -> str:
    # F1.3 (05/12/2026) : la conception EN VIGUEUR (la révisée si elle existe) — avant,
    # `== architect_solution_design` : Marcus discutait de sa conception d'avant révision.
    from app.services.version_en_vigueur import conception_en_vigueur

    livrable = conception_en_vigueur(db, execution_id)
    if not livrable:
        return "Conception de Marcus : aucune conception enregistrée pour cette exécution."
    try:
        brut = json.loads(livrable.content or "")
        contenu = brut.get("content", brut) if isinstance(brut, dict) else None
    except (json.JSONDecodeError, TypeError):
        contenu = None
    if not isinstance(contenu, dict):
        # Le livrable existe mais n'est pas lisible en JSON : on le dit, on ne devine pas.
        return ("Conception de Marcus : livrable présent mais illisible "
                "(pas au format JSON attendu) — résumé non disponible.")

    modele = contenu.get("data_model") or {}
    entete = [f"Conception de Marcus (en vigueur : {livrable.deliverable_type}, livrable {livrable.id}) :"]
    if contenu.get("title"):
        entete.append(f"Titre : {_couper(contenu['title'], 200)}")
    # Mission plateforme Fontanel (§3, 16/12/2026) : les décisions d'architecture (AD-xx) passent
    # EN PREMIER et EN ENTIER (sujet, décision, correspondances « remplace »). Avant : objets
    # d'abord, décisions coupées à 240 caractères, résumé coupé à 3 000 : sur la 200, Marcus ne
    # voyait ni AD-06 en entier ni AD-07 à AD-10. Au-delà du plafond, la coupe se fait entre deux
    # blocs (jamais au milieu d'une décision) et elle est annoncée au modèle.
    ads = [a for a in (modele.get("architecture_decisions") or []) if isinstance(a, dict)]
    blocs_ad = [(str(a.get("id", "?")), _decision_entiere(a)) for a in ads]
    reste_blocs = [f"Objets standard : {_objets(modele.get('standard_objects'))}",
                   f"Objets personnalisés : {_objets(modele.get('custom_objects'))}"]
    principes = contenu.get("design_principles") or (contenu.get("automation_design") or {}).get(
        "design_principles") or []
    decisions = [d for d in principes if isinstance(d, str)]
    if decisions:
        reste_blocs.append("Décisions de conception :\n" + "\n".join(f"- {_couper(d, LONGUEUR_DECISION)}" for d in decisions))
    risques = [r.get("risk") for r in (contenu.get("risks") or []) if isinstance(r, dict) and r.get("risk")]
    if risques:
        reste_blocs.append("Risques :\n" + "\n".join(f"- {_couper(r, LONGUEUR_DECISION)}" for r in risques))

    lignes = list(entete)
    taille = len("\n".join(lignes))
    if blocs_ad:
        lignes.append(f"Décisions d'architecture ({len(blocs_ad)}, en entier) :")
        taille += len(lignes[-1]) + 1
    omises: list[str] = []
    for ident, bloc in blocs_ad:
        if omises or taille + len(bloc) + 1 > PLAFOND_CONCEPTION:
            omises.append(ident)
            continue
        lignes.append(bloc)
        taille += len(bloc) + 1
    autres_omis = 0
    for bloc in reste_blocs:
        if omises or autres_omis or taille + len(bloc) + 1 > PLAFOND_CONCEPTION:
            autres_omis += 1
            continue
        lignes.append(bloc)
        taille += len(bloc) + 1
    if omises or autres_omis:
        annonce = []
        if omises:
            annonce.append(f"{len(omises)} décisions d'architecture non montrées sur {len(blocs_ad)} : {', '.join(omises)}")
        if autres_omis:
            annonce.append(f"{autres_omis} blocs suivants non montrés (objets, principes, risques)")
        troncatures.append("conception : " + " ; ".join(annonce))
        lignes.append("[… résumé de conception tronqué : " + " ; ".join(annonce)
                      + ". Dis-le si la question porte sur ce qui manque.]")
    return "\n".join(lignes)


def _decision_entiere(a: dict) -> str:
    """Une décision d'architecture en entier : sujet, décision, correspondances « remplace »."""
    texte = f"- {a.get('id', '?')} {a.get('topic', '')} : {str(a.get('decision', '')).strip()}"
    remplace = a.get("remplace")
    if isinstance(remplace, dict) and remplace:
        texte += "\n  Remplace : " + " ; ".join(f"{k} → {v}" for k, v in remplace.items())
    elif isinstance(remplace, list) and remplace:
        texte += "\n  Remplace : " + " ; ".join(str(x) for x in remplace)
    elif remplace:
        texte += f"\n  Remplace : {remplace}"
    return texte


def _etat(db: Session, execution_id: int, agent_id: str) -> str:
    """F1.5 — état réel de l'exécution, lu en base au moment du tour."""
    from datetime import datetime, timezone

    from app.models.execution import Execution

    ex = db.query(Execution).filter(Execution.id == execution_id).first()
    if ex is None:
        return f"{ENTETE_ETAT} : exécution {execution_id} introuvable — état inconnu."
    statut = getattr(ex.status, "value", ex.status)
    lignes = [
        f"{ENTETE_ETAT} {execution_id} (lu en base le "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC) :",
        f"- statut : {statut} ; état : {ex.execution_state or 'inconnu'} ; agent en cours : "
        f"{ex.current_agent or 'aucun'} ; progression : {ex.progress if ex.progress is not None else '?'} % ; "
        f"dernière phase terminée : {ex.last_completed_phase or 'aucune'}",
    ]
    statuts = ex.agent_execution_status or {}
    soi = AGENT_PIPELINE.get(agent_id)
    if statuts:
        lignes.append("- agents :")
        for cle, st in statuts.items():
            if not isinstance(st, dict):
                continue
            marque = " (toi)" if cle == soi else ""
            message = f" — « {_couper(str(st.get('message') or ''), 160)} »" if st.get("message") else ""
            lignes.append(f"  - {cle}{marque} : {st.get('state', '?')}, {st.get('progress', '?')} %{message}")
    else:
        lignes.append("- agents : aucun statut enregistré.")
    if soi and soi not in statuts:
        lignes.append(f"- toi ({soi}) : aucun statut enregistré pour cette exécution.")
    if ex.pending_validation:
        porte = ex.pending_validation.get("gate") if isinstance(ex.pending_validation, dict) else None
        lignes.append(f"- validation en attente : {porte or 'oui'}")
    degradations = [d for d in (ex.degraded or []) if isinstance(d, dict)]
    if degradations:
        lignes.append("- dégradations tracées :")
        lignes += [f"  - {d.get('motif')} : {_couper(str(d.get('detail') or ''), 300)}" for d in degradations]
    else:
        lignes.append(f"- {AUCUNE_DEGRADATION}")
    return "\n".join(lignes)


PLAFOND_COUVERTURE = 3000


def _couverture(db: Session, execution_id: int, troncatures: list[str]) -> str:
    """F1.5 — rapport de couverture EN VIGUEUR (score, verdict, manques critiques).

    Essai du 05/12, rejoué sur Bolt : sans lui, Emma « résumait » des manques de
    couverture inventés à partir des titres des BR."""
    from app.services.version_en_vigueur import couverture_en_vigueur

    livrable = couverture_en_vigueur(db, execution_id)
    if not livrable:
        return "Rapport de couverture : aucun rapport enregistré pour cette exécution."
    try:
        brut = json.loads(livrable.content or "")
        c = brut.get("content", brut) if isinstance(brut, dict) else None
    except (json.JSONDecodeError, TypeError):
        c = None
    if not isinstance(c, dict):
        return (f"Rapport de couverture (livrable {livrable.id}) : présent mais illisible — "
                "contenu non disponible.")
    manques = [g for g in (c.get("critical_gaps") or []) if isinstance(g, dict)]
    par_cat = {k: v.get("score") for k, v in (c.get("by_category") or {}).items() if isinstance(v, dict)}
    lignes = [f"Rapport de couverture en vigueur ({livrable.deliverable_type}, livrable {livrable.id}) : "
              f"score {c.get('overall_coverage_score')} %, verdict {c.get('verdict')}, "
              f"méthode {c.get('scoring_method')}.",
              "Scores par catégorie : " + (", ".join(f"{k} {v}" for k, v in par_cat.items()) or "aucun"),
              f"Manques critiques ({len(manques)}) :"]
    lignes += [f"- {g.get('id')} [{g.get('severity')}, {g.get('category')}] "
               f"{_couper(str(g.get('what_is_missing') or ''), 200)}" for g in manques]
    ucs = c.get("uncovered_use_cases") or []
    lignes.append(f"Cas d'usage non couverts : {len(ucs)}.")
    texte = "\n".join(lignes)
    if len(texte) > PLAFOND_COUVERTURE:
        reste = len(texte) - PLAFOND_COUVERTURE
        troncatures.append(f"couverture : {reste} caractères sur {len(texte)} non montrés")
        texte = (texte[:PLAFOND_COUVERTURE]
                 + f"\n[… rapport de couverture tronqué : {reste} caractères sur {len(texte)} non montrés]")
    return texte


def _faits(db: Session, project, execution_id: int, troncatures: list[str]) -> str:
    """F1.4/F1.5 — faits établis du projet (registre), retours du client compris."""
    from app.services import registre_projet

    bloc = registre_projet.bloc_prompt(
        registre_projet.construire(db, project.id, execution_id), avec_retours_client=True)
    if not bloc:
        return f"{registre_projet.ENTETE} : aucun fait établi pour ce projet."
    if len(bloc) > PLAFOND_FAITS:
        reste = len(bloc) - PLAFOND_FAITS
        troncatures.append(f"faits établis : {reste} caractères sur {len(bloc)} non montrés")
        bloc = bloc[:PLAFOND_FAITS] + f"\n[… faits tronqués : {reste} caractères sur {len(bloc)} non montrés]"
    return bloc


def construire(db: Session, project, execution_id: int, agent_id: str) -> ContexteProjet:
    """Contexte borné et mesuré pour ``agent_id`` (tout agent du chat, F1.5)."""
    troncatures: list[str] = []
    if agent_id == "sophie":
        parties = [_brief(project, troncatures), _exigences(db, project.id, execution_id, troncatures)]
    elif agent_id == "marcus":
        parties = [_exigences(db, project.id, execution_id, troncatures),
                   _conception(db, execution_id, troncatures)]
    elif agent_id in AGENT_PIPELINE:
        parties = [_brief(project, troncatures), _exigences(db, project.id, execution_id, troncatures)]
    else:
        raise ValueError(f"contexte du projet non défini pour l'agent {agent_id!r}")
    parties.append(_etat(db, execution_id, agent_id))
    if agent_id in ("emma", "sophie", "marcus"):
        parties.append(_couverture(db, execution_id, troncatures))
    parties += [_faits(db, project, execution_id, troncatures), CONSIGNE_JE_NE_SAIS_PAS]
    texte = "\n\n".join(parties)
    caracteres = len(texte)
    contexte = ContexteProjet(
        texte=texte,
        caracteres=caracteres,
        jetons_estimes=-(-caracteres // CARACTERES_PAR_JETON),
        troncatures=troncatures,
    )
    logger.info(
        "[Contexte chat] exécution %s, %s : %d caractères, ~%d jetons estimés ; %s",
        execution_id, agent_id, contexte.caracteres, contexte.jetons_estimes,
        ("tronqué — " + " ; ".join(troncatures)) if troncatures else "non tronqué",
    )
    return contexte

