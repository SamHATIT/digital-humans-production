/**
 * Catalogue OpenUI de Digital·Humans (lot B UI adaptative) : les composants que
 * Sophie et Marcus peuvent afficher dans le chat d'exécution.
 *
 * - DecisionCard / Option : un arbitrage ; « Choisir » renvoie la décision à l'agent.
 * - QuestionForm / Question : des questions ; l'envoi renvoie des réponses structurées.
 * - StatusBoard / Indicator / Step / Alert : un point d'étape, en lecture seule.
 * - Panel : racine qui empile les blocs.
 *
 * Les boutons sont portés par les composants eux-mêmes (le modèle n'en écrit pas) :
 * l'événement émis a toujours la même forme, contrôlée côté serveur
 * (`context.kind` ∈ {decision, answers}).
 */
import './sansDevtools';
import { createLibrary, defineComponent } from '@openuidev/react-lang';
import { z } from 'zod/v4';
import { CarteDecision, FormulaireQuestions, TableauEtat } from './composants';
import { AlertSchema, DESCRIPTIONS, IndicatorSchema, OptionSchema, QuestionSchema, StepSchema } from './schemas';

// Sous-composants : rendus par leur parent, jamais seuls.
const Option = defineComponent({ name: 'Option', props: OptionSchema, description: DESCRIPTIONS.Option, component: () => null });
const Question = defineComponent({ name: 'Question', props: QuestionSchema, description: DESCRIPTIONS.Question, component: () => null });
const Indicator = defineComponent({ name: 'Indicator', props: IndicatorSchema, description: DESCRIPTIONS.Indicator, component: () => null });
const Step = defineComponent({ name: 'Step', props: StepSchema, description: DESCRIPTIONS.Step, component: () => null });
const Alert = defineComponent({ name: 'Alert', props: AlertSchema, description: DESCRIPTIONS.Alert, component: () => null });

const DecisionCard = defineComponent({
  name: 'DecisionCard',
  props: z.object({ title: z.string(), options: z.array(Option.ref), context: z.string().optional(), recommendation: z.string().optional() }),
  description: DESCRIPTIONS.DecisionCard,
  component: CarteDecision,
});

const QuestionForm = defineComponent({
  name: 'QuestionForm',
  props: z.object({ title: z.string(), questions: z.array(Question.ref), intro: z.string().optional(), submitLabel: z.string().optional() }),
  description: DESCRIPTIONS.QuestionForm,
  component: FormulaireQuestions,
});

const StatusBoard = defineComponent({
  name: 'StatusBoard',
  props: z.object({
    title: z.string(),
    indicators: z.array(Indicator.ref).optional(),
    steps: z.array(Step.ref).optional(),
    alerts: z.array(Alert.ref).optional(),
    summary: z.string().optional(),
  }),
  description: DESCRIPTIONS.StatusBoard,
  component: TableauEtat,
});

const Panel = defineComponent({
  name: 'Panel',
  props: z.object({ children: z.array(z.union([DecisionCard.ref, QuestionForm.ref, StatusBoard.ref])) }),
  description: DESCRIPTIONS.Panel,
  component: ({ props, renderNode }) => <div className="flex flex-col gap-2">{renderNode(props.children)}</div>,
});

export const dhLibrary = createLibrary({
  id: 'digital-humans',
  root: 'Panel',
  components: [Panel, DecisionCard, Option, QuestionForm, Question, StatusBoard, Indicator, Step, Alert],
});
