/**
 * Mission UI-S, S8 — la création de projet commence par Sophie (maquette Fil).
 * Le client colle ou joint son brief ; Sophie pré-remplit le cadrage (nom,
 * produit, org cible, existant ou greenfield, objectif) en citant l'extrait qui
 * justifie chaque valeur, et relève les contradictions avec le brief (cas du
 * 05/12 : brief « les comptes existent déjà dans l'org » saisi en greenfield —
 * le formulaire d'alors envoyait `organization_type: 'New Implementation'` en
 * dur, sans le demander).
 *
 * Ensuite, dans le même fil : la carte de lancement avec l'estimation Opus
 * réelle (`/execute/opus-estimate`) — accepter, ou tout en Sonnet — puis
 * l'écran de suivi. Création et lancement par les routes existantes.
 */
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useLang } from '../contexts/LangContext';
import api, { executions, projects } from '../services/api';
import EtapeOrg, { type EtatTestOrg } from '../components/EtapeOrg';
import NoticeModele from '../components/NoticeModele';
import { accordPossible } from '../lib/noticesModeles';
import { SAISIE_ORG_VIDE, TEXTES_ORG, preparerProjetEtOrg, type ChoixOrg, type SaisieOrg } from '../lib/orgCreation';
import { agentsOpusText, nommerAgents, opusConsentText, readOpusConsentRequest, type OpusChoice, type OpusEstimate } from '../lib/opusConsent.ts';
import LangToggle from '../components/layout/LangToggle';
import { PRODUITS, contradictionsCadrage, preremplirCadrage, type Depart } from '../studio/logique/cadrage';
import { Avatar, Bouton, NomAgent } from '../studio/ui';

const ORG_TYPE: Record<Depart, string> = { existante: 'Existing Org Enhancement', greenfield: 'New Implementation' };
const AGENTS_SDS = ['qa', 'devops', 'data', 'trainer'];

function Source({ extrait }: { extrait: string | null }) {
  const { t } = useLang();
  if (!extrait) return <span className="text-[11px] text-bone-4">{t('Not in the brief: to fill in.', 'Absent du brief : à saisir.')}</span>;
  return <span className="text-[11px] text-bone-4 leading-snug">{t('From the brief:', 'D’après le brief :')} « {extrait} »</span>;
}

const champ = 'h-10 rounded-[10px] border border-[#2A2A2F] bg-[#0E0E10] text-bone px-3 text-[14px] outline-none focus:border-bone-4';

export default function CadragePage() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const [brief, setBrief] = useState('');
  const [fichier, setFichier] = useState<string | null>(null);
  const [lu, setLu] = useState(false);
  const pre = useMemo(() => preremplirCadrage(brief), [brief]);
  const [nom, setNom] = useState('');
  const [produit, setProduit] = useState('');
  const [org, setOrg] = useState('');
  const [depart, setDepart] = useState<Depart | null>(null);
  const [objectif, setObjectif] = useState<'sds_only' | 'sds_and_build'>('sds_only');
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const [projetId, setProjetId] = useState<number | null>(null);
  const [estimation, setEstimation] = useState<OpusEstimate | null>(null);
  const [compris, setCompris] = useState(false);
  // S6 (décision de Sam du 19/12) : connecter l'org ici, avant le lancement. Facultatif : « sans org »
  // est coché. Clé et secret restent dans cet état, jamais dans un brouillon ni un journal.
  const [choixOrg, setChoixOrg] = useState<ChoixOrg>('sans');
  const [saisieOrg, setSaisieOrg] = useState<SaisieOrg>(SAISIE_ORG_VIDE);
  const [orgEnregistree, setOrgEnregistree] = useState(false);
  const [orgTestee, setOrgTestee] = useState(false);
  const [testOrg, setTestOrg] = useState<EtatTestOrg>({ enCours: false });
  // Une modification annule un test réussi : « connectée » ne vaut que pour ce qui a été testé.
  const oublierTest = () => { setOrgTestee(false); setTestOrg({ enCours: false }); };

  const lire = () => {
    setNom(pre.nom.valeur ?? '');
    setProduit(pre.produit.valeur ?? '');
    setOrg(pre.org.valeur ?? '');
    setDepart(pre.depart.valeur);
    setLu(true);
  };
  const contradictions = useMemo(() => (lu ? contradictionsCadrage(brief, { depart, produit: produit || null }) : []),
    [lu, brief, depart, produit]);

  useEffect(() => {
    if (projetId === null) return;
    executions.opusEstimate().then(setEstimation).catch(() => setEstimation(null));
  }, [projetId]);

  const lireFichier = async (f: File) => {
    if (!/\.(txt|md|markdown)$/i.test(f.name) && !f.type.startsWith('text/')) {
      setErreur(t('Only text files (.txt, .md) are read here; paste the content of a PDF.', 'Seuls les fichiers texte (.txt, .md) sont lus ici ; collez le contenu d’un PDF.'));
      return;
    }
    setErreur(null);
    setBrief(await f.text());
    setFichier(f.name);
  };

  const confirmer = async () => {
    if (!nom.trim() || !produit || !depart) {
      setErreur(t('Name, product and starting point are required.', 'Nom, produit et point de départ sont nécessaires.'));
      return;
    }
    setEnvoi(true);
    setErreur(null);
    try {
      const contexte = [
        `- Produit Salesforce : ${produit}`,
        pre.edition.valeur ? `- Édition Salesforce : ${pre.edition.valeur}` : '',
        org ? `- Org cible : ${org}` : '',
        `- Point de départ : ${depart === 'existante' ? 'org existante' : 'greenfield'}`,
        `- Objectif : ${objectif === 'sds_only' ? 'SDS seul' : 'SDS puis BUILD'}`,
      ].filter(Boolean).join('\n');
      const r = await projects.create({
        name: nom.trim(),
        description: brief.split('\n').find((l) => l.trim())?.slice(0, 500) ?? '',
        salesforce_product: produit,
        organization_type: ORG_TYPE[depart],
        business_requirements: `${brief.trim()}\n\n## Cadrage confirmé avec Sophie\n${contexte}`,
      });
      const pid = r?.id ?? r?.project_id;
      if (!pid) throw new Error(t('The project was not created.', 'Le projet n’a pas été créé.'));
      setProjetId(pid);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(false);
    }
  };

  /** Enregistre et teste l'org choisie (ou efface un essai raté). Faux : ne pas lancer le SDS. */
  const preparerOrg = async (choix: ChoixOrg): Promise<boolean> => {
    if (projetId === null) return false;
    if (choix === 'avec' && orgTestee) return true;
    setTestOrg({ enCours: choix === 'avec' });
    const l = lang === 'fr' ? 'fr' : 'en';
    const r = await preparerProjetEtOrg({
      creerProjet: async () => projetId,
      enregistrer: (pid, corps) => api.put(`/api/projects/${pid}/settings`, corps),
      tester: (pid) => api.post(`/api/projects/${pid}/test-salesforce`, { auth_method: 'oauth' }),
      effacer: (pid) => api.put(`/api/projects/${pid}/settings`, { sf_oauth_effacer: true }),
    }, { projetId, choix, saisie: saisieOrg, orgEnregistree }, l);
    setOrgEnregistree(r.orgEnregistree);
    setOrgTestee(r.testee);
    setTestOrg({ enCours: false, ok: r.ok, message: r.ok ? (choix === 'avec' ? TEXTES_ORG.succesTest[l] : undefined) : r.message, avertissement: r.avertissement });
    if (!r.ok && choix !== 'avec') setErreur(r.message ?? null);
    return r.ok;
  };

  const lancer = async (decision: 'accepte' | 'refuse' | null) => {
    if (projetId === null) return;
    setEnvoi(true);
    setErreur(null);
    try {
      if (!(await preparerOrg(choixOrg))) return;
      const choix: OpusChoice | undefined = decision && estimation?.requis ? { decision, estimation } : undefined;
      const r = await executions.start(projetId, AGENTS_SDS, choix);
      const eid = r?.execution_id ?? r?.id;
      navigate(eid ? `/execution/${eid}/monitor` : `/br-validation/${projetId}`);
    } catch (e) {
      const demande = readOpusConsentRequest(e);
      if (demande) setEstimation(demande.estimation);
      setErreur(e instanceof Error ? e.message : String(e));
    } finally {
      setEnvoi(false);
    }
  };

  const nb = (n: number) => n.toLocaleString('fr-FR');
  return (
    <div className="min-h-screen text-bone font-sans text-[14px] flex flex-col bg-[radial-gradient(1200px_500px_at_50%_-10%,#17140F_0%,#0A0A0B_60%)]" data-testid="cadrage">
      <header className="flex items-center gap-4 px-6 py-3.5">
        <Link to="/" className="font-serif italic text-[22px]">Digital·Humans</Link>
        <div className="flex-1" />
        <Link to="/wizard" className="text-[12px] text-bone-3 hover:text-bone">{t('Detailed form', 'Formulaire détaillé')}</Link>
        <LangToggle />
      </header>
      <main className="flex-1 w-full max-w-[760px] mx-auto px-5 py-6 flex flex-col gap-[22px]">
        <div className="flex gap-3">
          <Avatar agent="pm" />
          <div className="flex flex-col gap-2.5 flex-1 min-w-0">
            <NomAgent agent="pm" />
            <p className="m-0 leading-relaxed text-bone-2">{t(
              'Hello. Paste your brief or attach it as a text file: I will pre-fill the framing from it, and tell you where it contradicts what you choose.',
              'Bonjour. Collez votre brief ou joignez-le en fichier texte : j’en pré-remplis le cadrage, et je vous signale où il contredit vos choix.',
            )}</p>
            {!lu && (
              <div className="border border-[#2A2A2F] rounded-2xl bg-[#121214] p-4 flex flex-col gap-3">
                <label htmlFor="brief" className="text-[12px] text-bone-3">{t('Your brief', 'Votre brief')}</label>
                <textarea id="brief" rows={10} value={brief} onChange={(e) => setBrief(e.target.value)}
                  className="w-full rounded-[10px] border border-[#2A2A2F] bg-[#0E0E10] text-bone p-3 outline-none focus:border-bone-4 leading-normal" />
                <div className="flex gap-2 flex-wrap items-center">
                  <Bouton variante="plein" disabled={brief.trim().length < 20} onClick={lire}>{t('Read the brief', 'Lire le brief')}</Bouton>
                  <label className="h-10 px-4 rounded-[10px] border border-[#3A3A40] text-bone hover:border-bone-3 inline-flex items-center cursor-pointer">
                    {t('Attach a text file', 'Joindre un fichier texte')}
                    <input type="file" accept=".txt,.md,text/*" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) void lireFichier(f); }} />
                  </label>
                  {fichier && <span className="text-[12px] text-bone-3">{fichier}</span>}
                </div>
              </div>
            )}
          </div>
        </div>

        {lu && (
          <div className="flex gap-3">
            <Avatar agent="pm" />
            <div className="flex flex-col gap-2.5 flex-1 min-w-0">
              <p className="m-0 leading-relaxed text-bone-2">{t(
                'I read your brief. Before I start the team, confirm these points: I pre-filled them from the document.',
                'J’ai lu votre brief. Avant de lancer l’équipe, confirmez-moi ces quelques points : je les ai pré-remplis d’après le document.',
              )}</p>
              <form onSubmit={(e) => { e.preventDefault(); void confirmer(); }} data-testid="formulaire-cadrage"
                className="border border-[#2A2A2F] rounded-2xl bg-[#121214] p-[18px] grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                <div className="sm:col-span-2 flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-[#1A1A1D]">
                  <span aria-hidden className="w-8 h-[38px] rounded-md bg-[#2B2419] text-brass flex items-center justify-center font-mono text-[10px]">TXT</span>
                  <span className="flex-1">{fichier ?? t('Pasted brief', 'Brief collé')} <span className="text-bone-3 text-[12px]">· {brief.length.toLocaleString('fr-FR')} {t('characters · read', 'caractères · lu')}</span></span>
                  <button type="button" onClick={() => setLu(false)} className="h-[30px] px-2.5 rounded-lg border border-[#33333A] text-bone-3 text-[12px]">{t('Change the brief', 'Changer le brief')}</button>
                </div>
                <label className="flex flex-col gap-1.5 text-[12px] text-bone-3">{t('Project name', 'Nom du projet')}
                  <input value={nom} onChange={(e) => setNom(e.target.value)} className={champ} />
                  <Source extrait={pre.nom.extrait} />
                </label>
                <label className="flex flex-col gap-1.5 text-[12px] text-bone-3">{t('Salesforce product', 'Produit Salesforce')}
                  <select value={produit} onChange={(e) => setProduit(e.target.value)} className={champ}>
                    <option value="">{t('— choose —', '— choisir —')}</option>
                    {[...new Set([...Object.values(PRODUITS_FORM), ...(pre.produit.valeur ? [pre.produit.valeur] : [])])].map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                  <Source extrait={pre.produit.extrait} />
                </label>
                <label className="flex flex-col gap-1.5 text-[12px] text-bone-3">{t('Target org', 'Org cible')}
                  <input value={org} onChange={(e) => setOrg(e.target.value)} placeholder={t('connected at the next step', 'connectée à l’étape suivante')} className={champ} />
                  <Source extrait={pre.org.extrait} />
                </label>
                <fieldset className="border-0 m-0 p-0 flex flex-col gap-1.5">
                  <legend className="text-[12px] text-bone-3 p-0 mb-1.5">{t('Starting point', 'Point de départ')}</legend>
                  <div className="flex gap-1.5">
                    {(['existante', 'greenfield'] as Depart[]).map((d) => (
                      <button key={d} type="button" aria-pressed={depart === d} onClick={() => setDepart(d)}
                        className={`flex-1 h-10 rounded-[10px] border ${depart === d ? 'border-brass bg-[#1F1A12] text-bone' : 'border-[#2A2A2F] text-bone-3'}`}>
                        {d === 'existante' ? t('Existing org', 'Org existante') : 'Greenfield'}
                      </button>
                    ))}
                  </div>
                  <Source extrait={pre.depart.extrait} />
                </fieldset>
                <fieldset className="sm:col-span-2 border-0 m-0 p-0 flex flex-col gap-1.5">
                  <legend className="text-[12px] text-bone-3 p-0 mb-1.5">{t('Objective', 'Objectif')}</legend>
                  <div className="flex gap-1.5 max-w-md">
                    {(['sds_only', 'sds_and_build'] as const).map((o) => (
                      <button key={o} type="button" aria-pressed={objectif === o} onClick={() => setObjectif(o)}
                        className={`flex-1 h-10 rounded-[10px] border ${objectif === o ? 'border-brass bg-[#1F1A12] text-bone' : 'border-[#2A2A2F] text-bone-3'}`}>
                        {o === 'sds_only' ? t('SDS only', 'SDS seul') : t('SDS then BUILD', 'SDS puis BUILD')}
                      </button>
                    ))}
                  </div>
                  <span className="text-[11px] text-bone-4">{t('Not deduced from the brief: your choice.', 'Non déduit du brief : à votre choix.')}</span>
                </fieldset>
                {contradictions.map((c) => (
                  <div key={c.champ} className="sm:col-span-2 flex flex-col gap-2" data-testid="contradiction">
                    <p className="m-0 text-[12px] leading-normal text-brass">
                      {c.champ === 'depart'
                        ? t(`Your brief says “${c.extrait}”: I suggest “${c.proposition === 'existante' ? 'existing org' : 'greenfield'}”, so that Marcus analyses what is already there.`,
                          `Votre brief dit « ${c.extrait} » : je propose « ${c.proposition === 'existante' ? 'org existante' : 'greenfield'} », pour que Marcus analyse ce qui est déjà là.`)
                        : t(`Your brief says “${c.extrait}”: I suggest “${c.proposition}”.`, `Votre brief dit « ${c.extrait} » : je propose « ${c.proposition} ».`)}
                    </p>
                    <div>
                      <Bouton className="h-8 text-[12px]" onClick={() => (c.champ === 'depart' ? setDepart(c.proposition as Depart) : setProduit(c.proposition))}>
                        {t('Apply the suggestion', 'Appliquer la proposition')}
                      </Bouton>
                    </div>
                  </div>
                ))}
                {depart === 'existante' && (
                  <p className="sm:col-span-2 m-0 text-[12px] text-bone-3 leading-normal">{t(
                    'Marcus analyses the existing org only once it is connected: you can connect it at the next step.',
                    'Marcus n’analyse l’existant qu’une fois l’org connectée : vous pouvez la connecter à l’étape suivante.',
                  )}</p>
                )}
                {erreur && <p className="sm:col-span-2 m-0 text-error text-[13px]" role="alert">{erreur}</p>}
                {projetId === null && (
                  <div className="sm:col-span-2 flex gap-2 flex-wrap">
                    <Bouton variante="plein" type="submit" disabled={envoi}>{t('Confirm the framing', 'Confirmer le cadrage')}</Bouton>
                    <Link to="/chat" className="h-10 px-3.5 rounded-[10px] border border-[#33333A] text-bone inline-flex items-center">{t('Correct by talking', 'Corriger en discutant')}</Link>
                  </div>
                )}
              </form>
            </div>
          </div>
        )}

        {projetId !== null && (
          <div className="flex gap-3" data-testid="carte-lancement">
            <Avatar agent="pm" />
            <div className="flex flex-col gap-2.5 flex-1">
              <p className="m-0 leading-relaxed text-bone-2">{estimation?.requis
                ? t('Last thing: part of the team is served by Opus for your plan. Here is what I expect.', 'Dernière chose : une partie de l’équipe est servie par Opus pour votre offre. Voici ce que je prévois.')
                : t('The framing is recorded. I can start the team.', 'Le cadrage est enregistré. Je peux lancer l’équipe.')}</p>
              <div className="border border-[#2A2A2F] rounded-2xl bg-[#121214] p-4 flex flex-col gap-3">
                <div className="border-b border-[#2A2A2F] pb-4 flex flex-col gap-3">
                  <p className="m-0 font-semibold">{TEXTES_ORG.titre[lang === 'fr' ? 'fr' : 'en']}</p>
                  <p className="m-0 text-[12px] text-bone-3 leading-normal">{TEXTES_ORG.lede[lang === 'fr' ? 'fr' : 'en']}</p>
                  <EtapeOrg lang={lang === 'fr' ? 'fr' : 'en'} choix={choixOrg} saisie={saisieOrg} test={testOrg}
                    onChoix={(c) => { setChoixOrg(c); oublierTest(); }} onSaisie={(s) => { setSaisieOrg(s); oublierTest(); }}
                    onTester={() => void preparerOrg('avec')} />
                </div>
                {estimation?.requis && (
                  <>
                    {/* 15/12/2026 : consentement en deux temps — maintenant Sophie et Olivia (ou le
                        principe seul), après les cas d'usage Emma, Marcus et le juge, proposés dans le fil. */}
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('Now', 'Maintenant')} · {estimation.modele}{estimation.agents_premier_temps.length ? ` · ${nommerAgents(estimation.agents_premier_temps, lang)}` : ''}</p><p className="m-0 mt-1 font-mono text-[16px] text-brass">{estimation.credits_estimes > 0 ? `≤ ${nb(estimation.credits_estimes)}` : t('in principle', 'principe')}</p></div>
                      <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('After the use cases', 'Après les cas d’usage')}{estimation.agents_second_temps.length ? ` · ${nommerAgents(estimation.agents_second_temps, lang)}` : ''}</p><p className="m-0 mt-1 font-mono text-[16px]">≈ {nb(estimation.credits_par_uc)} {t('/ use case', '/ cas d’usage')}{estimation.reserve_juge_second_temps > 0 ? ` + ${nb(estimation.reserve_juge_second_temps)}` : ''}</p></div>
                      <div className="rounded-xl bg-[#1A1A1D] p-3"><p className="m-0 text-[12px] text-bone-3">{t('All on', 'Tout en')} {estimation.modele_repli} · {agentsOpusText(estimation, lang)}</p><p className="m-0 mt-1 font-mono text-[16px]">≈ {nb(estimation.credits_repli_estimes)} + {nb(estimation.credits_repli_par_uc)} {t('/ use case', '/ cas d’usage')}</p></div>
                    </div>
                    <p className="m-0 text-[12px] text-bone-3 leading-normal" data-testid="texte-consentement-opus">{opusConsentText(estimation, lang === 'fr' ? 'fr' : 'en').body}</p>
                  </>
                )}
                <p className="m-0 text-[12px] text-bone-3">{t('If the estimate is exceeded, I will tell you here before changing anything.', 'Si l’estimation est dépassée, je vous le dirai ici avant de changer quoi que ce soit.')}</p>
                {estimation?.requis && <NoticeModele modele={estimation.modele} compris={compris} onCompris={setCompris} />}
                <div className="flex gap-2 flex-wrap">
                  <Bouton variante="plein" disabled={envoi || testOrg.enCours || (!!estimation?.requis && !accordPossible(estimation.modele, compris))} onClick={() => void lancer(estimation?.requis ? 'accepte' : null)}>
                    {estimation?.requis ? t('Accept and start', 'Accepter et lancer') : t('Start', 'Lancer')}
                  </Bouton>
                  {estimation?.requis && <Bouton disabled={envoi || testOrg.enCours} onClick={() => void lancer('refuse')}>{t('All on Sonnet', 'Tout en Sonnet')}</Bouton>}
                </div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

/** Produits du formulaire de création (libellés backend de `lib/wizardPayload`) + ceux reconnus dans un brief. */
const PRODUITS_FORM: Record<string, string> = Object.fromEntries(PRODUITS.map((p) => [p, p]));
