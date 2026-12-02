// Validateur OpenUI du chat (lot B UI adaptative), appelé par backend/app/services/openui_chat.py.
// Entrée (stdin) : {"text": "<réponse du modèle>"} ; argument 1 : chemin du LibrarySpec
// (backend/app/prompts/openui/dh_chat_prompt.spec.json). Sortie (stdout) :
// {format: "text"|"openui", program, prose, valid, errors[]}.
// Analyseur officiel @openuidev/lang-core ; aucun appel réseau (la télémétrie d'exécution est
// opt-in et l'appelant pose DO_NOT_TRACK=1 et OPENUI_TELEMETRY_DISABLED=1).
import { readFileSync } from "node:fs";
import { createParser } from "@openuidev/lang-core";

const FENCE = /```(?:openui-lang|openui)[^\n]*\n([\s\S]*?)(?:```|$)/g;

export function analyser(text, spec) {
  const blocks = [...text.matchAll(FENCE)].map((m) => m[1].trim());
  const prose = text.replace(FENCE, "").trim();
  if (blocks.length === 0) {
    // Un programme écrit hors bloc est une erreur de format, pas du texte.
    if (/^\s*root\s*=\s*[A-Z]/m.test(text)) {
      return { format: "openui", program: text.trim(), prose: "", valid: false,
        errors: [{ code: "unfenced-program", message: "The openui-lang program must be inside a ```openui-lang fence." }] };
    }
    return { format: "text", program: null, prose: text.trim(), valid: true, errors: [] };
  }
  const errors = [];
  if (blocks.length > 1) errors.push({ code: "several-blocks", message: `Found ${blocks.length} openui-lang blocks; write exactly one.` });
  const program = blocks[blocks.length - 1];
  const r = createParser(spec.schema, spec.root).parse(program);
  for (const e of r.meta.errors) {
    if (e.severity === "warning") continue;
    errors.push({ code: e.code, statementId: e.statementId, component: e.component, path: e.path, message: e.message });
  }
  const kids = r.root?.props?.children;
  if (r.root && Array.isArray(kids) && kids.filter(Boolean).length === 0) errors.push({ code: "empty-root", message: "root = Panel([...]) renders nothing: give it at least one DecisionCard, QuestionForm or StatusBoard." });
  if (!r.root) errors.push({ code: "no-root", message: "No usable root: the program must start with root = Panel([...])." });
  if (r.meta.incomplete) errors.push({ code: "incomplete", message: "The program is truncated (unclosed string or bracket)." });
  for (const u of r.meta.unresolved) errors.push({ code: "unresolved", statementId: u, message: `Reference "${u}" is used but never defined.` });
  return { format: "openui", program, prose, valid: errors.length === 0, errors,
    stats: { statements: r.meta.statementCount, orphaned: r.meta.orphaned } };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const spec = JSON.parse(readFileSync(process.argv[2], "utf8"));
  const input = JSON.parse(readFileSync(0, "utf8"));
  process.stdout.write(JSON.stringify(analyser(input.text ?? "", spec)));
}
