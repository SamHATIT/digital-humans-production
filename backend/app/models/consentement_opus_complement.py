"""Mission UI-S, S7 — consentement Opus complémentaire, donné dans le fil.

Quand le montant Opus accepté au lancement approche, Sophie le dit dans le fil
avec deux choix : continuer sur Opus avec un supplément, ou passer sur Sonnet.
La ligne d'origine (``opus_consents``) est immuable et unique par (exécution,
modèle) : un complément est donc une ligne à part, rattachée à elle.

  - ``decision`` : ``supplement_accepte`` ou ``bascule_sonnet`` (contrainte CHECK) ;
  - ``credits_supplementaires`` : > 0 pour un supplément, 0 pour une bascule ;
  - ``consommes_au_moment`` / ``plafond_avant`` : ce que l'écran montrait ;
  - ``texte_version`` : version du texte de la carte lue par le client.

Le routeur ne lit pas encore cette table (zone de la mission F1) : à raccorder à
l'intégration, voir docs/missions/RAPPORT_UI_STUDIO_CHAT.md.

Migration : ``030s_studio_complement_opus`` (non appliquée dans cette mission).

Second temps du consentement (migration 036, décision de Sam du 15/12/2026) : après Olivia, le
montant d'Emma, de Marcus (crédits par UC × UC) et la réserve du juge est proposé dans le fil. La
réponse est une ligne ``objet = 'second_temps'`` (une seule par consentement) :
``supplement_accepte`` avec ce montant, ``credits_reserve_juge`` (part réservée au juge, comprise)
et ``uc`` (nombre d'UC sur lequel il est calculé), ou ``bascule_sonnet`` (refus : Emma, Marcus et
le juge passent sur Sonnet ; Sophie et Olivia gardent le premier temps). Les autres lignes
(``objet = 'supplement'``) sont les suppléments et bascules de la carte, comme avant.
"""
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.sql import func

from app.database import Base

DECISION_SUPPLEMENT = "supplement_accepte"
DECISION_BASCULE = "bascule_sonnet"
DECISIONS_COMPLEMENT = (DECISION_SUPPLEMENT, DECISION_BASCULE)
OBJET_SUPPLEMENT = "supplement"
OBJET_SECOND_TEMPS = "second_temps"


class ConsentementOpusComplement(Base):
    __tablename__ = "opus_consent_complements"

    id = Column(Integer, primary_key=True)
    consentement_id = Column(Integer, ForeignKey("opus_consents.id", ondelete="CASCADE"),
                             nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    execution_id = Column(Integer, ForeignKey("executions.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    decision = Column(String(24), nullable=False)
    credits_supplementaires = Column(Integer, nullable=False)
    consommes_au_moment = Column(Integer, nullable=False)
    plafond_avant = Column(Integer, nullable=False)
    texte_version = Column(String(32), nullable=False)
    objet = Column(String(16), nullable=False, default=OBJET_SUPPLEMENT, server_default=OBJET_SUPPLEMENT)
    credits_reserve_juge = Column(Integer, nullable=False, default=0, server_default="0")
    uc = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("decision IN ('supplement_accepte', 'bascule_sonnet')",
                        name="ck_opus_complements_decision"),
        CheckConstraint(
            "(decision = 'supplement_accepte' AND credits_supplementaires > 0) OR "
            "(decision = 'bascule_sonnet' AND credits_supplementaires = 0)",
            name="ck_opus_complements_credits"),
        CheckConstraint("objet IN ('supplement', 'second_temps')", name="ck_opus_complements_objet"),
        CheckConstraint("credits_reserve_juge >= 0 AND credits_reserve_juge <= credits_supplementaires",
                        name="ck_opus_complements_reserve_juge"),
        Index("uq_opus_complements_second_temps", "consentement_id", unique=True,
              postgresql_where=text("objet = 'second_temps'"),
              sqlite_where=text("objet = 'second_temps'")),
    )
