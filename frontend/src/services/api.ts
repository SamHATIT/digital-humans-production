/**
 * API Service - Centralized API calls using native fetch
 */
import { corpsReprise, type NombreCas } from '../lib/casParExigence';
import { parseApiError } from '../lib/apiContracts';
import { renvoieVersLogin } from '../lib/authRedirect.ts';
import { avecNavigationInterne } from '../lib/navigationDocument.ts';
import type { Annotation as ReviewAnnotation } from '../components/deliverables/reviewState';
import { buildStartBody, type OpusChoice, type OpusEstimate } from '../lib/opusConsent.ts';

const API_URL = import.meta.env.VITE_API_URL || '';

// LOT-F — cla:SEC-02 / ope:SEC-05.
// Le frontend posait ici un cookie `token` lisible en JS (pas de HttpOnly),
// miroir du JWT, pour que nginx `auth_request` puisse valider /admin/docs/.
// Un cookie posé par `document.cookie` ne peut PAS être HttpOnly : il était
// donc exfiltrable par n'importe quelle XSS, au même titre que localStorage,
// tout en élargissant la surface (envoyé sur `path=/`, donc sur chaque asset).
// La pose est supprimée. `clearTokenCookie` est conservé et toujours appelé
// au logout et sur 401, pour purger les cookies déjà déposés sur les
// navigateurs des utilisateurs existants.
// ⚠ Conséquence assumée, à reprendre côté backend : tant que le serveur
// n'émet pas lui-même le cookie HttpOnly au login, l'`auth_request` nginx de
// /admin/docs/ n'a plus de cookie à valider. Voir le rapport LOT-F.
function clearTokenCookie() {
  document.cookie = 'token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
}


// Helper function for API calls
async function apiCall(endpoint: string, options: RequestInit = {}) {
  const token = localStorage.getItem('token');
  
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(token && { Authorization: `Bearer ${token}` }),
    ...options.headers,
  };

  const response = await fetch(`${API_URL}${endpoint}`, {
    ...options,
    headers,
  });

  // F1.8 (05/12/2026) : un 401 sur la route de connexion veut dire « identifiants
  // incorrects » ; il remonte en ApiError (status 401) jusqu'à la page. Seul un
  // 401 sur une route authentifiée est une session expirée.
  if (renvoieVersLogin(endpoint, response.status)) {
    localStorage.removeItem('token');
    clearTokenCookie();
    window.location.href = '/login';
    throw new Error('Unauthorized');
  }

  if (!response.ok) {
    // PROD-10 : `new Error(error.detail)` sur un detail objet donnait
    // « [object Object] » et perdait le code, le palier requis et l'URL
    // d'upgrade. `parseApiError` les conserve.
    const corps = await response.json().catch(() => null);
    throw parseApiError(response.status, corps);
  }

  // PROD-10 : une reponse sans corps (204 No Content sur une suppression
  // reussie, ou 205) faisait jeter `json()` — l'interface annoncait un echec
  // apres une suppression bien effectuee.
  if (response.status === 204 || response.status === 205) return null;
  const longueur = response.headers.get('content-length');
  if (longueur === '0') return null;

  const type = response.headers.get('content-type') || '';
  if (type && !type.includes('json')) {
    const texte = await response.text();
    return texte ? { raw: texte } : null;
  }

  return response.json().catch(() => null);
}

// ============ ACCÈS AUTHENTIFIÉ AUX FICHIERS (kim:SEC-07) ============

/**
 * Ces deux helpers remplacent les `window.open('...?token=' + jwt)` qui
 * parsemaient les pages. Le JWT partait en query string : il se retrouvait
 * dans les access logs nginx, les logs applicatifs et l'historique du
 * navigateur, et restait rejouable 24 h (ACCESS_TOKEN_EXPIRE_MINUTES=1440).
 *
 * Les routes visées acceptent déjà l'en-tête `Authorization` : elles dépendent
 * de `get_current_user_from_token_or_header`, qui essaie l'en-tête AVANT le
 * paramètre de requête. Aucune modification backend n'est donc requise.
 */
async function fetchAuthenticatedBlob(endpoint: string): Promise<Blob> {
  const token = localStorage.getItem('token');
  const response = await fetch(`${API_URL}${endpoint}`, {
    headers: { ...(token && { Authorization: `Bearer ${token}` }) },
  });

  if (!response.ok) {
    if (response.status === 401) {
      localStorage.removeItem('token');
      clearTokenCookie();
      window.location.href = '/login';
    }
    throw new Error(`Request failed (${response.status})`);
  }

  return response.blob();
}

/**
 * Affiche une ressource protégée *inline* (SDS HTML) dans une visionneuse
 * **cloisonnée**.
 *
 * SEC-10 (audit du 06/09, vague 1 / file A). Cette fonction ouvrait le
 * contenu en document de premier niveau via `window.open` + `blob:` — donc
 * dans l'origine du Studio, où un script issu du livrable lit
 * `localStorage.token` et appelle les API au nom du lecteur. Le contenu est
 * désormais assaini côté serveur, mais on ne s'en remet pas à une seule
 * barrière : il est affiché dans une `iframe` `sandbox` **sans**
 * `allow-same-origin`, donc dans une origine opaque, qui n'a accès ni au
 * `localStorage` ni aux cookies du Studio (F1.7(c), 05/12/2026 : les scripts
 * du SDS — impression, Mermaid, accordéons — y sont autorisés). La CSP posée par la réponse API ne suffirait pas ici : recréer un
 * document `blob:` la perdrait.
 */
async function openAuthenticated(endpoint: string): Promise<void> {
  const blob = await fetchAuthenticatedBlob(endpoint);
  const contenu = await blob.text();

  const fond = document.createElement('div');
  fond.setAttribute('role', 'dialog');
  fond.setAttribute('aria-modal', 'true');
  fond.style.cssText =
    'position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.6);' +
    'display:flex;flex-direction:column;padding:2rem;gap:.75rem';

  const fermer = document.createElement('button');
  fermer.type = 'button';
  fermer.textContent = 'Fermer';
  fermer.style.cssText =
    'align-self:flex-end;padding:.5rem 1rem;border-radius:.5rem;border:0;cursor:pointer';

  const cadre = document.createElement('iframe');
  // F1.7(c) (05/12/2026) : `sandbox=""` bloquait tout script — bouton
  // Imprimer · PDF inopérant, diagrammes Mermaid absents, accordéons fermés.
  // `allow-scripts allow-modals` SANS `allow-same-origin` : le document
  // exécute ses scripts et peut ouvrir la boîte d'impression, mais reste dans
  // une origine opaque (SEC-10) — ni `localStorage` ni cookies du Studio, ni
  // accès à la page parente. Ne jamais ajouter `allow-same-origin` ici : avec
  // `allow-scripts` sur un `srcdoc`, le document retrouverait l'origine du
  // Studio (test : test_f1_7c_controle_negatif_l_origine_reste_opaque).
  cadre.setAttribute('sandbox', 'allow-scripts allow-modals');
  cadre.setAttribute('referrerpolicy', 'no-referrer');
  cadre.srcdoc = avecNavigationInterne(contenu); // sommaire : voir lib/navigationDocument.ts
  cadre.style.cssText = 'flex:1;width:100%;border:0;border-radius:.5rem;background:#fff';

  const retirer = () => {
    document.removeEventListener('keydown', surTouche);
    fond.remove();
  };
  const surTouche = (evenement: KeyboardEvent) => {
    if (evenement.key === 'Escape') retirer();
  };

  fermer.addEventListener('click', retirer);
  fond.addEventListener('click', (evenement) => {
    if (evenement.target === fond) retirer();
  });
  document.addEventListener('keydown', surTouche);

  fond.append(fermer, cadre);
  document.body.appendChild(fond);
  fermer.focus();
}

/**
 * Télécharge une ressource protégée servie en `Content-Disposition:
 * attachment` (export CSV des BR, .docx d'une version de SDS). On passe par
 * un lien `download` afin de conserver un nom de fichier lisible, que l'URL
 * `blob:` ne porte pas.
 */
async function downloadAuthenticated(endpoint: string, filename: string): Promise<void> {
  const blob = await fetchAuthenticatedBlob(endpoint);
  const blobUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
}

/**
 * POST authentifié dont la réponse est un FLUX (SSE sur POST), rendu brut à
 * l'appelant pour qu'il le consomme via `response.body.getReader()`.
 *
 * `apiCall` ne convient pas ici : il fait `return response.json()`, ce qui
 * consommerait le corps d'un coup et ferait perdre tout l'intérêt du flux.
 * On reproduit donc juste ce qu'il fait d'utile — en-tête `Authorization` et
 * traitement du 401 — puis on rend la `Response` intacte.
 */
async function streamAuthenticated(endpoint: string, body?: unknown): Promise<Response> {
  const token = localStorage.getItem('token');

  const response = await fetch(`${API_URL}${endpoint}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (response.status === 401) {
    localStorage.removeItem('token');
    clearTokenCookie();
    window.location.href = '/login';
    throw new Error('Unauthorized');
  }

  if (!response.ok) {
    const corps = await response.json().catch(() => null);
    throw parseApiError(response.status, corps);
  }

  return response;
}

export const files = { openAuthenticated, downloadAuthenticated };
export const stream = { post: streamAuthenticated };

// ==================== TIERS (vague B, lot B7 — D9) ====================
// Source unique des tiers : la table `tier_config`, servie par cet
// endpoint public (pas de jeton requis, monté sous /api/subscription).
// Pricing.tsx ne doit plus jamais coder un prix ou un nombre de crédits en
// dur — il lit ce endpoint. Voir `app/api/routes/subscription.py` et
// `app/services/tier_config_service.py`.
export interface PublicTier {
  tier: string;
  name: string;
  price_eur_monthly: number | null;
  monthly_credits: number | null;
  daily_credits_cap: number | null;
  credits: number | null;
  credits_period: 'day' | 'month' | null;
  description: string | null;
  features: Record<string, boolean | number | null>;
  limitations: string[];
}

export const publicTiers = {
  list: async (): Promise<{ tiers: PublicTier[] }> => {
    return apiCall('/api/subscription/tiers', { method: 'GET' });
  },
};

// ==================== AUTH ====================

export const auth = {
  login: async (email: string, password: string) => {
    const data = await apiCall('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    
    if (data.access_token) {
      localStorage.setItem('token', data.access_token);
    }
    return data;
  },

  logout: () => {
    localStorage.removeItem('token');
    clearTokenCookie();
    window.location.href = '/login';
  },

  getCurrentUser: async () => {
    return apiCall('/api/auth/me', { method: 'GET' });
  },

  // RGPD (vague B / lot B3) — version des CGV/politique de confidentialite
  // couverte par le consentement envoye ci-dessous. Doit correspondre EXACTEMENT
  // a CURRENT_TERMS_VERSION cote backend (backend/app/api/routes/auth.py) :
  // le backend refuse (400) toute version differente plutot que d'en deduire
  // silencieusement "la version actuelle".
  CGV_VERSION: '2026-08-30', // = CURRENT_TERMS_VERSION cote backend (date de publication)

  register: async (
    email: string,
    name: string,
    password: string,
    requestedTier?: string,
    consentCgv?: boolean,
  ) => {
    // ⚠️ Legacy single-step signup. Kept for back-compat — new UI uses
    // signupRequest + signupConfirm instead (ONBOARDING-002).
    return apiCall('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        email,
        name,
        password,
        ...(requestedTier ? { requested_tier: requestedTier } : {}),
        consent_cgv: !!consentCgv,
        consent_version: auth.CGV_VERSION,
      }),
    });
  },

  signupRequest: async (
    email: string,
    name: string,
    password: string,
    requestedTier?: string,
    lang?: string,
    consentCgv?: boolean,
  ) => {
    // ONBOARDING-002 — step 1: send the verification email. No account yet.
    // RGPD (lot B3) — consent_cgv/consent_version travel here: this is the
    // form where the checkbox actually lives (SignupPage.tsx). The backend
    // rejects with 400 if consent_cgv is missing/false, or if the version
    // doesn't match what it currently serves.
    return apiCall('/api/auth/signup-request', {
      method: 'POST',
      body: JSON.stringify({
        email,
        name,
        password,
        ...(requestedTier ? { requested_tier: requestedTier } : {}),
        ...(lang ? { lang } : {}),
        consent_cgv: !!consentCgv,
        consent_version: auth.CGV_VERSION,
      }),
    });
  },

  // 15/11/2026 — mot de passe oublie : demande (reponse identique que le
  // compte existe ou non) puis confirmation avec le jeton recu par e-mail.
  passwordResetRequest: async (email: string, lang?: string) => {
    return apiCall('/api/auth/password-reset-request', {
      method: 'POST',
      body: JSON.stringify({ email, ...(lang ? { lang } : {}) }),
    });
  },

  passwordResetConfirm: async (token: string, password: string) => {
    return apiCall('/api/auth/password-reset-confirm', {
      method: 'POST',
      body: JSON.stringify({ token, password }),
    });
  },

  signupConfirm: async (token: string) => {
    // ONBOARDING-002 — step 2: redeem the token, get an access token back.
    return apiCall('/api/auth/signup-confirm', {
      method: 'POST',
      body: JSON.stringify({ token }),
    });
  },
};

// ==================== PROJECTS ====================

export const projects = {
  create: async (data: any) => {
    return apiCall('/api/pm-orchestrator/projects', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  list: async (skip = 0, limit = 50, status?: string) => {
    const params = new URLSearchParams({ skip: String(skip), limit: String(limit) });
    if (status) params.append('status', status);
    return apiCall(`/api/pm-orchestrator/projects?${params}`, { method: 'GET' });
  },

  get: async (projectId: number) => {
    return apiCall(`/api/pm-orchestrator/projects/${projectId}`, { method: 'GET' });
  },

  update: async (projectId: number, data: any) => {
    return apiCall(`/api/pm-orchestrator/projects/${projectId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  },

  delete: async (projectId: number) => {
    return apiCall(`/api/pm-orchestrator/projects/${projectId}`, { method: 'DELETE' });
  },

  getDashboardStats: async () => {
    return apiCall('/api/pm-orchestrator/dashboard/stats', { method: 'GET' });
  },

  updateStatus: async (projectId: number, status: string) => {
    return apiCall(`/api/projects/${projectId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
  },

  // P2-Full: Validation gates configuration
  getValidationGates: async (projectId: number) => {
    return apiCall(`/api/pm-orchestrator/projects/${projectId}/validation-gates`, {
      method: 'GET',
    });
  },

  updateValidationGates: async (projectId: number, gates: Record<string, boolean>) => {
    return apiCall(`/api/pm-orchestrator/projects/${projectId}/validation-gates`, {
      method: 'PUT',
      body: JSON.stringify(gates),
    });
  },
};

// ==================== EXECUTIONS ====================

export const executions = {
  // GL-22 : `choice` porte la décision de l'écran de consentement Opus ; sans
  // elle, un lancement Pro où Marcus serait servi par Opus est refusé (409).
  start: async (projectId: number, selectedAgents: string[], choice?: OpusChoice) => {
    return apiCall('/api/pm-orchestrator/execute', {
      method: 'POST',
      body: JSON.stringify(buildStartBody(projectId, selectedAgents, choice)),
    });
  },

  // GL-22 : coût estimé en crédits avant tout appel Opus.
  opusEstimate: async (): Promise<OpusEstimate> => {
    return apiCall('/api/pm-orchestrator/execute/opus-estimate', { method: 'GET' });
  },

  getProgress: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/progress`, { 
      method: 'GET' 
    });
  },

  getDetailedProgress: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/detailed-progress`, {
      method: 'GET',
    });
  },

  getResult: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/result`, { 
      method: 'GET' 
    });
  },

  // LOT-F — `getResultFile()` (export .docx legacy) est supprimé : aucun
  // appelant dans le frontend, et il fabriquait une URL portant le JWT.

  /**
   * Ouvre le SDS rendu (Jinja2, DB-driven) dans un nouvel onglet.
   * Remplace l'ancien `getSdsHtmlUrl()`, qui retournait une URL contenant le
   * JWT en query string (kim:SEC-07). Le jeton part désormais dans l'en-tête
   * `Authorization` et n'apparaît plus nulle part dans l'URL.
   * La page rendue porte son propre bouton PRINT · PDF.
   */
  openSdsHtml: (executionId: number | string) =>
    openAuthenticated(`/api/pm-orchestrator/execute/${executionId}/sds-html`),

  // H12: Resume execution with optional action (architecture validation)
  // UI lot A / A3 : `annotations` = retour élément par élément, relu par
  // l'agent relancé (Olivia après les BR, Marcus après l'architecture).
  // S7 : `casParExigence` = 1, 2 ou 3, seulement à la validation des exigences.
  resume: async (executionId: number, action?: string, annotations?: ReviewAnnotation[], casParExigence?: NombreCas | null) => {
    const body = corpsReprise(action, annotations, casParExigence);
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/resume`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  // ORCH-04: Retry failed execution
  retry: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/retry`, {
      method: 'POST',
    });
  },

  // 23/12/2026 (Sam) : relancer un SDS terminé à partir du WBS (WBS, experts, SDS).
  relancerWbs: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/relancer-wbs`, {
      method: 'POST',
    });
  },

  // ORCH-04: Get retry info for failed execution
  getRetryInfo: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/retry-info`, {
      method: 'GET',
    });
  },

  chatWithPM: async (executionId: number, message: string) => {
    return apiCall(`/api/pm-orchestrator/chat/${executionId}`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    });
  },

// I1.4: Get budget/cost status for an execution
  getBudget: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/budget`, {
      method: 'GET',
    });
  },

  // P2-Full: Validation gates
  getValidationGate: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/validation-gate`, {
      method: 'GET',
    });
  },

  submitValidationGate: async (executionId: number, approved: boolean, annotations?: string | ReviewAnnotation[]) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/validation-gate/submit`, {
      method: 'POST',
      body: JSON.stringify({ approved, annotations }),
    });
  },

  getValidationHistory: async (executionId: number) => {
    return apiCall(`/api/pm-orchestrator/execute/${executionId}/validation-history`, {
      method: 'GET',
    });
  },
};

// ==================== GENERIC API ====================

export const api = {
  get: async (endpoint: string) => {
    return apiCall(endpoint, { method: 'GET' });
  },
  
  post: async (endpoint: string, data?: any) => {
    return apiCall(endpoint, {
      method: 'POST',
      body: data ? JSON.stringify(data) : undefined,
    });
  },
  
  put: async (endpoint: string, data?: any) => {
    return apiCall(endpoint, {
      method: 'PUT',
      body: data ? JSON.stringify(data) : undefined,
    });
  },
  
  delete: async (endpoint: string) => {
    return apiCall(endpoint, { method: 'DELETE' });
  },
};

// Export default AFTER api is defined
export default { auth, projects, executions, get: api.get, post: api.post, put: api.put, delete: api.delete };
// ==================== WIZARD ====================

export const wizard = {
  create: async (data: {
    name: string;
    description?: string;
    project_code?: string;
    client_name?: string;
    client_contact_name?: string;
    client_contact_email?: string;
    client_contact_phone?: string;
    start_date?: string;
    end_date?: string;
  }) => {
    return apiCall('/api/wizard/create', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  updateStep: async (projectId: number, step: number, data: any) => {
    return apiCall(`/api/wizard/${projectId}/step/${step}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  },

  getProgress: async (projectId: number) => {
    return apiCall(`/api/wizard/${projectId}/progress`, {
      method: 'GET',
    });
  },

  testSalesforce: async (projectId: number) => {
    return apiCall(`/api/wizard/${projectId}/test/salesforce`, {
      method: 'POST',
    });
  },

  testGit: async (projectId: number) => {
    return apiCall(`/api/wizard/${projectId}/test/git`, {
      method: 'POST',
    });
  },
};

// ==================== DOCUMENTS (P3: RAG Project Isolation) ====================

export const documents = {
  upload: async (projectId: number, file: File, collectionName: string = 'technical') => {
    const token = localStorage.getItem('token');
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(
      `${API_URL}/api/projects/${projectId}/documents?collection_name=${encodeURIComponent(collectionName)}`,
      {
        method: 'POST',
        headers: {
          ...(token && { Authorization: `Bearer ${token}` }),
        },
        body: formData,
      }
    );

    if (response.status === 401) {
      localStorage.removeItem('token');
      window.location.href = '/login';
      throw new Error('Unauthorized');
    }

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Upload failed' }));
      throw new Error(error.detail || 'Upload failed');
    }

    return response.json();
  },

  list: async (projectId: number) => {
    return apiCall(`/api/projects/${projectId}/documents`, { method: 'GET' });
  },

  delete: async (projectId: number, documentId: number) => {
    return apiCall(`/api/projects/${projectId}/documents/${documentId}`, { method: 'DELETE' });
  },
};
