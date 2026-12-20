/**
 * Mission UI-S, S5 — l'atelier (maquette Atelier) : la conversation à gauche,
 * le gros livrable ouvert à droite comme espace de travail — tableau filtrable
 * des cas d'usage, des exigences, des décisions de la conception.
 *
 * Mission plateforme Fontanel (§4) : sur la conception, porte d'architecture
 * ouverte, les gestes (valider, annoter, demander une reprise) sont des
 * annotations rangées côté serveur et portées par la décision de la porte
 * (`logique/atelier.ts`, mode `decision`). Ailleurs, l'atelier dit que le geste
 * est une remarque au chat, pas une décision enregistrée (mode `remarque`).
 *
 * Mission porte des cas d'usage (20/12/2026, §0.6) : sur les cas d'usage, porte des cas d'usage
 * ouverte, l'atelier passe en mode `decision` : Retirer (immédiat, gratuit), Fusionner avec…
 * (sélection, Olivia rédige, accepter/refuser), Commenter, Rétablir ; en tête, le coût estimé de la
 * suite et « Valider les cas d'usage » (`PorteCasUsage`). Les lignes viennent de la revue servie
 * (statut retenu / retiré / fusionné) ; hors porte, seuls les cas retenus sont montrés.
 */
import { useMemo, useState } from 'react';
import { X } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { getAgentById } from '../lib/agents';
import { useLivrable, useRevueAtelier, useRevueCas } from './donnees';
import { TEXTES_PORTE, type StatutCas } from './logique/revueCas';
import PorteCasUsage from './PorteCasUsage';
import { ecranDecisions, ecranExigences } from './logique/ecrans';
import { TEXTES_ATELIER, corpsGeste, decisionsSansGeste, etatsRevue, modeAtelier, phraseRemarque, type EtatLigne, type Geste } from './logique/atelier';
import type { DocumentAtelier } from './logique/mode';
import { Bouton } from './ui';
import { libelleCategorie, useStudioCtx, useUcs } from './commun';

interface Ligne { id: string; titre: string; colonne: string; categorie: string; recherche: string; statut?: StatutCas; fusion?: string | null; commentaires?: number }

const AGENT_DOC: Record<DocumentAtelier, string> = { cas: 'ba', exigences: 'pm', conception: 'architect' };

const ETAT_UI: Record<EtatLigne | 'a_revoir', { fr: string; en: string; c: string }> = {
  valide: { fr: '✓ validé', en: '✓ validated', c: 'text-[#9CC294]' },
  annote: { fr: '● annoté', en: '● annotated', c: 'text-brass' },
  reprise: { fr: 'reprise demandée', en: 'rework asked', c: 'text-[#D9B8D3]' },
  a_revoir: { fr: 'à revoir', en: 'to review', c: 'text-bone-3' },
};

export default function Atelier({ document, ids, onDocument, onFermer, conversation }: {
  document: DocumentAtelier;
  ids: Record<string, number | null>;
  onDocument: (d: DocumentAtelier) => void;
  onFermer: () => void;
  conversation: React.ReactNode;
}) {
  const { t, lang } = useLang();
  const ctx = useStudioCtx();
  const [filtre, setFiltre] = useState('');
  const [categorie, setCategorie] = useState<string | null>(null);
  const [choisie, setChoisie] = useState<string | null>(null);
  const { ucs } = useUcs(ctx.executionId);
  const br = useLivrable(ids.br);
  const conception = useLivrable(ids.conception);
  const exig = useMemo(() => ecranExigences(br.data), [br.data]);
  const decisions = useMemo(() => ecranDecisions(conception.data).decisions, [conception.data]);
  const agent = AGENT_DOC[document];
  const revue = useRevueAtelier(ctx.executionId, document === 'conception');
  const revueCas = useRevueCas(ctx.executionId, document === 'cas', ctx.statut);
  const rc = revueCas.revue;
  const mode = modeAtelier(document, { architecture: !!revue.revue?.porte_ouverte, casUsage: !!rc?.porte_ouverte });
  const decisionCas = mode === 'decision' && document === 'cas';
  const [selection, setSelection] = useState<string[] | null>(null);
  const [consigne, setConsigne] = useState('');
  const [commentaire, setCommentaire] = useState<{ id: string; texte: string } | null>(null);
  const etats = useMemo(() => (mode === 'decision' ? etatsRevue(revue.revue?.annotations) : new Map<string, EtatLigne>()),
    [mode, revue.revue]);
  const [saisie, setSaisie] = useState<{ geste: Geste; id: string; texte: string } | null>(null);
  const [erreurGeste, setErreurGeste] = useState<string | null>(null);

  const catDeBr = useMemo(() => new Map(exig.exigences.map((e) => [e.id, e.categorie])), [exig]);
  const lignes: Ligne[] = useMemo(() => {
    if (document === 'cas' && rc?.revue_ouverte) {
      // Revue des cas d'usage : la liste servie (statuts, cas fusionnés) ; hors porte, les retenus.
      const lus = new Map((ucs || []).map((u) => [u.id, u]));
      return rc.cas.filter((c) => rc.porte_ouverte || c.statut === 'retenu').map((c) => {
        const u = lus.get(c.id);
        return { id: c.id, titre: c.titre, colonne: c.acteur || u?.acteur || '', categorie: catDeBr.get(c.br || '') || '',
          recherche: `${c.id} ${c.brs.join(' ')} ${c.titre} ${c.acteur || ''} ${(u?.objets || []).join(' ')}`,
          statut: c.statut, fusion: c.fusion, commentaires: c.commentaires.length };
      });
    }
    if (document === 'cas') {
      return (ucs || []).map((u) => ({ id: u.id, titre: u.titre, colonne: u.acteur, categorie: catDeBr.get(u.br) || '',
        recherche: `${u.id} ${u.br} ${u.titre} ${u.acteur} ${u.objets.join(' ')}` }));
    }
    if (document === 'exigences') {
      return exig.exigences.map((e) => ({ id: e.id, titre: e.titre, colonne: e.priorite, categorie: e.categorie,
        recherche: `${e.id} ${e.titre} ${e.description} ${e.categorie}` }));
    }
    return decisions.map((d) => ({ id: d.id, titre: d.sujet, colonne: '', categorie: '', recherche: `${d.id} ${d.sujet} ${d.decision}` }));
  }, [document, ucs, exig, decisions, catDeBr, rc]);

  const categories = useMemo(() => {
    const n = new Map<string, number>();
    for (const l of lignes) if (l.categorie) n.set(l.categorie, (n.get(l.categorie) || 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  }, [lignes]);
  const plat = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const visibles = lignes.filter((l) => (!categorie || l.categorie === categorie)
    && plat(filtre).split(/\s+/).filter(Boolean).every((m) => plat(l.recherche).includes(m)));
  const compte = { valide: 0, annote: 0, reprise: 0 };
  for (const l of lignes) { const e = etats.get(l.id); if (e) compte[e] += 1; }
  const aRevoir = lignes.length - compte.valide - compte.annote - compte.reprise;

  const nomAgent = getAgentById(agent)?.name[lang] ?? '';
  const enregistrer = async (g: Geste, id: string, texte = '') => {
    const corps = corpsGeste(g, texte);
    if ('erreur' in corps) { setErreurGeste(corps.erreur[lang]); return; }
    setErreurGeste(null);
    if (await revue.poser(id, corps)) setSaisie(null);
  };
  const geste = (g: Geste, id: string) => {
    if (g === 'valider') void enregistrer('valider', id);
    else { setErreurGeste(null); setSaisie({ geste: g, id, texte: '' }); }
  };
  const remarque = (id: string) => ctx.preparer(`@${getAgentById(agent)?.name.fr ?? ''} ${phraseRemarque(id, lang)}`);
  const validerTout = async () => {
    for (const id of decisionsSansGeste(lignes.map((l) => l.id), revue.revue?.annotations || [])) {
      if (!(await revue.poser(id, { statut: 'ok', commentaire: null }))) break;
    }
  };
  const comptesCas = { retenu: 0, retire: 0, fondu: 0 };
  for (const l of lignes) if (l.statut) comptesCas[l.statut] += 1;
  const basculerSelection = (id: string) => setSelection((s) => (s ? (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]) : [id]));
  const demanderFusion = async () => {
    if (!selection || selection.length < 2) return;
    if (await revueCas.fusionner(selection, consigne.trim())) { setSelection(null); setConsigne(''); }
  };
  const enregistrerCommentaire = async () => {
    if (!commentaire) return;
    if (!commentaire.texte.trim()) { setErreurGeste(t('Write your comment before saving it.', 'Écrivez votre commentaire avant de l’enregistrer.')); return; }
    setErreurGeste(null);
    if (await revueCas.commenter(commentaire.id, commentaire.texte.trim())) setCommentaire(null);
  };
  const bandeau = decisionCas ? TEXTES_PORTE.bandeauDecision : mode === 'decision' ? TEXTES_ATELIER.bandeauDecision
    : document === 'conception' ? TEXTES_ATELIER.bandeauConceptionHorsPorte : TEXTES_ATELIER.bandeauRemarque;
  const onglets: [DocumentAtelier, string][] = [
    ['cas', `${t('Use cases', 'Cas d’usage')} · ${rc?.revue_ouverte ? rc.uc_retenus : (ucs?.length ?? '…')}`],
    ['exigences', `${t('Requirements', 'Exigences')} · ${exig.total || '…'}`],
    ['conception', `${t('Design decisions', 'Décisions de conception')} · ${decisions.length || '…'}`],
  ];

  return (
    <div className="flex flex-col lg:flex-row flex-1 min-w-0" data-testid="atelier">
      <section aria-label={t('Conversation', 'Conversation')}
        className="lg:w-[460px] lg:shrink-0 border-r border-[#1F1F23] flex flex-col min-h-0 lg:h-[calc(100vh-52px)] lg:sticky lg:top-[52px] order-2 lg:order-1">
        {conversation}
      </section>
      <section aria-label={t('Workspace', 'Espace de travail')} className="flex-1 min-w-0 flex flex-col bg-[#0D0D0F] order-1 lg:order-2">
        <header className="min-h-14 flex items-center gap-1 px-4 border-b border-[#1F1F23] flex-wrap py-2">
          {onglets.map(([k, l]) => (
            <button key={k} type="button" onClick={() => { onDocument(k); setCategorie(null); setChoisie(null); }}
              className={`h-[34px] px-3 rounded-lg text-[14px] ${document === k ? 'bg-ink-3 text-bone' : 'text-bone-3 hover:text-bone'}`}>{l}</button>
          ))}
          <div className="flex-1" />
          <span className="text-[12px] text-bone-3" data-testid="compte-atelier">
            {decisionCas
              ? <>{comptesCas.retenu} {t('kept', 'retenus')} · {comptesCas.retire} {t('removed', 'retirés')} · {comptesCas.fondu} {t('merged', 'fusionnés')}</>
              : mode === 'decision'
              ? <>{compte.valide} {t('validated', 'validés')} · {compte.annote} {t('annotated', 'annotés')} · {compte.reprise} {t('rework', 'reprises')} · {aRevoir} {t('to review', 'à revoir')}</>
              : <>{lignes.length} {t('rows', 'lignes')}</>}
          </span>
          <button type="button" onClick={onFermer} aria-label={t('Close the workshop', 'Fermer l’atelier')} className="ml-2 text-bone-3 hover:text-bone"><X className="w-4 h-4" /></button>
        </header>
        <p className="m-0 mx-4 mt-3 text-[13px] text-bone-3" data-testid="bandeau-atelier" data-mode={mode}>{bandeau[lang]}</p>
        {decisionCas && <div className="mx-4 mt-3"><PorteCasUsage dansAtelier /></div>}
        {(erreurGeste || revue.erreur || (document === 'cas' && revueCas.erreur)) && (
          <p className="m-0 mx-4 mt-2 text-[13px] text-error" role="alert">{erreurGeste || revue.erreur || revueCas.erreur}</p>
        )}
        <div className="p-4 flex gap-2 flex-wrap items-center">
          <label htmlFor="filtre-atelier" className="text-[12px] text-bone-3">{t('Filter', 'Filtrer')}</label>
          <input id="filtre-atelier" value={filtre} onChange={(e) => setFiltre(e.target.value)}
            placeholder={t('BR-018, actor, keyword…', 'BR-018, acteur, mot-clé…')}
            className="h-[34px] w-60 rounded-[10px] border border-[#2A2A2F] bg-[#141416] text-bone px-3 outline-none focus:border-bone-4" />
          {categories.map(([c, n]) => (
            <button key={c} type="button" onClick={() => setCategorie(categorie === c ? null : c)}
              className={`px-2.5 py-1.5 rounded-full border text-[12px] ${categorie === c ? 'border-[#5A4357] text-[#D9B8D3]' : 'border-[#2A2A2F] text-bone-3'}`}>
              {libelleCategorie(c, lang)} · {n}
            </button>
          ))}
        </div>
        <div className="px-4 pb-4 overflow-x-auto">
          <div className="min-w-[640px] border border-[#1F1F23] rounded-[14px] overflow-hidden" role="table">
            <div role="row" className="grid grid-cols-[110px_minmax(0,1fr)_170px_130px] gap-3 px-3.5 py-2.5 bg-[#141416] font-mono text-[11px] tracking-[0.06em] text-bone-3 uppercase">
              <span>{document === 'cas' ? t('Case', 'Cas') : 'ID'}</span><span>{t('Title', 'Titre')}</span>
              <span>{document === 'cas' ? t('Actor', 'Acteur') : document === 'exigences' ? t('Priority', 'Priorité') : ''}</span><span>{t('State', 'État')}</span>
            </div>
            {visibles.map((l) => {
              const e = etats.get(l.id) ?? 'a_revoir';
              const enSaisie = saisie?.id === l.id ? saisie : null;
              const ouverte = choisie === l.id;
              return (
                <div key={l.id} role="row" className={`border-t border-[#1A1A1D] ${ouverte ? 'bg-[#1A1519]' : ''}`}>
                  {decisionCas && selection && l.statut === 'retenu' && (
                    <label className="flex gap-2 items-center px-3.5 pt-2 text-[12px] text-bone-3">
                      <input type="checkbox" checked={selection.includes(l.id)} onChange={() => basculerSelection(l.id)}
                        aria-label={t(`Merge ${l.id}`, `Fusionner ${l.id}`)} />
                      {t('to merge', 'à fusionner')}
                    </label>
                  )}
                  <button type="button" onClick={() => setChoisie(ouverte ? null : l.id)} data-statut={l.statut}
                    className={`w-full text-left grid grid-cols-[110px_minmax(0,1fr)_170px_130px] gap-3 px-3.5 py-3 items-center hover:bg-[#151517] ${l.statut && l.statut !== 'retenu' ? 'opacity-60' : ''}`}>
                    <span className="font-mono text-[12px] text-brass">{l.id}</span>
                    <span className={`leading-snug ${l.statut && l.statut !== 'retenu' ? 'line-through' : ''}`}>{l.titre}</span>
                    <span className="text-[13px] text-bone-3 truncate">{l.colonne}</span>
                    {decisionCas && l.statut
                      ? <span className={`text-[12px] ${l.statut === 'retenu' ? 'text-[#9CC294]' : 'text-bone-3'}`}>
                          {TEXTES_PORTE.statut[l.statut][lang]}{l.fusion ? ` → ${l.fusion}` : ''}{l.commentaires ? ` · ${l.commentaires} ✎` : ''}
                        </span>
                      : mode === 'decision'
                      ? <span className={`text-[12px] ${ETAT_UI[e].c}`}>{ETAT_UI[e][lang]}</span>
                      : <span className="text-[12px] text-bone-4">—</span>}
                  </button>
                  {ouverte && (
                    <div className="flex gap-2 flex-wrap px-3.5 pb-3">
                      {decisionCas ? (<>
                        {l.statut === 'retenu' && (<>
                          <Bouton className="h-9" disabled={revueCas.envoi} onClick={() => void revueCas.retirer([l.id])}>{TEXTES_PORTE.retirer[lang]}</Bouton>
                          <Bouton className="h-9" disabled={revueCas.envoi || !!rc?.fusion_en_attente} onClick={() => setSelection([l.id])}>{TEXTES_PORTE.fusionner[lang]}</Bouton>
                          <Bouton className="h-9" disabled={revueCas.envoi} onClick={() => { setErreurGeste(null); setCommentaire({ id: l.id, texte: '' }); }}>{TEXTES_PORTE.commenter[lang]}</Bouton>
                        </>)}
                        {l.statut === 'retire' && (
                          <Bouton className="h-9" disabled={revueCas.envoi} onClick={() => void revueCas.retablir(l.id)}>{TEXTES_PORTE.retablir[lang]}</Bouton>
                        )}
                      </>) : mode === 'decision' ? (<>
                        <Bouton variante="plein" className="h-9" disabled={revue.envoi} onClick={() => geste('valider', l.id)}>{t('Validate', 'Valider')}</Bouton>
                        <Bouton className="h-9" disabled={revue.envoi} onClick={() => geste('annoter', l.id)}>{t('Annotate', 'Annoter')}</Bouton>
                        <Bouton className="h-9" disabled={revue.envoi} onClick={() => geste('reprendre', l.id)}>{t('Ask for a rework', 'Demander une reprise')}</Bouton>
                        {etats.has(l.id) && (
                          <Bouton variante="discret" className="h-9" disabled={revue.envoi} onClick={() => void revue.retirer(l.id)}>{t('Withdraw my action', 'Retirer mon geste')}</Bouton>
                        )}
                      </>) : (
                        <Bouton className="h-9" onClick={() => remarque(l.id)}>{t(`Write to ${nomAgent}`, `Écrire à ${nomAgent}`)}</Bouton>
                      )}
                      <Bouton variante="discret" className="h-9" onClick={() => ctx.ouvrirDetail(
                        document === 'cas' ? { type: 'uc', id: l.id } : document === 'exigences' ? { type: 'br', id: l.id } : { type: 'decision', id: l.id })}>
                        {t('Detail', 'Détail')}
                      </Bouton>
                    </div>
                  )}
                  {ouverte && decisionCas && commentaire?.id === l.id && (
                    <div className="px-3.5 pb-3 flex flex-col gap-2">
                      <label htmlFor={`commentaire-${l.id}`} className="text-[12px] text-bone-3">
                        {t(`Your comment on ${l.id} (Olivia reads it if she reworks this case):`, `Votre commentaire sur ${l.id} (Olivia le lira si elle reprend ce cas) :`)}
                      </label>
                      <textarea id={`commentaire-${l.id}`} value={commentaire.texte} rows={3}
                        onChange={(ev) => setCommentaire({ id: l.id, texte: ev.target.value })}
                        className="rounded-[10px] border border-[#2A2A2F] bg-[#141416] text-bone px-3 py-2 outline-none focus:border-bone-4" />
                      <div className="flex gap-2">
                        <Bouton variante="plein" className="h-9" disabled={revueCas.envoi} onClick={() => void enregistrerCommentaire()}>{t('Save', 'Enregistrer')}</Bouton>
                        <Bouton variante="discret" className="h-9" onClick={() => { setCommentaire(null); setErreurGeste(null); }}>{t('Cancel', 'Annuler')}</Bouton>
                      </div>
                    </div>
                  )}
                  {ouverte && enSaisie && (
                    <div className="px-3.5 pb-3 flex flex-col gap-2">
                      <label htmlFor={`saisie-${l.id}`} className="text-[12px] text-bone-3">
                        {enSaisie.geste === 'annoter'
                          ? t(`Your note on ${l.id} (Marcus reads it at the revision):`, `Votre annotation sur ${l.id} (Marcus la lira à la révision) :`)
                          : t(`What must be reworked in ${l.id}:`, `Ce qu’il faut reprendre dans ${l.id} :`)}
                      </label>
                      <textarea id={`saisie-${l.id}`} value={enSaisie.texte} rows={3}
                        onChange={(ev) => setSaisie({ ...enSaisie, texte: ev.target.value })}
                        className="rounded-[10px] border border-[#2A2A2F] bg-[#141416] text-bone px-3 py-2 outline-none focus:border-bone-4" />
                      <div className="flex gap-2">
                        <Bouton variante="plein" className="h-9" disabled={revue.envoi} onClick={() => void enregistrer(enSaisie.geste, l.id, enSaisie.texte)}>{t('Save', 'Enregistrer')}</Bouton>
                        <Bouton variante="discret" className="h-9" onClick={() => { setSaisie(null); setErreurGeste(null); }}>{t('Cancel', 'Annuler')}</Bouton>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
            {visibles.length === 0 && <p className="px-3.5 py-4 text-bone-3 text-[13px]">{lignes.length ? t('No row matches the filter.', 'Aucune ligne ne correspond au filtre.') : t('Reading…', 'Lecture…')}</p>}
          </div>
        </div>
        <div className="mt-auto px-4 py-3.5 border-t border-[#1F1F23] flex gap-2.5 items-center flex-wrap">
          {decisionCas && selection && (<>
            <span className="text-[13px] text-bone-3" data-testid="selection-fusion">{TEXTES_PORTE.fusionSelection[lang](selection.length)}</span>
            <input value={consigne} onChange={(e) => setConsigne(e.target.value)} aria-label={t('Instruction for Olivia (optional)', 'Consigne pour Olivia (facultative)')}
              placeholder={t('Instruction for Olivia (optional)', 'Consigne pour Olivia (facultative)')}
              className="h-[34px] w-64 rounded-[10px] border border-[#2A2A2F] bg-[#141416] text-bone px-3 outline-none focus:border-bone-4" />
            <Bouton variante="plein" disabled={revueCas.envoi || selection.length < 2} onClick={() => void demanderFusion()}>
              {revueCas.envoi ? t('Olivia is writing…', 'Olivia rédige…') : TEXTES_PORTE.demanderFusion[lang]}
            </Bouton>
            <Bouton variante="discret" onClick={() => { setSelection(null); setConsigne(''); }}>{TEXTES_PORTE.annulerFusion[lang]}</Bouton>
          </>)}
          {mode === 'decision' && !decisionCas && (<>
            <span className="text-[13px] text-bone-3">{t('When everything suits you:', 'Quand tout vous convient :')}</span>
            <Bouton variante="plein" disabled={revue.envoi} onClick={() => void validerTout()}>
              {t('Validate the remaining decisions', 'Valider les décisions restantes')}
            </Bouton>
          </>)}
          <Bouton onClick={onFermer}>{t('Back to the thread', 'Revenir au fil')}</Bouton>
        </div>
      </section>
    </div>
  );
}
