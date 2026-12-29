"""Gabarit SDS bilingue — GL-12 (vague 2 / file C).

Constat (backlog, mesuré le 15/09 sur #176/#177) : les phrases fixes du
gabarit SDS n'existaient qu'en anglais, dans des documents dont tout le
contenu généré est en français (~4 % des segments, tous issus du gabarit).

Le gabarit (docs/sds/templates) écrit chaque texte fixe en anglais, dans
``{{ _("…") }}`` ; ce module rend la traduction selon la langue du projet.

- ``_`` (texte fixe) : **strict**. En français, une phrase absente du
  catalogue lève ``TraductionManquante`` — un SDS à moitié traduit ne part pas
  en silence. Le test ``test_vague2_c_gl12_gabarit_sds`` vérifie que chaque
  ``_("…")`` des gabarits a son entrée.
- ``_v`` (valeur de donnée : verdict, catégorie, sévérité) : traduite si elle
  est connue, rendue telle quelle sinon — c'est une donnée, on la montre.
- Langues : ``fr`` et ``en`` ; sans langue renseignée, ``fr`` (mission F5). Une
  autre langue de projet est rendue en anglais et le dit au journal (WARNING) :
  pas de catalogue pour elle.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

LANGUES = ("fr", "en")

MOIS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre")


class TraductionManquante(KeyError):
    """Texte fixe du gabarit sans traduction dans la langue demandée."""


#: Mission F5 — GL-12 : langue d'un projet sans langue renseignée. `projects.language` vaut `fr`
#: par défaut ; le rendu repartait pourtant en anglais quand la valeur était absente.
LANGUE_PAR_DEFAUT = "fr"


def langue_du_projet(langue: Optional[str]) -> str:
    code = (langue or LANGUE_PAR_DEFAUT).strip().lower().split("-")[0].split("_")[0]
    if code not in LANGUES:
        logger.warning("[SDS i18n] langue de projet '%s' sans catalogue : rendu en anglais", langue)
        return "en"
    return code


# Textes fixes du gabarit : anglais (clé) → français.
CATALOGUE_FR: Dict[str, str] = {
    # 29/12/2026 (206)
    "To be decided before the build": "À trancher avant la construction",
    "Coverage sufficient": "COUVERTURE SUFFISANTE",
    "point(s) still to be settled, listed in 8.3": "point(s) encore à trancher, listés en 8.3",
    "The final review raises the points below.": "La relecture finale relève les points ci-dessous.",
    # 29/12/2026 : org existante
    "5.2 What the org already contains": "5.2 Ce que l'org contient déjà",
    "5.2 · What the org already contains": "5.2 · Ce que l'org contient déjà",
    "Read directly from the org. These components stay in place: this project adds to them.": "Lu directement dans l'org. Ces composants restent en place : ce projet s'y ajoute.",
    "Custom objects": "Objets personnalisés",
    "Label": "Libellé",
    "Internal sharing": "Partage interne",
    "Custom fields on standard objects": "Champs ajoutés aux objets standard",
    "Flows": "Automatisations (flows)",
    "Active": "Actif",
    "Yes": "Oui",
    "No": "Non",
    "Apex triggers": "Déclencheurs Apex",
    "Validation rules": "Règles de validation",
    "Message": "Message",
    "Apex classes": "Classes Apex",
    "Lightning components": "Composants Lightning",
    "Permission Sets": "Ensembles d'autorisations",
    "Lightning applications": "Applications Lightning",
    "Public groups and queues": "Groupes publics et files d'attente",
    "Reports": "Rapports",
    "Not read during this analysis": "Non lu pendant cette analyse",
    "Their absence above does not mean that there is none.": "Leur absence ci-dessus ne veut pas dire qu'il n'y en a pas.",
    "Points of attention": "Points d'attention",
    # 29/12/2026 : cohérence finale du SDS
    "None: record access follows the organization-wide defaults below.": "Aucune : l'accès suit les paramètres de partage par défaut ci-dessous.",
    "None: no queue is needed.": "Aucune : le projet n'a pas besoin de file d'attente.",
    "None: the design has no external integration.": "Aucun : la conception ne prévoit pas d'intégration externe.",
    "Personal data": "Données personnelles",
    "Retention": "Durée de conservation",
    "End of retention": "À l'échéance",
    "Not covered by this design: to be settled with the client before the build.": "Non traité dans cette conception : à définir avec le client avant la construction.",
    "Rights requests": "Demandes d'exercice des droits",
    "Migration files": "Fichiers de reprise",
    "To be confirmed by the client": "À confirmer par le client",
    "Authentication": "Authentification",
    "Multi-factor authentication": "Authentification multifacteur",
    "Standard objects used by the target design (section 6):": "Objets standard utilisés par la conception cible (section 6) :",
    "None listed.": "Aucun objet recensé.",
    "First estimate, gap by gap (days)": "Première estimation, écart par écart (jours)",
    "Planned effort, task by task (days)": "Charge planifiée, tâche par tâche (jours)",
    "The planned effort is the sum of the tasks in section 13": "La charge planifiée est la somme des tâches de la section 13",
    "It includes work that no single gap carries, and it is the reference.": "Elle comprend des travaux qu'aucun écart ne porte seul, et c'est elle qui fait foi.",
    "Points to be confirmed by the client": "Points à confirmer par le client",
    "Subject": "Sujet",
    "Question": "Question",
    "Hypothesis retained": "Hypothèse retenue",
    # ── Shell : en-tête, héros, sommaire, pied ─────────────────────────────
    "Autonomous Salesforce Studio": "Studio Salesforce autonome",
    "Humans · Autonomous Salesforce Studio": "Humans · Studio Salesforce autonome",
    "Execution #": "Exécution nº",
    "Execution": "Exécution",
    "Coverage": "Couverture",
    "Print · PDF": "Imprimer · PDF",
    "Print or save as PDF": "Imprimer ou enregistrer en PDF",
    "Document outline": "Plan du document",
    "Project": "Projet",
    "Solution Design Specification · #": "Spécification de conception de la solution · nº",
    "Rebuilt at": "Reconstruit le",
    "Status": "Statut",
    "Agents involved": "Agents mobilisés",
    "Validation": "Validation",
    "Programmatic coverage validator": "Validateur de couverture programmatique",
    "(Emma)": "(Emma)",
    "Restructured deliverable — derived from the": "Livrable restructuré — issu des",
    "agent artifacts persisted for execution #": "artefacts d'agents conservés pour l'exécution nº",
    ". JSON deliverables rendered as nested tables. Mermaid blocks rendered inline. Every section maps to one authoring agent and one original artifact.":
        ". Les livrables JSON sont rendus en tableaux imbriqués, les blocs Mermaid en diagrammes. Chaque section correspond à un agent auteur et à un artefact d'origine.",
    ". JSON deliverables → tables. Mermaid blocks → rendered diagrams.":
        ". Livrables JSON → tableaux. Blocs Mermaid → diagrammes.",
    "Contents": "Sommaire",
    "Twelve scenes,": "Douze scènes,",
    "Thirteen scenes,": "Treize scènes,",  # F1.3 : section 13 (WBS)
    "one specification": "une spécification",
    "End of": "Fin de la",
    "specification": "spécification",
    "This document is the hand-off between the SDS phase and the BUILD phase. Diego (Apex), Zara (LWC), Raj (Admin) and Jordan (DevOps) will now implement against this blueprint — no improvisation, no missing pieces.":
        "Ce document est le passage de relais entre la phase SDS et la phase BUILD. Diego (Apex), Zara (LWC), Raj (Admin) et Jordan (DevOps) vont maintenant réaliser ce plan — sans improvisation, sans pièce manquante.",
    "Content generated by artificial intelligence. To be reviewed and validated by a professional before any use.":
        # Texte de référence de backend/app/utils/ai_disclosure.py (MENTION_IA["fr"]),
        # repris à l'identique (vérifié par test).
        "Contenu genere par une intelligence artificielle. A relire et valider par un professionnel avant tout usage.",
    "FIT": "AJUSTER",
    "CLOSE ✕": "FERMER ✕",
    "WHEEL: ZOOM · DRAG: MOVE · ESC: CLOSE": "MOLETTE : ZOOM · GLISSER : DÉPLACER · ÉCHAP : FERMER",
    # Sommaire latéral
    "Project Overview": "Présentation du projet",
    "1.1 · Project Identity": "1.1 · Identité du projet",
    "1.2 · Initial Business Needs (User Brief)": "1.2 · Besoins métier initiaux (brief client)",
    "Business Requirements (Sophie — PM)": "Exigences métier (Sophie — PM)",
    "2.1 · Requirements Summary": "2.1 · Synthèse des exigences",
    "2.3 · Constraints": "2.3 · Contraintes",
    "2.4 · Assumptions": "2.4 · Hypothèses",
    "Use Cases (Olivia — BA)": "Cas d'usage (Olivia — BA)",
    "3.1 · Use Case Index — by Business Requirement": "3.1 · Index des cas d'usage — par exigence métier",
    "Use Case Digest (Emma — Research Analyst)": "Synthèse des cas d'usage (Emma — Research Analyst)",
    "4.1 · Synthesis by Business Requirement": "4.1 · Synthèse par exigence métier",
    "4.2 · Cross-Cutting Concerns": "4.2 · Sujets transverses",
    "4.3 · Recommendations to Architect": "4.3 · Recommandations à l'architecte",
    "4.4 · Data Volume Estimates": "4.4 · Volumétrie estimée",
    "As-Is Analysis (Marcus — Solution Architect)": "Analyse de l'existant (Marcus — Solution Architect)",
    "5.1 · Organization": "5.1 · Organisation",
    "5.2 · Standard Objects in Org": "5.2 · Objets standard de l'org",
    "Solution Design (Marcus — Solution Architect)": "Conception de la solution (Marcus — Solution Architect)",
    "6.1 · Data Model — Entity Relationship Diagram": "6.1 · Modèle de données — diagramme entité-relation",
    "6.2 · Custom Objects": "6.2 · Objets personnalisés",
    "6.3 · Custom Object Field Details": "6.3 · Détail des champs des objets personnalisés",
    "6.4 · Relationships": "6.4 · Relations",
    "6.5 · Security Model": "6.5 · Modèle de sécurité",
    "6.6 · Queues": "6.6 · Files d'attente",
    "6.7 · Reporting": "6.7 · Rapports",
    "6.8 · Automation Design": "6.8 · Conception des automatisations",
    "6.9 · Integration Points": "6.9 · Points d'intégration",
    "6.10 · UI Components": "6.10 · Composants d'interface",
    "6.11 · Use Case → Architecture Traceability": "6.11 · Traçabilité cas d'usage → architecture",
    "6.12 · Technical Considerations": "6.12 · Considérations techniques",
    "6.13 · Risks": "6.13 · Risques",
    "Gap Analysis (Marcus — Solution Architect)": "Analyse des écarts (Marcus — Solution Architect)",
    "7.1 · Summary": "7.1 · Synthèse",
    "7.2 · Gap Catalog": "7.2 · Catalogue des écarts",
    "7.3 · Migration Considerations": "7.3 · Points d'attention de migration",
    "7.4 · Risk Areas": "7.4 · Zones de risque",
    "Coverage Report (Emma — Research Analyst)": "Rapport de couverture (Emma — Research Analyst)",
    "8.1 · Score by Category": "8.1 · Score par catégorie",
    "8.2 · Critical Gaps": "8.2 · Manques critiques",
    "Data Migration Strategy (Aisha — Data Specialist)": "Stratégie de migration des données (Aisha — Data Specialist)",
    "9.1 · Source Systems": "9.1 · Systèmes sources",
    "9.2 · Target Objects": "9.2 · Objets cibles",
    "9.3 · Migration Strategy": "9.3 · Stratégie de migration",
    "9.4 · Field Mapping": "9.4 · Correspondance des champs",
    "9.5 · Data Cleansing Rules": "9.5 · Règles de nettoyage des données",
    "9.6 · Validation Plan": "9.6 · Plan de validation",
    "9.7 · Rollback Strategy": "9.7 · Stratégie de retour arrière",
    "9.8 · Migration Timeline": "9.8 · Calendrier de migration",
    "9.9 · Custom Migration Fields": "9.9 · Champs de migration dédiés",
    "9.10 · Post-Migration Tasks": "9.10 · Tâches post-migration",
    "Training &amp; Change Management (Lucas — Trainer)": "Formation et conduite du changement (Lucas — Trainer)",
    "10.1 · User Personas": "10.1 · Profils utilisateurs",
    "10.2 · Curriculum": "10.2 · Parcours de formation",
    "10.3 · Training Approach": "10.3 · Approche de formation",
    "10.4 · Adoption Plan": "10.4 · Plan d'adoption",
    "10.5 · Resource Requirements": "10.5 · Ressources nécessaires",
    "10.6 · Timeline": "10.6 · Calendrier",
    "10.7 · Training Risks": "10.7 · Risques de la formation",
    "Test Strategy &amp; QA Approach (Elena — QA Specialist)": "Stratégie de test et approche qualité (Elena — QA Specialist)",
    "11.1 · Strategy": "11.1 · Stratégie",
    "11.2 · Traceability Matrix": "11.2 · Matrice de traçabilité",
    "11.3 · Test Cases": "11.3 · Cas de test",
    "11.4 · Test Data Strategy": "11.4 · Stratégie des données de test",
    "11.5 · Automation Plan": "11.5 · Plan d'automatisation",
    "11.6 · Risk Assessment": "11.6 · Évaluation des risques",
    "11.7 · Behaviours not in the design": "11.7 · Comportements hors conception",
    "CI/CD &amp; Deployment Strategy (Jordan — DevOps Engineer)": "Stratégie CI/CD et de déploiement (Jordan — DevOps Engineer)",
    "12.1 · Environments": "12.1 · Environnements",
    "12.2 · Metadata Inventory": "12.2 · Inventaire des métadonnées",
    "12.3 · Deployment Sequence": "12.3 · Séquence de déploiement",
    "12.4 · CI/CD Pipeline": "12.4 · Chaîne CI/CD",
    "12.5 · Rollback Plan": "12.5 · Plan de retour arrière",
    "12.6 · Monitoring": "12.6 · Supervision",
    "12.7 · Testing Strategy": "12.7 · Stratégie de test",
    "12.8 · Release Schedule": "12.8 · Calendrier des mises en production",

    # ── En-têtes de scène (partials) ───────────────────────────────────────
    "— Scene I": "— Scène I", "— Scene II": "— Scène II", "— Scene III": "— Scène III",
    "— Scene IV": "— Scène IV", "— Scene V": "— Scène V", "— Scene VI": "— Scène VI",
    "— Scene VII": "— Scène VII", "— Scene VIII": "— Scène VIII", "— Scene IX": "— Scène IX",
    "— Scene X": "— Scène X", "— Scene XI": "— Scène XI", "— Scene XII": "— Scène XII",
    "Artifact 01": "Artefact 01", "Artifact 02": "Artefact 02", "Artifact 03": "Artefact 03",
    "Artifact 04": "Artefact 04", "Artifact 05": "Artefact 05", "Artifact 06": "Artefact 06",
    "Artifact 07": "Artefact 07", "Artifact 08": "Artefact 08", "Artifact 09": "Artefact 09",
    "Artifact 10": "Artefact 10", "Artifact 11": "Artefact 11", "Artifact 12": "Artefact 12",
    "(Aisha — Data Specialist)": "(Aisha — Data Specialist)",
    "(Elena — QA Specialist)": "(Elena — QA Specialist)",
    "(Emma — Research Analyst)": "(Emma — Research Analyst)",
    "(Jordan — DevOps Engineer)": "(Jordan — DevOps Engineer)",
    "(Lucas — Trainer)": "(Lucas — Trainer)",
    "(Marcus — Solution Architect)": "(Marcus — Solution Architect)",
    "(Olivia — BA)": "(Olivia — BA)",
    "(Sophie — PM)": "(Sophie — PM)",

    # ── 1. Présentation du projet ──────────────────────────────────────────
    "1.1 Project Identity": "1.1 Identité du projet",
    "Project name": "Nom du projet",
    "Description": "Description",
    "1.2 Initial Business Needs": "1.2 Besoins métier initiaux",
    "(User Brief)": "(brief client)",
    "The following needs were submitted in the original brief and triggered Sophie's requirements extraction.":
        "Les besoins suivants figuraient dans le brief d'origine et ont déclenché l'extraction des exigences par Sophie.",
    "Need": "Besoin",
    "These": "Ces",
    "informal needs were transformed by Sophie into": "besoins informels ont été transformés par Sophie en",
    "structured Business Requirements, then by Olivia into": "exigences métier structurées, puis par Olivia en",
    "Use Cases — see sections 2 and 3.": "cas d'usage — voir les sections 2 et 3.",

    # ── 2. Exigences métier ────────────────────────────────────────────────
    "Business Requirements": "Exigences métier",
    "2.1 Requirements Summary": "2.1 Synthèse des exigences",
    "BRs)": "BR)",
    "All requirements extracted by Sophie, with category, priority, stakeholder, and traceability to use cases.":
        "Toutes les exigences extraites par Sophie, avec catégorie, priorité, partie prenante et traçabilité vers les cas d'usage.",
    "Title": "Titre",
    "Category": "Catégorie",
    "Priority": "Priorité",
    "Stakeholder": "Partie prenante",
    "Fields": "Champs",
    "Validation Rules": "Règles de validation",
    "Dependencies": "Dépendances",
    "Acceptance Criteria": "Critères d'acceptation",
    "2.3 Constraints": "2.3 Contraintes",
    "Type": "Type",
    "2.4 Assumptions": "2.4 Hypothèses",

    # ── 3. Cas d'usage ─────────────────────────────────────────────────────
    "Use Cases": "Cas d'usage",
    "Olivia produced": "Olivia a produit",
    "use cases from the": "cas d'usage à partir des",
    "BRs — an average of": "BR, soit en moyenne",
    "UCs per requirement. Each UC has an actor, a trigger, and a step-by-step main flow.":
        "cas d'usage par exigence. Chaque cas d'usage a un acteur, un déclencheur et un déroulé principal pas à pas.",
    "3.1 Use Case Index": "3.1 Index des cas d'usage",
    "by Business Requirement": "par exigence métier",
    "# UCs": "Nb de cas d'usage",
    "Actor(s)": "Acteur(s)",
    "Actor": "Acteur",
    "Trigger": "Déclencheur",
    "Main Flow": "Déroulé principal",

    # ── 4. Synthèse des cas d'usage ────────────────────────────────────────
    "Use Case Digest": "Synthèse des cas d'usage",
    "Emma analyzed": "Emma a analysé",
    "of the use cases to extract architectural signals: shared objects, integration points, security implications, and data volume estimates. This digest informs Marcus's solution design.":
        "cas d'usage pour en extraire les signaux d'architecture : objets partagés, points d'intégration, enjeux de sécurité et volumétrie. Cette synthèse alimente la conception de Marcus.",
    "4.1 Synthesis by": "4.1 Synthèse par",
    "Business Requirement": "exigence métier",
    "Complexity": "Complexité",
    "Architectural notes": "Notes d'architecture",
    "automation": "automatisation",
    "4.2 Cross": "4.2 Sujets",
    "Cutting Concerns": "transverses",
    "Shared objects": "Objets partagés",
    "Object": "Objet",
    "Used by": "Utilisé par",
    "Integration points": "Points d'intégration",
    "Security requirements": "Exigences de sécurité",
    "4.3 Recommendations to Architect": "4.3 Recommandations à l'architecte",
    "4.4 Data Volume Estimates": "4.4 Volumétrie estimée",
    "Year 1 records": "Enregistrements la 1re année",
    "Notes": "Notes",

    # ── 5. Analyse de l'existant ───────────────────────────────────────────
    "As-Is Analysis": "Analyse de l'existant",
    "Marcus inspected the existing Salesforce org to baseline what is already in place before designing the target architecture.":
        "Marcus a examiné l'org Salesforce existante pour établir ce qui est déjà en place avant de concevoir l'architecture cible.",
    "5.1 Organization": "5.1 Organisation",
    "5.2 Standard Objects in Org": "5.2 Objets standard de l'org",
    "Custom fields": "Champs personnalisés",
    # Correctifs Vauclerc, lot D — greenfield
    "No existing Salesforce org: this is a greenfield project.":
        "Pas d'org Salesforce existante : il s'agit d'un projet greenfield.",
    "The objects listed below are the standard baseline of the new org, not an inventory of a client org.":
        "Les objets ci-dessous sont la base standard de la nouvelle org, pas l'inventaire d'une org du client.",
    "5.1 Target org": "5.1 Org cible",
    "Target edition": "Édition cible",
    "Salesforce product": "Produit Salesforce",
    "not stated in the brief": "non précisée dans le brief",
    "not stated on the project sheet": "non précisé sur la fiche projet",
    "5.2 Standard baseline objects": "5.2 Objets standard de base",

    # ── 6. Conception de la solution ───────────────────────────────────────
    "Solution Design": "Conception de la solution",
    "The target architecture: data model, security, automation, integrations, UI. This is the longest section of the SDS — Marcus must produce this in enough detail for BUILD agents (Diego/Zara) to implement without inventing missing pieces.":
        "L'architecture cible : modèle de données, sécurité, automatisations, intégrations, interface. C'est la section la plus longue du SDS — Marcus la détaille assez pour que les agents du BUILD (Diego, Zara) la réalisent sans inventer de pièce manquante.",
    "This section is the primary input to all BUILD-phase agents. Every gap or vagueness here translates into improvisation by Diego (Apex), Zara (LWC), Raj (Admin) and Jordan (DevOps).":
        "Cette section est l'entrée principale de tous les agents de la phase BUILD. Tout manque ou flou ici se traduit par de l'improvisation chez Diego (Apex), Zara (LWC), Raj (Admin) et Jordan (DevOps).",
    "6.1 Data Model": "6.1 Modèle de données",
    "Entity Relationship Diagram": "diagramme entité-relation",
    "The target data model has": "Le modèle de données cible compte",
    "standard objects extended,": "objets standard étendus,",
    "new custom objects, and": "nouveaux objets personnalisés et",
    "relationships.": "relations.",
    "Figure 1 — Target ERD (": "Figure 1 — ERD cible (",
    "custom objects,": "objets personnalisés,",
    "relationships) — generated from the ERD block written by Marcus":
        "relations) — généré à partir du bloc ERD rédigé par Marcus",
    "6.2 Custom Objects": "6.2 Objets personnalisés",
    "API name": "Nom d'API",
    "Sharing": "Partage",
    "Purpose": "Rôle",
    "# Fields": "Nb de champs",
    "6.3 Custom Object": "6.3 Objets personnalisés",
    "Field Details": "détail des champs",
    "fields": "champs",
    "Req?": "Obligatoire ?",
    "Picklist values:": "Valeurs de liste :",
    "6.4 Relationships": "6.4 Relations",
    "Parent": "Parent",
    "Child": "Enfant",
    "Field": "Champ",
    "6.5 Security Model": "6.5 Modèle de sécurité",
    "Profiles (": "Profils (",
    "Profile": "Profil",
    "License": "Licence",
    "Permission Sets (": "Ensembles d'autorisations (",
    "Permission Set": "Ensemble d'autorisations",
    "Object permissions": "Droits par objet",
    "Field permissions": "Droits par champ",
    "Editable fields": "Champs modifiables",
    "Read-only fields": "Champs en lecture seule",
    "C: create, R: read, E: edit, D: delete, VA: view all records, MA: modify all records.":
        "C : créer, L : lire, M : modifier, S : supprimer, VT : voir tout, MT : modifier tout.",
    "C": "C", "R": "L", "E": "M", "D": "S", "VA": "VT", "MA": "MT",
    "Grants": "Accorde",
    "Sharing Rules (": "Règles de partage (",
    "Name": "Nom",
    "Criteria": "Critères",
    "Shared with": "Partagé avec",
    "Access": "Accès",
    "Org-Wide Defaults (": "Paramètres de partage par défaut (",
    "Internal": "Interne",
    "External": "Externe",
    "6.6 Queues": "6.6 Files d'attente",
    "Queue": "File d'attente",
    "Members type": "Type de membres",
    "Members": "Membres",
    "6.7 Reporting": "6.7 Rapports",
    "Reports (": "Rapports (",
    "Filters": "Filtres",
    "Grouping": "Regroupement",
    "Dashboards (": "Tableaux de bord (",
    "Dashboard": "Tableau de bord",
    "Components (": "Composants (",
    "total)": "au total)",
    "components:": "composants :",
    "6.8 Automation Design": "6.8 Conception des automatisations",
    "Flows (": "Flows (",
    "Flow name": "Nom du flow",
    "UC refs": "Réf. cas d'usage",
    "Apex Triggers (": "Triggers Apex (",
    "Events": "Événements",
    "Handler class": "Classe de traitement",
    "Scheduled Jobs (": "Tâches planifiées (",
    "Job": "Tâche",
    "Schedule": "Planification",
    "Platform Events (": "Événements de plateforme (",
    "Event": "Événement",
    "fields (": "champs (",
    "6.9 Integration Points": "6.9 Points d'intégration",
    "system": "système",
    "6.10 UI Components": "6.10 Composants d'interface",
    "Lightning Apps (": "Applications Lightning (",
    "App": "Application",
    "Tabs": "Onglets",
    "tabs:": "onglets :",
    "Lightning Pages (": "Pages Lightning (",
    "Page": "Page",
    "Components": "Composants",
    "LWC Components (": "Composants LWC (",
    "Target": "Cible",
    "Quick Actions (": "Actions rapides (",
    "Action": "Action",
    "Flow": "Flow",
    "6.11 Use Case → Architecture Traceability": "6.11 Traçabilité cas d'usage → architecture",
    "UCs)": "cas d'usage)",
    "For each UC, the architecture elements that implement it. This is what Emma's coverage validator checks against.":
        "Pour chaque cas d'usage, les éléments d'architecture qui le réalisent. C'est ce que vérifie le validateur de couverture d'Emma.",
    "Architecture references": "Références d'architecture",
    "6.12 Technical Considerations": "6.12 Considérations techniques",
    "Topic": "Sujet",
    "Consideration": "Point d'attention",
    "Mitigation": "Atténuation",
    "6.13 Risks": "6.13 Risques",
    "Risk": "Risque",
    "Probability": "Probabilité",
    "Impact": "Impact",

    # ── 7. Analyse des écarts ──────────────────────────────────────────────
    "Gap Analysis": "Analyse des écarts",
    "Marcus identified": "Marcus a identifié",
    "gaps to fill, totalling an estimated": "écarts à combler, pour un total estimé de",
    "effort-days.": "jours-homme.",
    "7.1 Summary": "7.1 Synthèse",
    "Total gaps": "Total des écarts",
    "Total effort (days)": "Charge totale (jours)",
    "Gaps by category": "Écarts par catégorie",
    "Count": "Nombre",
    "% of total": "% du total",
    "Gaps by complexity": "Écarts par complexité",
    "Gaps by responsible agent": "Écarts par agent responsable",
    "Agent": "Agent",
    "Gap count": "Nombre d'écarts",
    "7.2 Gap Catalog": "7.2 Catalogue des écarts",
    "gaps)": "écarts)",
    "Each gap with category, complexity, responsible agent, effort estimate and acceptance criteria. Sorted as produced by Marcus.":
        "Chaque écart avec sa catégorie, sa complexité, l'agent responsable, la charge estimée et les critères d'acceptation, dans l'ordre produit par Marcus.",
    "Title / Description": "Titre / description",
    "Effort (d)": "Charge (j)",
    "7.3 Migration Considerations": "7.3 Points d'attention de migration",
    "7.4 Risk Areas": "7.4 Zones de risque",
    "Risk area": "Zone de risque",
    "Severity": "Sévérité",
    "Description / mitigation": "Description / atténuation",

    # ── 8. Rapport de couverture ───────────────────────────────────────────
    "Coverage Report": "Rapport de couverture",
    "Emma's programmatic validator scored Marcus's solution design at":
        "Le validateur programmatique d'Emma a évalué la conception de Marcus à",
    "%. Verdict thresholds: approved from 95%, minor revision from 80%. Method:":
        " %. Seuils du verdict : approuvé à partir de 95 %, révision mineure à partir de 80 %. Méthode :",
    "8.1 Score by Category": "8.1 Score par catégorie",
    "Score": "Score",
    "Missing elements": "Éléments manquants",
    # F1.3 (05/12/2026)
    "6.8b Other design elements": "6.8b Autres éléments de la conception",
    "— Scene XIII": "— Scène XIII", "Artifact 13": "Artefact 13",
    "Work Breakdown Structure": "Découpage des travaux (WBS)",
    "Work Breakdown Structure (Marcus — Solution Architect)": "Découpage des travaux — WBS (Marcus — architecte de solution)",
    "No work breakdown structure was produced for this execution.": "Aucun découpage des travaux n'a été produit pour cette exécution.",
    "phases,": "phases,", "tasks.": "tâches.", "Task": "Tâche", "Agent": "Agent",
    "Effort (days)": "Charge (jours)", "Dependencies": "Dépendances",
    "as written by Marcus": "tels que rédigés par Marcus",
    "(none)": "(aucun)",
    "8.2 Critical Gaps": "8.2 Manques critiques",
    # S2 et S15 (23/12/2026) : incohérences constatées par script, logique des flows
    "8.3 Inconsistencies to resolve before the build": "8.3 Incohérences à lever avant la construction",
    "8.3 · Inconsistencies": "8.3 · Incohérences",
    "Element": "Élément", "Finding": "Constat", "Correction": "Correction",
    "None found by the automatic checks (number formats, duplicate rules, migration fields).":
        "Aucune, d'après les contrôles automatiques (formats de nombres, règles en double, champs de la reprise).",
    "This score measures whether each element named by the use cases exists in the design. It does not measure whether every requested behaviour is implemented.":
        "Ce score mesure la présence, dans la conception, de chaque élément nommé par les cas d'usage. Il ne mesure pas si chaque comportement demandé est réalisé.",
    "requested behaviours are not implemented by the design: see section 11.7.":
        "comportements demandés ne sont pas réalisés par la conception : voir la section 11.7.",
    "Step": "Étape", "What it does": "Ce qu'elle fait", "Error handling:": "Gestion des erreurs :",
    "The design does not detail the steps of this flow.": "La conception ne détaille pas les étapes de ce flow.",
    "gaps account for the missing": "manques représentent la part non couverte de",
    "Missing element": "Élément manquant",
    # Reprise R2 : rapprochements de CAL-08
    "Objects matched under another name": "Objets rapprochés sous un autre nom",
    "Counted as covered: each name cited by the use cases below was matched to an object of the design that bears another name. To be checked.":
        "Comptés comme couverts : chaque nom cité par les cas d'usage ci-dessous a été rapproché d'un objet de la conception qui porte un autre nom. À vérifier.",
    "Name cited by the use cases": "Nom cité par les cas d'usage",
    "Object in the design": "Objet de la conception",
    "Match": "Rapprochement",
    "same meaning": "même sens",
    "same name, other spelling": "même nom, autre graphie",
    "Not counted as objects (Salesforce metadata cited by the use cases):":
        "Non comptés comme objets (métadonnées Salesforce citées par les cas d'usage) :",

    # ── 9. Migration des données ───────────────────────────────────────────
    "Data Migration Strategy": "Stratégie de migration des données",
    "Aisha designed the data migration from legacy systems to the new Salesforce org.":
        "Aisha a conçu la migration des données des systèmes existants vers la nouvelle org Salesforce.",
    "source systems,": "systèmes sources,",
    "target objects.": "objets cibles.",
    "9.1 Source Systems": "9.1 Systèmes sources",
    "Format": "Format",
    "Estimated volume": "Volume estimé",
    "Quality concerns": "Points de qualité",
    "9.2 Target Objects": "9.2 Objets cibles",
    "Records": "Enregistrements",
    "Key fields": "Champs clés",
    "Order": "Ordre",
    "External ID": "ID externe",
    "9.3 Migration Strategy": "9.3 Stratégie de migration",
    "Approach": "Approche",
    "Tool": "Outil",
    "Migration Phases (": "Phases de migration (",
    "Phase": "Phase",
    "Duration": "Durée",
    "9.4 Field Mapping": "9.4 Correspondance des champs",
    "object mappings)": "correspondances d'objets)",
    "Source field": "Champ source",
    "Target field": "Champ cible",
    "Transform": "Transformation",
    "9.5 Data Cleansing Rules": "9.5 Règles de nettoyage des données",
    "Field / Topic": "Champ / sujet",
    "Rule": "Règle",
    "Action / treatment": "Action / traitement",
    "9.6 Validation Plan": "9.6 Plan de validation",
    "Pre-migration": "Avant migration",
    "Post-migration": "Après migration",
    "9.7 Rollback Strategy": "9.7 Stratégie de retour arrière",
    "Steps": "Étapes",
    "9.8 Migration Timeline": "9.8 Calendrier de migration",
    "Figure 2 — Migration phases timeline": "Figure 2 — Calendrier des phases de migration",
    "Week": "Semaine",
    "Activities": "Activités",
    "Total duration:": "Durée totale :",
    "9.9 Custom Migration Fields": "9.9 Champs de migration dédiés",
    "Auxiliary fields added to target objects to support traceability, batch tagging, and rollback.":
        "Champs auxiliaires ajoutés aux objets cibles pour la traçabilité, le marquage des lots et le retour arrière.",
    "9.10 Post": "9.10 Tâches",
    "Migration Tasks": "post-migration",
    "Task": "Tâche",
    "Timing / Owner": "Échéance / responsable",

    # ── 10. Formation ──────────────────────────────────────────────────────
    "Training &amp; Change Management": "Formation et conduite du changement",
    "Lucas designed the user enablement plan: persona-based curriculum, adoption KPIs, and a multi-phase rollout aligned with the project WBS.":
        "Lucas a conçu le plan d'accompagnement des utilisateurs : parcours par profil, indicateurs d'adoption et déploiement en plusieurs phases aligné sur le WBS du projet.",
    "10.1 User Personas": "10.1 Profils utilisateurs",
    "Total users estimated:": "Nombre d'utilisateurs estimé :",
    # Correctifs Vauclerc, lot C : sections d'experts vides ou en échec.
    "Section not produced:": "Section non produite :",
    "no deliverable was recorded for this execution.": "aucun livrable n'a été enregistré pour cette exécution.",
    "Warning: the last run of this specialist failed; the content below comes from an earlier run. Cause:":
        "Attention : le dernier passage de ce spécialiste a échoué ; le contenu ci-dessous vient d'un passage précédent. Cause :",
    "role": "rôle",
    "training priority": "priorité de formation",
    "10.2 Curriculum": "10.2 Parcours de formation",
    "modules)": "modules)",
    "Module": "Module",
    "Audience": "Public",
    "Learning objectives": "Objectifs pédagogiques",
    "10.3 Training Approach": "10.3 Approche de formation",
    "methodology": "méthode",
    "delivery methods": "modalités",
    "phasing": "phasage",
    "10.4 Adoption Plan": "10.4 Plan d'adoption",
    "Champions program": "Programme de référents",
    "Communication plan": "Plan de communication",
    "When": "Quand",
    "Message / channel": "Message / canal",
    "Channel": "Canal",
    "Content": "Contenu",
    "Frequency": "Fréquence",
    "Measurement": "Mesure",
    "Success criteria": "Critères de réussite",
    "10.5 Resource Requirements": "10.5 Ressources nécessaires",
    "trainers": "formateurs",
    "environments": "environnements",
    "materials to produce": "supports à produire",
    "10.6 Timeline": "10.6 Calendrier",
    "Training timeline is aligned with the project WBS.": "Le calendrier de formation est aligné sur le WBS du projet.",
    "Timing": "Échéance",
    "10.7 Training Risks": "10.7 Risques de la formation",

    # ── 11. Stratégie de test ──────────────────────────────────────────────
    "Test Strategy &amp; QA Approach": "Stratégie de test et approche qualité",
    "Elena defined the test strategy:": "Elena a défini la stratégie de test :",
    "traceability entries,": "entrées de traçabilité,",
    "test cases, with full UC↔code traceability.": "cas de test, avec une traçabilité complète cas d'usage ↔ code.",
    "11.1 Strategy": "11.1 Stratégie",
    "Test Environments (": "Environnements de test (",
    "Test data": "Données de test",
    "Tools": "Outils",
    "Exit Criteria": "Critères de sortie",
    "Criterion": "Critère",
    "11.2 Traceability Matrix": "11.2 Matrice de traçabilité",
    "entries)": "entrées)",
    "UC Title": "Titre du cas d'usage",
    "Test Cases": "Cas de test",
    "Architecture refs": "Réf. d'architecture",
    "11.3 Test Cases": "11.3 Cas de test",
    "Summary view of test cases. The full bodies (preconditions, steps, assertions, apex hints) are stored in the Elena deliverable.":
        "Vue de synthèse des cas de test. Le détail complet (préconditions, étapes, assertions, indications Apex) figure dans le livrable d'Elena.",
    "UC ref": "Réf. cas d'usage",
    "11.4 Test Data Strategy": "11.4 Stratégie des données de test",
    "seed data": "données d'amorçage",
    "object": "objet",
    "count": "nombre",
    "key fields": "champs clés",
    "bulk test data": "données de test en volume",
    "purpose": "rôle",
    "negative test data": "données de test négatives",
    "scenario": "scénario",
    "missing field": "champ manquant",
    "expected error": "erreur attendue",
    "duplicate field": "champ en doublon",
    "invalid field": "champ invalide",
    "invalid value": "valeur invalide",
    "11.5 Automation Plan": "11.5 Plan d'automatisation",
    "apex tests": "tests Apex",
    "class name": "nom de classe",
    "methods": "méthodes",
    "covers": "couvre",
    "flow tests": "tests de flows",
    "flow name": "nom du flow",
    "test scenario": "scénario de test",
    "uc ref": "réf. cas d'usage",
    "11.6 Risk Assessment": "11.6 Évaluation des risques",
    "11.7 Behaviours not in the design": "11.7 Comportements hors conception",
    "Behaviours requested by the use cases that the design does not implement. They are not tested: they must be added to the design, or dropped from the use cases.":
        "Comportements demandés par les cas d'usage que la conception ne réalise pas. Ils ne sont pas testés : il faut les ajouter à la conception, ou les retirer des cas d'usage.",
    "Behaviour": "Comportement",
    "Reason": "Raison",
    "No behaviour requested by the use cases is missing from the design.":
        "Aucun comportement demandé par les cas d'usage n'est absent de la conception.",

    # ── 12. CI/CD et déploiement ───────────────────────────────────────────
    "Deployment &amp; CI/CD": "Déploiement et CI/CD",
    "Jordan defined the deployment strategy:": "Jordan a défini la stratégie de déploiement :",
    "environments,": "environnements,",
    "metadata components,": "composants de métadonnées,",
    "deployment phases.": "phases de déploiement.",
    "12.1 Environments": "12.1 Environnements",
    "Figure 3 — Environment promotion path": "Figure 3 — Chemin de promotion entre environnements",
    "Data strategy": "Stratégie de données",
    "Refresh": "Rafraîchissement",
    "12.2 Metadata Inventory": "12.2 Inventaire des métadonnées",
    "Component type": "Type de composant",
    "12.3 Deployment Sequence": "12.3 Séquence de déploiement",
    "phases)": "phases)",
    "Figure 4 — Phased deployment sequence (top to bottom)": "Figure 4 — Séquence de déploiement par phases (de haut en bas)",
    "Rollback": "Retour arrière",
    "12.4 CI/CD Pipeline": "12.4 Chaîne CI/CD",
    "tool": "outil",
    "branching strategy": "stratégie de branches",
    "workflows": "workflows",
    "name": "nom",
    "trigger": "déclencheur",
    "steps": "étapes",
    "12.5 Rollback Plan": "12.5 Plan de retour arrière",
    "strategy": "stratégie",
    "prevention": "prévention",
    "data recovery": "reprise des données",
    "12.6 Monitoring": "12.6 Supervision",
    "post deployment checks": "contrôles après déploiement",
    "ongoing monitoring": "supervision continue",
    "alerting": "alertes",
    "12.7 Testing Strategy": "12.7 Stratégie de test",
    "12.8 Release Schedule": "12.8 Calendrier des mises en production",
    "cadence": "cadence",
    "maintenance window": "fenêtre de maintenance",
    "release phases": "phases de mise en production",
    "hotfix process": "processus de correctif urgent",
}

# Valeurs de données affichées par le gabarit (verdict, catégories, sévérité).
VALEURS_FR: Dict[str, str] = {
    "APPROVED": "APPROUVÉ", "NEEDS_MINOR_REVISION": "RÉVISION MINEURE",
    "NEEDS_REVISION": "À RÉVISER", "REJECTED": "REFUSÉ",
    "data_model": "modèle de données", "automation": "automatisations",
    "ui_components": "composants d'interface", "uc_traceability": "traçabilité des cas d'usage",
    "DATA_MODEL": "MODÈLE DE DONNÉES", "AUTOMATION": "AUTOMATISATION", "UI": "INTERFACE",
    "high": "élevée", "medium": "moyenne", "low": "faible", "critical": "critique",
}

#: Gravités du contrôle de cohérence (écrites en français par le script).
VALEURS_EN: Dict[str, str] = {"majeure": "major", "mineure": "minor"}

#: Clés JSON des étapes de flow. Une clé inconnue est rendue telle quelle, en mots séparés.
CLES_FR: Dict[str, str] = {
    "object": "objet", "filter": "filtre", "filters": "filtres", "purpose": "rôle", "conditions": "conditions",
    "field_assignments": "valeurs affectées", "assignments": "valeurs affectées", "message": "message",
    "path": "branche", "action": "action", "collection": "collection", "store": "valeurs lues",
    "fields": "champs", "criteria": "critères", "description": "description", "next": "suite",
    "fault_path": "en cas d'erreur",
}

# Chaînes du contexte (tools/lib/collect_sds.py) : sommaire, statut, héros.
TOC_FR: Dict[str, str] = {
    "Project Overview": "Présentation du projet", "Business Requirements": "Exigences métier",
    "Use Cases": "Cas d'usage", "Use Case Digest": "Synthèse des cas d'usage",
    "As-Is Analysis": "Analyse de l'existant", "Solution Design": "Conception de la solution",
    "Gap Analysis": "Analyse des écarts", "Coverage Report": "Rapport de couverture",
    "Data Migration Strategy": "Stratégie de migration des données",
    "Training & Change Mgmt": "Formation et conduite du changement",
    "Test Strategy & QA": "Stratégie de test et qualité", "CI/CD & Deployment": "CI/CD et déploiement", "Work Breakdown Structure": "Découpage des travaux (WBS)",
    "User brief": "Brief client", "Sophie — PM": "Sophie — PM", "Olivia — BA": "Olivia — BA",
    "Emma — Research": "Emma — Research", "Marcus — Architect": "Marcus — Architecte",
    "Aisha — Data": "Aisha — Data", "Lucas — Trainer": "Lucas — Formation",
    "Elena — QA": "Elena — QA", "Jordan — DevOps": "Jordan — DevOps",
}
STATUTS_FR: Dict[str, str] = {
    "DRAFT": "BROUILLON", "PENDING": "EN ATTENTE", "RUNNING": "EN COURS",
    "IN REVIEW": "EN RELECTURE", "APPROVED": "APPROUVÉ", "BUILD DONE": "BUILD TERMINÉ",
    "FAILED": "ÉCHEC",
}
SOUS_TITRE_PAR_DEFAUT_EN = (
    "This document consolidates the deliverables of eight specialised agents — from "
    "Sophie's business requirements to Jordan's deployment pipeline — into a single, "
    "structured specification.")
SOUS_TITRE_PAR_DEFAUT_FR = (
    "Ce document réunit les livrables de huit agents spécialisés — des exigences métier "
    "de Sophie à la chaîne de déploiement de Jordan — en une seule spécification structurée.")


def traducteur(langue: str):
    """Rend ``(_, _v)`` pour la langue (``fr`` ou ``en``)."""
    catalogue = CATALOGUE_FR if langue == "fr" else None

    def _(texte: str) -> str:
        if catalogue is None:
            return texte
        if texte not in catalogue:
            raise TraductionManquante(f"gabarit SDS : pas de traduction '{langue}' pour {texte!r}")
        return catalogue[texte]

    def _v(valeur: Any) -> Any:
        if not isinstance(valeur, str):
            return valeur
        return (VALEURS_FR if langue == "fr" else VALEURS_EN).get(valeur, valeur)

    return _, _v


def libelle_cle(cle: Any, langue: str) -> str:
    """Libellé d'une clé JSON écrite par un agent (« field_assignments » → « valeurs affectées »)."""
    mots = str(cle).replace("_", " ")
    return CLES_FR.get(str(cle), mots) if langue == "fr" else mots


def mois_annee(date, langue: str) -> str:
    if not date:
        return ""
    if langue == "fr":
        return f"{MOIS_FR[date.month - 1]} {date.year}"
    return date.strftime("%B %Y")


def installer_i18n(env, langue: Optional[str]) -> str:
    """Pose ``_``, ``_v``, ``langue_sds`` et le filtre ``mois_annee`` sur un
    environnement Jinja ; rend la langue retenue."""
    code = langue_du_projet(langue)
    _, _v = traducteur(code)
    env.globals.update({"_": _, "_v": _v, "_k": lambda c: libelle_cle(c, code), "langue_sds": code})
    env.filters["mois_annee"] = lambda d: mois_annee(d, code)
    return code


_RE_TOC_UC = re.compile(r"^Use Cases — (\d+) UCs$")
_RE_TOC_COUV = re.compile(r"^Coverage Report — (.+)%$")


def localiser_contexte(contexte: Dict[str, Any], langue: str) -> Dict[str, Any]:
    """Traduit les chaînes fixes que tools/lib/collect_sds.py met dans le
    contexte (sommaire, statut, héros). Sans effet en anglais."""
    if langue != "fr":
        return contexte
    for entree in contexte.get("toc") or []:
        titre = entree.get("title", "")
        m_uc, m_couv = _RE_TOC_UC.match(titre), _RE_TOC_COUV.match(titre)
        if m_uc:
            entree["title"] = f"Cas d'usage — {m_uc.group(1)} cas d'usage"
        elif m_couv:
            entree["title"] = f"Rapport de couverture — {m_couv.group(1)} %"
        else:
            entree["title"] = TOC_FR.get(titre, titre)
        entree["author"] = TOC_FR.get(entree.get("author", ""), entree.get("author", ""))
    statut = contexte.get("status") or {}
    if statut.get("label"):
        statut["label"] = STATUTS_FR.get(statut["label"], statut["label"])
    heros = contexte.get("hero") or {}
    nom = ((contexte.get("project") or {}).get("name")) or ""
    if heros.get("title_html", "").endswith(",<br><em>structured</em><br>as a single brief."):
        heros["title_html"] = f"{nom},<br><em>structuré</em><br>en un seul brief."
    if heros.get("subtitle") == SOUS_TITRE_PAR_DEFAUT_EN:
        heros["subtitle"] = SOUS_TITRE_PAR_DEFAUT_FR
    return contexte
