"""Mission F5 — GL-26 : le rôle que chaque agent annonce est celui de `agents_registry.yaml`.

Constat d'origine (17/09, parcours Free) : interrogée sur son rôle, Olivia répondait « En tant que
Project Manager senior », le rôle de Sophie. Statut re-mesuré le 05/12 :
- la cause de ce cas est corrigée en vague 2 / file C (`studio_chat._rendre_historique`) :
  l'historique attribuait chaque tour « assistant » à l'agent courant. Après un échange avec Sophie,
  Olivia lisait « Olivia: En tant que Project Manager senior… » et prolongeait le rôle. Tests :
  `test_vague2_c_langue_persona_agents.py` ;
- aucun test ne confrontait le rôle annoncé dans les prompts au registre. Trois prompts de chat
  annonçaient un autre intitulé que le registre : Marcus « Salesforce Certified Technical
  Architect (CTA) » au lieu de « Solution Architect », Diego « Salesforce Platform Developer II
  Certified » au lieu de « Apex Developer », Zara « Lightning Web Components Developer » au lieu de
  « LWC Developer ».

Ce test lit les prompts réellement chargés : le prompt de chat du registre (`get_chat_profile`),
le fichier `prompts/agents/<prompt_file>.yaml` et le script `agents/roles/<script>`.
"""
import re
from pathlib import Path

import pytest
import yaml

from app.services.agents_registry import get_chat_profile

BACKEND = Path(__file__).resolve().parents[1]
REGISTRE = yaml.safe_load((BACKEND / "config" / "agents_registry.yaml").read_text())["agents"]
NOMS = {a["name"] for a in REGISTRE.values()}
PRESENTATION = re.compile(r"(?:Tu es|You are)\s+\*{0,2}([A-Z][a-zé]+)\*{0,2}")


def _roles(agent):
    return {agent["role"], agent["role_fr"]}


@pytest.mark.parametrize("cle", sorted(REGISTRE))
def test_le_prompt_de_chat_annonce_le_role_du_registre(cle):
    agent = REGISTRE[cle]
    prompt = get_chat_profile(cle)["system_prompt"]
    m = re.search(r"(?:Tu es|You are)\s+([^,\n]+),\s*([^\n.]+)", prompt)
    assert m, f"{cle} : le prompt de chat ne présente pas l'agent"
    assert m.group(1).strip() == agent["name"], f"{cle} se présente comme {m.group(1)!r}"
    annonce = m.group(2)
    assert any(annonce.startswith(r) for r in _roles(agent)), (
        f"{agent['name']} annonce « {annonce} » ; registre : {sorted(_roles(agent))}")


@pytest.mark.parametrize("cle", sorted(REGISTRE))
def test_le_fichier_de_prompt_porte_le_role_du_registre(cle):
    agent = REGISTRE[cle]
    fichier = yaml.safe_load((BACKEND / "prompts" / "agents" / f"{agent['prompt_file']}.yaml").read_text())
    assert fichier["agent_name"] == f"{agent['name']} ({agent['role']})"


@pytest.mark.parametrize("cle", sorted(REGISTRE))
def test_aucun_prompt_d_un_agent_ne_le_presente_comme_un_autre(cle):
    """Le défaut mesuré, sous sa forme générale : un texte chargé pour l'agent X qui dit
    « Tu es Y » ou « You are Y »."""
    agent = REGISTRE[cle]
    sources = {
        "chat du registre": get_chat_profile(cle)["system_prompt"],
        f"prompts/agents/{agent['prompt_file']}.yaml":
            (BACKEND / "prompts" / "agents" / f"{agent['prompt_file']}.yaml").read_text(),
        f"agents/roles/{agent['script']}": (BACKEND / "agents" / "roles" / agent["script"]).read_text(),
    }
    fautes = [(source, nom) for source, texte in sources.items()
              for nom in PRESENTATION.findall(texte) if nom in NOMS and nom != agent["name"]]
    assert fautes == [], f"{agent['name']} présenté comme un autre agent : {fautes}"


def test_controle_negatif_le_test_voit_une_presentation_erronee():
    """Le contrôle ne vaut que s'il détecte la faute d'origine."""
    texte = "Tu es Sophie, Project Manager senior. En tant que Project Manager…"
    noms = [n for n in PRESENTATION.findall(texte) if n in NOMS and n != "Olivia"]
    assert noms == ["Sophie"]
    m = re.search(r"(?:Tu es|You are)\s+([^,\n]+),\s*([^\n.]+)", "Tu es Olivia, Project Manager senior")
    assert not any(m.group(2).startswith(r) for r in _roles(REGISTRE["olivia"]))
