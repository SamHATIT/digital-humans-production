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
"""
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func

from app.database import Base

DECISION_SUPPLEMENT = "supplement_accepte"
DECISION_BASCULE = "bascule_sonnet"
DECISIONS_COMPLEMENT = (DECISION_SUPPLEMENT, DECISION_BASCULE)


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
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("decision IN ('supplement_accepte', 'bascule_sonnet')",
                        name="ck_opus_complements_decision"),
        CheckConstraint(
            "(decision = 'supplement_accepte' AND credits_supplementaires > 0) OR "
            "(decision = 'bascule_sonnet' AND credits_supplementaires = 0)",
            name="ck_opus_complements_credits"),
    )
