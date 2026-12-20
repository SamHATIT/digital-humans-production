/**
 * Mission UI-S, S3 — zone de saisie toujours disponible : mention @ de
 * n'importe lequel des onze agents, jointure d'un livrable de l'exécution
 * (passé au serveur en `deliverable_id`, que la route du chat injecte dans le
 * prompt) ou d'un fichier (téléversé dans les documents du projet). L'agent en
 * cours répond sans interrompre son travail : la réponse est un appel distinct.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUp, Paperclip, X } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { documents } from '../services/api';
import { STUDIO_ENSEMBLE, getAgentById } from '../lib/agents';
import { analyserMention, destinataire, destinataireUnique, suggestionsMention } from './logique/mentions';
import AiMistakeNotice from '../components/AiMistakeNotice';
import { libelleLivrable } from './logique/activite';
import type { LivrableBref } from './logique/fil';
import { teinte, useStudioCtx } from './commun';

export default function ZoneSaisie({ brouillon, setBrouillon, livrables, enDirect, compacte = false, agentParDefaut }: {
  brouillon: string;
  setBrouillon: (s: string) => void;
  livrables: LivrableBref[];
  enDirect: boolean;
  compacte?: boolean;
  /** Destinataire sans mention (salle, atelier) ; sinon l'agent en cours. */
  agentParDefaut?: string | null;
}) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const [joint, setJoint] = useState<LivrableBref | null>(null);
  const [fichier, setFichier] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const defaut = agentParDefaut ?? ctx.agentEnCours;
  const cible = destinataire(brouillon, defaut);
  const mention = analyserMention(brouillon);
  const nomCible = getAgentById(cible)?.name[lang] ?? cible;
  // Mention IA (charte §2) : prénom affiché du destinataire unique ; sinon formulation collective.
  const unique = destinataireUnique(brouillon, defaut);
  const prenomMention = unique ? getAgentById(unique)?.name[lang] ?? null : null;
  const fragment = /(^|\s)@([\p{L}]*)$/u.exec(brouillon)?.[2];
  const suggestions = useMemo(() => (fragment !== undefined ? suggestionsMention(fragment) : []), [fragment]);

  useEffect(() => { if (brouillon) ref.current?.focus(); }, [brouillon]);

  const envoyer = async () => {
    const texte = brouillon.trim();
    if (!texte || ctx.envoiEnCours) return;
    if (mention.inconnue) {
      setErreur(t(`No agent is called @${mention.inconnue}.`, `Aucun agent ne s’appelle @${mention.inconnue}.`));
      return;
    }
    setErreur(null);
    const corps = (mention.agent ? mention.texte : texte) + (fichier ? `\n\n[${t('Attached document', 'Document joint')} : ${fichier}]` : '');
    setBrouillon('');
    const j = joint;
    setJoint(null);
    setFichier(null);
    await ctx.envoyer(corps, cible, j ? { livrableId: j.id } : undefined);
  };

  const televerser = async (f: File) => {
    if (!ctx.projectId) return;
    setErreur(null);
    try {
      await documents.upload(ctx.projectId, f);
      setFichier(f.name);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    }
  };

  const inserer = (prenom: string) => {
    const base = fragment !== undefined ? brouillon.replace(/@[\p{L}]*$/u, '') : brouillon ? `${brouillon} ` : '';
    setBrouillon(`${base}@${prenom} `);
    ref.current?.focus();
  };

  return (
    <div className="flex flex-col gap-2">
      {!compacte && (
        <div className="flex gap-1.5 overflow-x-auto [scrollbar-width:none]" aria-label={t('Mention an agent', 'Mentionner un agent')}>
          {STUDIO_ENSEMBLE.map((a) => (
            <button key={a.id} type="button" onClick={() => inserer(a.name.fr)}
              className={`shrink-0 h-7 px-2.5 rounded-full border border-[#2A2A2F] bg-[#121214] text-[12px] hover:border-bone-4 ${teinte(a.id).texte}`}>
              @{a.name[lang]}
            </button>
          ))}
        </div>
      )}
      <label htmlFor="studio-message" className="text-[12px] text-bone-3">
        {enDirect && ctx.agentEnCours && cible === ctx.agentEnCours
          ? t(`${nomCible} keeps working while you write.`, `${nomCible} continue de travailler pendant que vous écrivez.`)
          : t(`Your message goes to ${nomCible}.`, `Votre message ira à ${nomCible}.`)}
      </label>
      <div className="relative">
        {suggestions.length > 0 && (
          <div role="listbox" className="absolute bottom-full mb-2 left-0 w-64 max-h-64 overflow-y-auto rounded-xl border border-[#33333A] bg-ink-2 shadow-xl z-20">
            {suggestions.map((a) => (
              <button key={a.id} type="button" role="option" aria-selected={false} onClick={() => inserer(a.name.fr)}
                className="w-full text-left px-3 py-2 hover:bg-ink-3 flex items-baseline gap-2">
                <span className={`font-serif italic text-[16px] ${teinte(a.id).texte}`}>{a.name[lang]}</span>
                <span className="text-[12px] text-bone-4 truncate">{t(a.role.en.split(' · ')[0], a.role.fr.split(' · ')[0])}</span>
              </button>
            ))}
          </div>
        )}
        <div className="flex gap-2.5 items-end border border-[#3A3A40] rounded-[18px] bg-[#141416] p-2.5 pl-4 focus-within:border-bone-4">
          <div className="flex-1 min-w-0 flex flex-col gap-1.5">
            {(joint || fichier) && (
              <div className="flex gap-1.5 flex-wrap">
                {joint && (
                  <span className="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg bg-[#2B2419] text-brass text-[12px]">
                    {libelleLivrable(joint.type, lang)}
                    <button type="button" aria-label={t('Remove', 'Retirer')} onClick={() => setJoint(null)}><X className="w-3 h-3" /></button>
                  </span>
                )}
                {fichier && (
                  <span className="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg bg-[#2B2419] text-brass text-[12px]">
                    {fichier}
                    <button type="button" aria-label={t('Remove', 'Retirer')} onClick={() => setFichier(null)}><X className="w-3 h-3" /></button>
                  </span>
                )}
              </div>
            )}
            <textarea id="studio-message" ref={ref} rows={compacte ? 2 : 2} value={brouillon}
              onChange={(e) => setBrouillon(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void envoyer(); }
              }}
              placeholder={t(`Write to ${nomCible}, attach a document, or @ an agent…`, `Écrire à ${nomCible}, joindre un document, ou @ un agent…`)}
              className="w-full resize-none bg-transparent border-0 outline-none text-bone leading-normal placeholder:text-bone-4" />
          </div>
          <div className="relative">
            <button type="button" aria-label={t('Attach', 'Joindre')} onClick={() => setMenu((v) => !v)}
              className="w-[38px] h-[38px] rounded-[10px] border border-[#33333A] text-bone-3 hover:text-bone flex items-center justify-center">
              <Paperclip className="w-4 h-4" />
            </button>
            {menu && (
              <div className="absolute bottom-full right-0 mb-2 w-72 max-h-72 overflow-y-auto rounded-xl border border-[#33333A] bg-ink-2 shadow-xl z-20 py-1">
                <p className="px-3 py-1.5 font-mono text-[10px] tracking-[0.08em] uppercase text-bone-4">{t('A deliverable of this run', 'Un livrable de cette exécution')}</p>
                {livrables.filter((l) => !l.type.includes('_patch_')).map((l) => (
                  <button key={l.id} type="button" onClick={() => { setJoint(l); setMenu(false); ref.current?.focus(); }}
                    className="w-full text-left px-3 py-1.5 text-[13px] hover:bg-ink-3">{libelleLivrable(l.type, lang)}</button>
                ))}
                <p className="px-3 pt-2 pb-1.5 font-mono text-[10px] tracking-[0.08em] uppercase text-bone-4 border-t border-[#26262A] mt-1">{t('A file', 'Un fichier')}</p>
                <button type="button" disabled={!ctx.projectId} onClick={() => { setMenu(false); fileRef.current?.click(); }}
                  className="w-full text-left px-3 py-1.5 text-[13px] hover:bg-ink-3 disabled:opacity-40">{t('Upload to the project…', 'Téléverser dans le projet…')}</button>
              </div>
            )}
            <input ref={fileRef} type="file" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) void televerser(f); e.target.value = ''; }} />
          </div>
          <button type="button" aria-label={t('Send', 'Envoyer')} onClick={() => void envoyer()} disabled={!brouillon.trim() || ctx.envoiEnCours}
            className="w-[38px] h-[38px] rounded-[10px] bg-brass text-ink flex items-center justify-center disabled:opacity-40">
            <ArrowUp className="w-4 h-4" />
          </button>
        </div>
      </div>
      <AiMistakeNotice prenom={prenomMention} />
      {erreur && <p className="m-0 text-[12px] text-error" role="alert">{erreur}</p>}
    </div>
  );
}
