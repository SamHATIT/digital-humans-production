// Options du prompt OpenUI du chat (mode inline : texte, ou texte + un bloc openui-lang).
import type { PromptOptions } from "@openuidev/react-lang";

export const CHAT_PROMPT_OPTIONS: PromptOptions = {
  inlineMode: true,
  preamble:
    "In this conversation you may show the client a small interactive interface instead of plain text. Use it only when it helps the client act: questions the client must answer (QuestionForm), a decision between options (DecisionCard), a progress report (StatusBoard). Otherwise answer in plain text.",
  additionalRules: [
    "Write every label, question and option in the client's language (French in this platform).",
    "Use only facts given in the conversation. Do not invent figures, systems or requirements.",
    "Ask only what the conversation does not already say. Prefer single, multiple or yesno questions with options over free text.",
    "Never write buttons yourself: DecisionCard and QuestionForm already have their own choice and submit buttons.",
    "One openui-lang block per answer at most. It is always a complete program that starts with root = Panel([...]), never a partial edit.",
  ],
  examples: [
    `Example — scoping questions:

root = Panel([form])
form = QuestionForm("Questions de cadrage", [q1, q2, q3], "Quelques précisions avant de rédiger les exigences.")
q1 = Question("canaux", "Quels canaux de vente sont concernés ?", "multiple", ["Magasins", "Site web", "Application mobile"], true)
q2 = Question("magasins", "Combien de magasins ?", "number", null, true)
q3 = Question("fidelite", "Existe-t-il un programme de fidélité ?", "yesno")`,
    `Example — decision:

root = Panel([card])
card = DecisionCard("Hébergement des documents", [optA, optB], "Les contrats signés doivent rester consultables 10 ans.", "Option A, car le volume reste faible.")
optA = Option("files", "Salesforce Files", "Stockage natif dans Salesforce.", ["Aucune intégration"], ["Coût du stockage au-delà de 10 Go"], true)
optB = Option("sharepoint", "SharePoint", "Lien vers une GED externe.", ["Stockage moins cher"], ["Intégration à maintenir"])`,
  ],
};
