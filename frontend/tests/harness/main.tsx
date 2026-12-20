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
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import ProjectWizard from '../../src/pages/ProjectWizard';
import { StudioContext, type ContexteStudio } from '../../src/studio/commun';
import '../../src/index.css';

const quelle = new URLSearchParams(window.location.search).get('vue') ?? 'studio';

// Aucun backend ici : toute requete rend une reponse vide, comme une fenetre
// ouverte sur une execution qui n'a encore rien produit. Vue `wizard` exceptée :
// ses requêtes sont interceptées par Playwright (`page.route`), qui les compte.
if (quelle !== 'wizard') {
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
