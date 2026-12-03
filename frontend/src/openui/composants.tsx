// Rendus React des composants OpenUI de Digital·Humans (lot B UI adaptative).
// Déclarés comme composants OpenUI dans library.tsx.
import './sansDevtools';
import { useContext, useState } from 'react';
import { useIsStreaming, useTriggerAction } from '@openuidev/react-lang';
import type { z } from 'zod/v4';
import { EtatInterfaceContext } from './etat';
import { useLang } from '../contexts/LangContext';
import { lireContexte, type ContexteAction } from './resume';
import type { AlertSchema, IndicatorSchema, OptionSchema, QuestionSchema, StepSchema } from './schemas';

type Noeud = { props?: Record<string, unknown> } | null | undefined;
/** Les sous-composants arrivent comme nœuds ; on lit leurs props, en écartant les nœuds rejetés. */
function propsDe<T>(noeuds: unknown): T[] {
  if (!Array.isArray(noeuds)) return [];
  return (noeuds as Noeud[])
    .filter((n): n is { props: Record<string, unknown> } => !!n && !!n.props)
    .map((n) => n.props as T);
}

const CADRE = 'border border-bone/15 bg-ink px-3 py-3';
const TITRE = 'font-serif italic text-[15px] text-bone';
const PETIT = 'font-mono text-[10px] tracking-eyebrow uppercase text-bone-4';
/** Lot B2 (F3) : en lecture seule, l'option retenue doit se voir (une case désactivée
 *  cochée est grise sur gris dans le thème sombre — constaté au passage réel du 03/12). */
const classeOption = (coche: boolean, lectureSeule: boolean) =>
  `flex items-center gap-2 text-[12px] accent-brass ${coche && lectureSeule ? 'text-brass font-semibold' : 'text-bone-2'}`;
const marqueRetenue = (coche: boolean, lectureSeule: boolean) =>
  coche && lectureSeule ? <span data-testid="openui-reponse-retenue">✓ </span> : null;

const BOUTON =
  'px-3 py-1.5 bg-brass text-ink font-mono text-[11px] uppercase tracking-eyebrow hover:bg-brass-2 disabled:opacity-30 disabled:cursor-not-allowed transition-colors';

function DejaRepondu({ texte }: { texte: string }) {
  return (
    <p className="mt-2 font-mono text-[11px] text-sage" data-testid="openui-deja-repondu">
      ✓ {texte}
    </p>
  );
}

type OptionProps = z.infer<typeof OptionSchema>;
type QuestionProps = z.infer<typeof QuestionSchema>;

export function CarteDecision({ props }: { props: { title: string; options: unknown; context?: string; recommendation?: string } }) {
  const declencher = useTriggerAction();
  const enCours = useIsStreaming();
  const { verrouille, reponse, contexte } = useContext(EtatInterfaceContext);
  const { t } = useLang();
  const [choisi, setChoisi] = useState<string | null>(null);
  const options = propsDe<OptionProps>(props.options);
  const inactif = enCours || verrouille || choisi !== null;
  // Lot B2 (F3) : après rechargement, l'option retenue est relue du contexte stocké.
  const ctx = lireContexte(contexte);
  const retenue = reponse && ctx?.kind === 'decision' ? ctx.option_id : null;
  return (
    <div className={CADRE} data-testid="openui-decision-card">
      <p className={PETIT}>{t('Decision', 'Arbitrage')}</p>
      <p className={TITRE}>{props.title}</p>
      {props.context && <p className="mt-1 text-[13px] text-bone-2 leading-relaxed">{props.context}</p>}
      <div className="mt-3 flex flex-col gap-2">
        {options.map((o, i) => (
          <div
            key={`${i}-${o.id}`}
            className={`border px-3 py-2 ${
              retenue === o.id ? 'border-brass bg-brass/10' : o.recommended ? 'border-sage/50 bg-sage/5' : 'border-bone/10'
            }`}
            data-testid={retenue === o.id ? 'openui-option-retenue' : undefined}
          >
            <p className="text-[13px] text-bone font-semibold">
              {o.label}
              {o.recommended && (
                <span className="ml-2 font-mono text-[9px] uppercase text-sage">{t('recommended', 'recommandé')}</span>
              )}
              {retenue === o.id && (
                <span className="ml-2 font-mono text-[9px] uppercase text-brass">✓ {t('chosen', 'retenu')}</span>
              )}
            </p>
            <p className="text-[12px] text-bone-2">{o.description}</p>
            {o.pros.length > 0 && (
              <ul className="mt-1 text-[12px] text-bone-2 list-none">
                {o.pros.map((p, k) => <li key={k}><span className="text-sage">+</span> {p}</li>)}
              </ul>
            )}
            {o.cons.length > 0 && (
              <ul className="mt-1 text-[12px] text-bone-2 list-none">
                {o.cons.map((p, k) => <li key={k}><span className="text-terra">−</span> {p}</li>)}
              </ul>
            )}
            {!reponse && (
              <button
                type="button"
                className={`${BOUTON} mt-2`}
                disabled={inactif}
                data-testid={`openui-choisir-${o.id}`}
                onClick={() => {
                  setChoisi(o.id);
                  void declencher(t(`Choice: ${o.label}`, `Choix : ${o.label}`), undefined, {
                    type: 'continue_conversation',
                    params: { context: { kind: 'decision', decision: props.title, option_id: o.id, option_label: o.label } },
                  });
                }}
              >
                {choisi === o.id ? t('Chosen', 'Choisi') : t('Choose', 'Choisir')}
              </button>
            )}
          </div>
        ))}
      </div>
      {props.recommendation && (
        <p className="mt-2 text-[12px] text-bone-2"><span className="text-brass">{t('Recommendation:', 'Recommandation :')}</span> {props.recommendation}</p>
      )}
      {reponse && <DejaRepondu texte={reponse} />}
    </div>
  );
}

type Valeur = string | number | boolean | string[] | undefined;

/** Réponses stockées rangées par position ; une réponse se rattache à sa question par
 *  position si l'identifiant concorde, sinon par identifiant (lot B2, F3). */
function valeursRepondues(brut: unknown, questions: QuestionProps[]): Record<number, Valeur> {
  const ctx: ContexteAction | null = lireContexte(brut);
  if (!ctx || ctx.kind !== 'answers' || !Array.isArray(ctx.answers)) return {};
  const reponses = ctx.answers;
  const sortie: Record<number, Valeur> = {};
  questions.forEach((q, i) => {
    const r = reponses[i]?.id === q.id ? reponses[i] : reponses.find((x) => x.id === q.id);
    const v = r?.value;
    if (v === null || v === undefined) return;
    if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') sortie[i] = v;
    else if (Array.isArray(v)) sortie[i] = v.map(String);
  });
  return sortie;
}

export function FormulaireQuestions({ props }: { props: { title: string; questions: unknown; intro?: string; submitLabel?: string } }) {
  const declencher = useTriggerAction();
  const enCours = useIsStreaming();
  const { verrouille, reponse, contexte } = useContext(EtatInterfaceContext);
  const { t } = useLang();
  const questions = propsDe<QuestionProps>(props.questions);
  // Valeurs rangées par position : deux questions de même id (vu en B0) ne partagent pas leur réponse.
  // Lot B2 (F3) : une interface déjà répondue part des réponses stockées (lecture seule).
  const [valeurs, setValeurs] = useState<Record<number, Valeur>>(() => valeursRepondues(reponse ? contexte : null, questions));
  const [envoye, setEnvoye] = useState(false);
  const poser = (i: number, v: Valeur) => setValeurs((s) => ({ ...s, [i]: v }));
  const vide = (v: Valeur) => v === undefined || v === '' || (Array.isArray(v) && v.length === 0);
  const manquantes = questions.filter((q, i) => q.required && vide(valeurs[i]));
  const inactif = enCours || verrouille || envoye;
  const champ = 'bg-ink-2 border border-bone/15 px-2 py-1 text-[13px] text-bone focus:border-brass focus:outline-none';
  return (
    <div className={CADRE} data-testid="openui-question-form">
      <p className={PETIT}>{t('Questions', 'Questions')}</p>
      <p className={TITRE}>{props.title}</p>
      {props.intro && <p className="mt-1 text-[13px] text-bone-2">{props.intro}</p>}
      <div className="mt-3 flex flex-col gap-3">
        {questions.map((q, i) => (
          <fieldset key={i} disabled={inactif || !!reponse} className="flex flex-col gap-1">
            <legend className="text-[13px] text-bone">
              {q.label}
              {q.required && <span className="text-brass"> *</span>}
            </legend>
            {q.help && <p className="text-[11px] text-bone-4">{q.help}</p>}
            {(q.kind === 'single' || q.kind === 'multiple') &&
              (q.options ?? []).map((o) => {
                const multiple = q.kind === 'multiple';
                const courant = valeurs[i];
                const coche = multiple ? Array.isArray(courant) && courant.includes(o) : courant === o;
                return (
                  <label key={o} className={classeOption(coche, !!reponse)}>
                    <input
                      type={multiple ? 'checkbox' : 'radio'}
                      name={`q-${i}`}
                      checked={coche}
                      onChange={(e) => {
                        if (!multiple) return poser(i, o);
                        const liste = Array.isArray(courant) ? courant : [];
                        poser(i, e.target.checked ? [...liste, o] : liste.filter((x) => x !== o));
                      }}
                    />
                    {marqueRetenue(coche, !!reponse)}
                    {o}
                  </label>
                );
              })}
            {q.kind === 'yesno' && (
              <div className="flex gap-4">
                {([true, false] as const).map((o) => (
                  <label key={String(o)} className={classeOption(valeurs[i] === o, !!reponse)}>
                    <input type="radio" name={`q-${i}`} checked={valeurs[i] === o} onChange={() => poser(i, o)} />
                    {marqueRetenue(valeurs[i] === o, !!reponse)}
                    {o ? t('Yes', 'Oui') : t('No', 'Non')}
                  </label>
                ))}
              </div>
            )}
            {q.kind === 'number' && (
              <input
                type="number"
                className={`${champ} w-32`}
                value={typeof valeurs[i] === 'number' ? String(valeurs[i]) : ''}
                onChange={(e) => poser(i, e.target.value === '' ? undefined : Number(e.target.value))}
              />
            )}
            {q.kind === 'text' && (
              <textarea rows={2} className={champ} value={typeof valeurs[i] === 'string' ? (valeurs[i] as string) : ''} onChange={(e) => poser(i, e.target.value)} />
            )}
          </fieldset>
        ))}
      </div>
      {reponse ? (
        <DejaRepondu texte={reponse} />
      ) : (
        <div className="mt-3 flex items-center gap-3">
          <button
            type="button"
            className={BOUTON}
            disabled={inactif || manquantes.length > 0}
            data-testid="openui-envoyer"
            onClick={() => {
              setEnvoye(true);
              const answers = questions.map((q, i) => ({ id: q.id, label: q.label, value: valeurs[i] ?? null }));
              void declencher(props.submitLabel || t('Answers sent', 'Réponses envoyées'), undefined, {
                type: 'continue_conversation',
                params: { context: { kind: 'answers', form: props.title, answers } },
              });
            }}
          >
            {props.submitLabel || t('Send', 'Envoyer')}
          </button>
          {manquantes.length > 0 && !inactif && (
            <span className="font-mono text-[10px] text-bone-4">
              {t(`${manquantes.length} required answer(s) missing`, `${manquantes.length} réponse(s) obligatoire(s) manquante(s)`)}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

const COULEUR_STATUT: Record<string, string> = { ok: 'text-sage', warning: 'text-warning', critical: 'text-error' };
const LIBELLE_ETAPE: Record<string, [string, string]> = {
  done: ['done', 'fait'],
  in_progress: ['in progress', 'en cours'],
  todo: ['to do', 'à venir'],
  blocked: ['blocked', 'bloqué'],
};
const COULEUR_ETAPE: Record<string, string> = { done: 'text-sage', in_progress: 'text-brass', todo: 'text-bone-4', blocked: 'text-error' };

export function TableauEtat({ props }: { props: { title: string; indicators?: unknown; steps?: unknown; alerts?: unknown; summary?: string } }) {
  const indicateurs = propsDe<z.infer<typeof IndicatorSchema>>(props.indicators);
  const etapes = propsDe<z.infer<typeof StepSchema>>(props.steps);
  const alertes = propsDe<z.infer<typeof AlertSchema>>(props.alerts);
  const { t } = useLang();
  return (
    <div className={CADRE} data-testid="openui-status-board">
      <p className={PETIT}>{t('Status update', "Point d'étape")}</p>
      <p className={TITRE}>{props.title}</p>
      {props.summary && <p className="mt-1 text-[13px] text-bone-2">{props.summary}</p>}
      {indicateurs.length > 0 && (
        <div className="mt-3 grid grid-cols-2 gap-2">
          {indicateurs.map((x, i) => (
            <div key={i} className="border border-bone/10 px-2 py-1">
              <p className={PETIT}>{x.label}</p>
              <p className={`font-serif text-[18px] ${x.status ? COULEUR_STATUT[x.status] : 'text-bone'}`}>
                {String(x.value)}
                {x.unit && <span className="ml-1 text-[11px] text-bone-3">{x.unit}</span>}
              </p>
            </div>
          ))}
        </div>
      )}
      {etapes.length > 0 && (
        <ol className="mt-3 flex flex-col gap-1">
          {etapes.map((e, i) => (
            <li key={i} className="text-[12px] text-bone-2">
              <span className={`font-mono text-[10px] uppercase ${COULEUR_ETAPE[e.status]}`}>{LIBELLE_ETAPE[e.status] ? t(...LIBELLE_ETAPE[e.status]) : e.status}</span>{' '}
              {e.label}
              {e.detail && <span className="text-bone-4"> — {e.detail}</span>}
            </li>
          ))}
        </ol>
      )}
      {alertes.map((a, i) => (
        <p
          key={i}
          className={`mt-2 border-l-2 pl-2 text-[12px] ${a.level === 'critical' ? 'border-error text-error' : a.level === 'warning' ? 'border-warning text-warning' : 'border-indigo text-bone-2'}`}
        >
          {a.message}
        </p>
      ))}
    </div>
  );
}

