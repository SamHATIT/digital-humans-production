// Schémas Zod du catalogue OpenUI de Digital·Humans (lot B UI adaptative).
// Ils engendrent le prompt versionné backend/app/prompts/openui/ (voir LISEZMOI.md).
// Compatibilité (spec OpenUI, prompt.md §3.2) : ne jamais réordonner ni retirer un champ,
// n'ajouter qu'en fin et optionnel ; sinon les programmes de l'historique ne se relisent plus.
import { z } from "zod/v4";

export const OptionSchema = z.object({
  id: z.string().describe("Short stable identifier, e.g. \"virtual\""),
  label: z.string(),
  description: z.string(),
  pros: z.array(z.string()),
  cons: z.array(z.string()),
  recommended: z.boolean().optional(),
});

export const QuestionSchema = z.object({
  id: z.string().describe("Short stable identifier, e.g. \"channels\""),
  label: z.string(),
  kind: z.enum(["single", "multiple", "yesno", "number", "text"]),
  options: z.array(z.string()).optional(),
  required: z.boolean().optional(),
  help: z.string().optional(),
});

export const IndicatorSchema = z.object({
  label: z.string(),
  value: z.union([z.string(), z.number()]),
  unit: z.string().optional(),
  status: z.enum(["ok", "warning", "critical"]).optional(),
});

export const StepSchema = z.object({
  label: z.string(),
  status: z.enum(["done", "in_progress", "todo", "blocked"]),
  detail: z.string().optional(),
});

export const AlertSchema = z.object({
  level: z.enum(["info", "warning", "critical"]),
  message: z.string(),
});

export const DESCRIPTIONS = {
  Panel: "Root container. Stacks the blocks vertically. Always use it as root.",
  DecisionCard:
    "An architecture or product decision the client must make. Compare 2 to 4 options; the client clicks one option to choose it, and the choice is sent back to you.",
  Option:
    "One option of a DecisionCard: what it is, its advantages (pros) and drawbacks (cons). Set recommended=true on at most one option.",
  QuestionForm:
    "Questions the client must answer. The client fills them in and submits; the structured answers are sent back to you.",
  Question:
    "One question. kind: single = one choice among options; multiple = several choices among options; yesno = yes or no; number = a number; text = free text. options is required for single and multiple.",
  StatusBoard: "A progress report: key indicators, steps with their status, and alerts.",
  Indicator: "A key figure. status colours it: ok, warning, critical.",
  Step: "A step of the project with its status.",
  Alert: "Something the client must know: info, warning or critical.",
} as const;
