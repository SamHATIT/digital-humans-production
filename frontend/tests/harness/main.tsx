/**
 * Harnais de rendu Chromium — GL-19 (vague 1, file D).
 *
 * Monte les VRAIES fenetres de dialogue du Studio, avec leurs vrais imports,
 * pour verifier dans un navigateur que le bandeau « vous echangez avec une
 * IA » est present au premier contact — c'est-a-dire avant tout message.
 *
 * Ce n'est pas une page de l'application : elle n'est pas routee et n'est pas
 * construite par `npm run build` (point d'entree distinct). Les appels reseau
 * des composants sont neutralises ici, parce que ce qui est teste est le
 * rendu, pas le transport.
 */
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { LangProvider } from '../../src/contexts/LangContext';
import ChatSidebarStudio from '../../src/components/studio/ChatSidebarStudio';
import ChatSidebar from '../../src/components/ChatSidebar';
import AiDisclosureBanner from '../../src/components/AiDisclosureBanner';
import ReadableValue, { ReadableCompact } from '../../src/components/deliverables/ReadableValue';
import ZoneSaisie from '../../src/studio/ZoneSaisie';
import { CadreDetail } from '../../src/studio/PanneauDetail';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import ProjectWizard from '../../src/pages/ProjectWizard';
import { StudioContext, type ContexteStudio } from '../../src/studio/commun';
import EcranLivrable from '../../src/studio/Ecrans';
import RelanceWbs from '../../src/studio/RelanceWbs';
import Atelier from '../../src/studio/Atelier';
import CarteConsentementOpus from '../../src/studio/CarteConsentement';
import Fil from '../../src/studio/Fil';
import Salle from '../../src/studio/Salle';
import CadragePage from '../../src/pages/CadragePage';
import OpusConsentDialog from '../../src/components/OpusConsentDialog';
import type { OpusEstimate } from '../../src/lib/opusConsent';
import BRValidationPage from '../../src/pages/BRValidationPage';
import '../../src/index.css';

const quelle = new URLSearchParams(window.location.search).get('vue') ?? 'studio';

// Aucun backend ici : toute requete rend une reponse vide, comme une fenetre
// ouverte sur une execution qui n'a encore rien produit. Vue `wizard` exceptée :
// ses requêtes sont interceptées par Playwright (`page.route`), qui les compte.
// Vues de la porte des cas d'usage (20/12/2026) : requêtes servies par Playwright (`chk_porte_cas.mjs`).
const SERVIES_PAR_PLAYWRIGHT = ['wizard', 'revue_cas', 'atelier_cas', 'bascule', 'salle_exigences', 'page_exigences', 'cadrage', 'ecran_sds', 'consentement'];
if (!SERVIES_PAR_PLAYWRIGHT.includes(quelle)) {
  window.fetch = (async () =>
    new Response(JSON.stringify({ agents: [], messages: [] }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })) as typeof fetch;
}

// Vue `detail` (16/12/2026) : une décision d'architecture dans la largeur du panneau Détail
// (340 px, padding 20 px), avec des identifiants pointés sans espace comme ceux de l'AD-03 du
// run 200. Contrôle : le contenu ne doit pas déborder du panneau (scrollWidth <= clientWidth).
const DECISION_LONGUE = {
  id: 'AD-03',
  topic: 'Modèle de planification unique (Salesforce Scheduler)',
  decision: 'Le modèle Salesforce Scheduler est retenu exclusivement : ServiceAppointment, '
    + 'AssignedResource. Le rendez-vous est relié à la réparation par '
    + 'ServiceAppointment.ParentRecordId et AssignedResource.ServiceAppointmentId dès le dépôt du vélo.',
  remplace: {
    Rendez_vous_Atelier__c: 'ServiceAppointment',
    Indisponibilite_Mecanicien__c: 'ResourceAbsence',
    Rendez_vous_Atelier__c_Mecanicien__c: 'AssignedResource.ServiceResourceId',
  },
};

// Vue `detail_ecarts` (19/12/2026) : une liste d'écarts (tableau d'objets à 5 colonnes, comme le
// GAP-001 du run 201) dans la largeur du panneau Détail. Contrôle : aucun élément du panneau ne
// déborde horizontalement (ni le panneau, ni un défilement interne du tableau).
const ECARTS = {
  artifact_id: 'GAP-001',
  title: 'Analyse des écarts – My Logifleet (Agentforce Service)',
  gaps: [1, 2, 3, 4].map((n) => ({
    id: `GAP-001-0${n}`,
    category: n > 2 ? 'DATA_MODEL' : 'OTHER',
    uc_refs: ['UC-027-01', 'UC-003-02', 'UC-004-01'].slice(0, n % 3 + 1),
    current_state: 'Aucun. Projet greenfield : il n’existe aucun objet Salesforce correspondant dans l’org.',
    target_state: 'Objet personnalisé Vehicule__c avec immatriculation, kilométrage et état, relié au contrat.',
    effort: 'M',
  })),
};

// Vues `saisie` / `atelier` (19/12/2026) : la zone de saisie du fil (agent en cours : Marcus)
// et celle de l'Atelier (compacte, destinataire Olivia). Paramètre `brouillon` : texte initial
// (ex. « @Zara … » ou deux mentions) pour vérifier le prénom de la ligne « … est une IA ».
const CTX: ContexteStudio = {
  executionId: 1, projectId: null, agentEnCours: 'architect',
  envoyer: async () => {}, preparer: () => {}, ouvrirDetail: () => {}, ouvrirAtelier: () => {},
  envoiEnCours: false,
};
function Saisie({ compacte }: { compacte: boolean }) {
  const [b, setB] = useState(new URLSearchParams(window.location.search).get('brouillon') ?? '');
  return (
    <StudioContext.Provider value={CTX}>
      <div data-testid="zone" className="w-[560px] p-4 text-bone">
        <ZoneSaisie brouillon={b} setBrouillon={setB} livrables={[]} enDirect compacte={compacte}
          agentParDefaut={compacte ? 'ba' : undefined} />
      </div>
    </StudioContext.Provider>
  );
}

// Vues `revue_cas`, `atelier_cas`, `bascule` (mission porte des cas d'usage, 20/12/2026) : l'écran
// d'Olivia pendant la porte (coût en tête, « Valider les cas d'usage »), l'atelier « cas » en mode
// décision, la proposition d'Olivia dans le fil, et la carte de bascule Sonnet (agents nommés).
// Le serveur est simulé par Playwright (état des cas, coût recalculé, corps de /resume relevé).
const CTX_PORTE: ContexteStudio = { ...CTX, executionId: 9, agentEnCours: 'ba', statut: 'waiting_use_case_validation',
  ouvrirAtelier: () => { window.location.search = '?vue=atelier_cas'; } };
function VuePorte() {
  return (
    <StudioContext.Provider value={CTX_PORTE}>
      <div className="w-[820px] p-4 text-bone flex flex-col gap-4" data-testid="vue-porte">
        <EcranLivrable id={5} type="ba_use_cases" brLivrableId={null} />
        <Fil entrees={[{ type: 'message', acte: null, at: null, message: { role: 'assistant', agent: 'ba', id: 41, format: 'proposition_uc', at: null, contenu: '',
          proposition: { type: 'revue_cas_usage', message_id: 41, statut: 'a_valider', explication: 'Ces deux cas décrivent la même facturation.',
            retraits: [], fusions: [{ sources: ['UC-002-01', 'UC-002-02'], titres: ['Facturer', 'Relancer'], cas: { title: 'Facturer et relancer une session' } }],
            ecartees: [], gain: { uc_avant: 6, uc_apres: 5, credits_avant: 1604, credits_apres: 1448, credits_economises: 156 } } } }]}
          actes={[]} brLivrableId={null} envoiEnCours={false} onEvenement={() => {}} executionId={9} onProposition={() => {}} />
      </div>
    </StudioContext.Provider>
  );
}
function VueAtelierCas() {
  return (
    <StudioContext.Provider value={CTX_PORTE}>
      <Atelier document="cas" ids={{ br: null, conception: null }} onDocument={() => {}} onFermer={() => {}}
        conversation={<p className="p-4">conversation</p>} />
    </StudioContext.Provider>
  );
}

// Vue `wizard` (19/12/2026, §5) : le vrai ProjectWizard ; une navigation sortante affiche sa cible.
function Arrivee() {
  return <p data-testid="arrivee">{useLocation().pathname}</p>;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LangProvider>
      {quelle === 'studio' && (
        <ChatSidebarStudio executionId={1} isOpen onClose={() => {}} />
      )}
      {quelle === 'legacy' && <ChatSidebar executionId={1} isOpen onClose={() => {}} />}
      {quelle === 'banner' && <AiDisclosureBanner />}
      {quelle === 'detail_ecarts' && (
        <aside data-testid="panneau-detail" className="w-[340px] p-5 flex flex-col gap-3.5 overflow-y-auto">
          <ReadableCompact.Provider value={true}>
            <div className="text-[13px]"><ReadableValue value={ECARTS} /></div>
          </ReadableCompact.Provider>
        </aside>
      )}
      {quelle === 'detail_plein' && (
        <div className="flex min-h-screen bg-ink text-bone">
          <main data-testid="fil-derriere" className="flex-1 min-w-0 p-6 flex flex-col gap-3">
            <p>Marcus · Solution Architect — le fil continue.</p>
            <input data-testid="saisie-fil" className="bg-[#18181b] border border-[#232327] p-2" placeholder="Écrire à Marcus…" />
          </main>
          <CadreDetail onFermer={() => {}}>
            <div className="text-[13px]"><ReadableValue value={ECARTS} /></div>
          </CadreDetail>
        </div>
      )}
      {quelle === 'relance_wbs' && (() => {
        // Relance au WBS (23/12/2026) : 1er essai refusé par le serveur (409), 2e accepté.
        let essais = 0;
        const w = window as unknown as { relances: number; lancee: boolean };
        w.relances = 0; w.lancee = false;
        return (
          <div className="w-[760px] p-4 bg-ink text-bone">
            <RelanceWbs onLancee={() => { w.lancee = true; }} relancer={async () => {
              essais += 1; w.relances = essais;
              if (essais === 1) throw new Error("Relance au WBS refusée : etat 'build_queued' : seul un SDS termine repart du WBS.");
              return { status: 'resumed' };
            }} />
          </div>
        );
      })()}
      {/* S7 (23/12/2026) : choix du nombre de cas, aux deux endroits qui valident les exigences. */}
      {quelle === 'salle_exigences' && (
        <MemoryRouter>
          <StudioContext.Provider value={{ ...CTX, executionId: 9, projectId: 4, agentEnCours: 'pm' }}>
            <Salle document="exigences" progress={{} as never} onQuitter={() => { document.title = 'quitte'; }}
              discussion={null} participant="pm" onParticipant={() => {}} />
          </StudioContext.Provider>
        </MemoryRouter>
      )}
      {quelle === 'page_exigences' && (
        <MemoryRouter initialEntries={['/br-validation/4?executionId=9']}>
          <Routes>
            <Route path="/br-validation/:projectId" element={<BRValidationPage />} />
            <Route path="*" element={<Arrivee />} />
          </Routes>
        </MemoryRouter>
      )}
      {/* Lot 5 (23/12/2026) : org dans le parcours de Sophie (S6), notice du modèle (S9), Word (S14). */}
      {quelle === 'cadrage' && (
        <MemoryRouter initialEntries={['/cadrage']}>
          <Routes>
            <Route path="/cadrage" element={<CadragePage />} />
            <Route path="*" element={<Arrivee />} />
          </Routes>
        </MemoryRouter>
      )}
      {quelle === 'ecran_sds' && (
        <MemoryRouter>
          <StudioContext.Provider value={{ ...CTX, executionId: 203 }}>
            <EcranLivrable id={5} type="research_analyst_sds_document" brLivrableId={null} />
          </StudioContext.Provider>
        </MemoryRouter>
      )}
      {quelle === 'consentement' && (
        <OpusConsentDialog onDecide={() => {}} onCancel={() => {}} estimation={{
          requis: true, modele: new URLSearchParams(window.location.search).get('modele'), modele_repli: 'claude-sonnet-5-6', deux_temps: true,
          agents_opus: ['marcus'], agents_premier_temps: [], parts_agents: {}, credits_agents_estimes: 0, credits_reserve_juge: 0, credits_estimes: 0,
          credits_repli_estimes: 0, agents_second_temps: ['marcus'], credits_par_uc: 33, credits_repli_par_uc: 10, reserve_juge_second_temps: 0,
          executions_mesurees: [], texte_version: 'v', raison: '' } as OpusEstimate} />
      )}
      {quelle === 'revue_cas' && <VuePorte />}
      {quelle === 'atelier_cas' && <VueAtelierCas />}
      {quelle === 'bascule' && (
        <div className="w-[720px] p-4 text-bone">
          <CarteConsentementOpus executionId={9} onDecision={() => {}} conso={{
            consentement: { decision: 'accepte', modele: 'claude-opus-4-7' }, plafond: 2000, consommes: 1900, reste: 100,
            credits_par_appel: 120, alerte: true, bascule_sonnet: false, supplement_propose: 480, texte_version: 'v',
            agents_bascule: ['olivia', 'emma', 'marcus', 'juge'], agents_bascule_indisponible: null }} />
        </div>
      )}
      {quelle === 'saisie' && <Saisie compacte={false} />}
      {quelle === 'atelier' && <Saisie compacte />}
      {quelle === 'wizard' && (
        <MemoryRouter initialEntries={['/wizard']}>
          <Routes>
            <Route path="/wizard" element={<ProjectWizard />} />
            <Route path="*" element={<Arrivee />} />
          </Routes>
        </MemoryRouter>
      )}
      {quelle === 'detail' && (
        <aside data-testid="panneau-detail" className="w-[340px] p-5 flex flex-col gap-3.5 overflow-y-auto">
          <div className="text-[13px]"><ReadableValue value={DECISION_LONGUE} /></div>
        </aside>
      )}
    </LangProvider>
  </StrictMode>,
);
