/**
 * Mission UI-S — données de l'écran de conversation.
 *
 * Routes existantes (inchangées) : progression, livrables, use cases, projet,
 * métriques, historique et envoi du chat (`/api/pm-orchestrator/executions/{id}/chat`).
 * Routes nouvelles de la mission (`/api/studio/executions/{id}/…`) : activité,
 * consommation Opus, consentement complémentaire.
 *
 * Une source muette n'est pas un zéro : chaque erreur de lecture est gardée et
 * affichée (règle 6). Rien n'est écrit ici, sauf par les actions explicites du
 * client (message, réponse à un écran, consentement).
 */
import { useCallback, useEffect, useState } from 'react';
import { api } from '../services/api';
import { useExecutionStream, type ExecutionProgress } from '../hooks/useExecutionStream';
import { STUDIO_ENSEMBLE } from '../lib/agents';
import { asText, unwrap, type JsonObject } from '../components/deliverables/json';
import type { Activite } from './logique/activite';
import type { ConsommationOpus } from './logique/consentement';
import type { MessageFil, LivrableBref } from './logique/fil';
import type { RevueAtelier } from './logique/atelier';

export interface Projet { id: number; name: string; description?: string | null; business_requirements?: string | null }
export interface Apercu { id: number; deliverable_type: string; created_at: string | null; content_size?: number }

const TERMINAUX = new Set(['completed', 'failed', 'cancelled']);
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function enDirect(progress: ExecutionProgress | null): boolean {
  const s = (progress?.status || '').toLowerCase();
  return !!progress && !TERMINAUX.has(s) && !s.startsWith('waiting_');
}

/** Lecture immédiate, puis toutes les `ms` tant que l'exécution est en direct. */
function useSondage(actif: boolean, ms: number, f: () => void) {
  useEffect(() => {
    f();
    if (!actif) return;
    const t = setInterval(f, ms);
    return () => clearInterval(t);
  }, [actif, ms, f]);
}

export function useStudio(executionId: number) {
  const flux = useExecutionStream(executionId);
  const { progress } = flux;
  const live = enDirect(progress);
  const [activite, setActivite] = useState<Activite | null>(null);
  const [apercus, setApercus] = useState<Apercu[]>([]);
  const [projet, setProjet] = useState<Projet | null>(null);
  const [credits, setCredits] = useState<number | null>(null);
  const [conso, setConso] = useState<ConsommationOpus | null>(null);
  const [messages, setMessages] = useState<MessageFil[]>([]);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const noter = useCallback((cle: string, e: unknown) => setErreurs((x) => ({ ...x, [cle]: msg(e) })), []);
  const effacer = useCallback((cle: string) => setErreurs((x) => {
    if (!(cle in x)) return x;
    const y = { ...x };
    delete y[cle];
    return y;
  }), []);

  const lireActivite = useCallback(() => {
    api.get(`/api/studio/executions/${executionId}/activite`)
      .then((d: Activite) => { setActivite(d); effacer('activite'); })
      .catch((e: unknown) => noter('activite', e));
  }, [executionId, noter, effacer]);
  const lireApercus = useCallback(() => {
    api.get(`/api/deliverables/executions/${executionId}/previews`)
      .then((d: Apercu[] | { deliverables?: Apercu[] }) => {
        setApercus(Array.isArray(d) ? d : d?.deliverables || []);
        effacer('livrables');
      })
      .catch((e: unknown) => noter('livrables', e));
  }, [executionId, noter, effacer]);
  const lireCompteurs = useCallback(() => {
    api.get(`/api/pm-orchestrator/executions/${executionId}/metrics`)
      .then((d: { totals?: { credits?: number } }) => { setCredits(d?.totals?.credits ?? null); effacer('credits'); })
      .catch((e: unknown) => noter('credits', e));
    api.get(`/api/studio/executions/${executionId}/consommation-opus`)
      .then((d: ConsommationOpus) => { setConso(d); effacer('consommation'); })
      .catch((e: unknown) => noter('consommation', e));
  }, [executionId, noter, effacer]);

  const chargerMessages = useCallback(async (): Promise<MessageFil[]> => {
    const lots = await Promise.all(STUDIO_ENSEMBLE.map((a) =>
      api.get(`/api/pm-orchestrator/executions/${executionId}/chat/history?agent_id=${a.id}`)
        .then((d: { messages?: Record<string, unknown>[] }) => (d?.messages || []).map((m): MessageFil => ({
          id: m.id as number | undefined,
          role: m.role === 'user' ? 'user' : 'assistant',
          agent: a.id,
          contenu: asText(m.content),
          at: (m.timestamp as string) || null,
          format: m.format as string | undefined,
          reponseUi: (m.reponse_ui as { message?: string } | null)?.message ?? null,
          reponseContexte: (m.reponse_ui as { context?: unknown } | null)?.context ?? null,
          contexte: m.context ?? null,
          proposition: (m.proposition as MessageFil['proposition']) ?? null,
        })))
        .catch((e: unknown) => { noter(`historique ${a.name.fr}`, e); return [] as MessageFil[]; })));
    return lots.flat();
  }, [executionId, noter]);
  const lireMessages = useCallback(() => chargerMessages().then(setMessages), [chargerMessages]);

  useSondage(live, 5000, lireActivite);
  useSondage(live, 10000, lireApercus);
  useSondage(live, 15000, lireCompteurs);
  useEffect(() => {
    let annule = false;
    chargerMessages().then((l) => { if (!annule) setMessages(l); });
    return () => { annule = true; };
  }, [chargerMessages]);
  // Une porte ou la fin arrête le sondage : une dernière lecture fixe l'état.
  const statut = progress?.status;
  useEffect(() => {
    if (!statut) return;
    lireActivite();
    lireApercus();
    lireCompteurs();
  }, [statut, lireActivite, lireApercus, lireCompteurs]);

  const projectId = progress?.project_id;
  useEffect(() => {
    if (!projectId) return;
    api.get(`/api/projects/${projectId}`)
      .then((p: Projet) => setProjet(p))
      .catch((e: unknown) => noter('projet', e));
  }, [projectId, noter]);

  const livrables: LivrableBref[] = apercus.map((a) => ({ id: a.id, type: a.deliverable_type, at: a.created_at }));

  return {
    ...flux, live, activite, apercus, livrables, projet, credits, conso, messages, setMessages,
    erreurs, lireMessages, lireCompteurs, lireActivite,
  };
}

/** Contenu JSON d'un livrable (`GET /api/deliverables/{id}`), mis en cache par identifiant. */
const cache = new Map<number, Promise<JsonObject | null>>();
export function lireLivrable(id: number): Promise<JsonObject | null> {
  let p = cache.get(id);
  if (!p) {
    p = api.get(`/api/deliverables/${id}`).then((r: unknown) => {
      const brut = typeof r === 'string' ? r : asText((r as { content?: unknown })?.content);
      let parsed: unknown = null;
      try { parsed = JSON.parse(brut); } catch { parsed = null; }
      const { data } = unwrap(parsed);
      return data;
    });
    p.catch(() => cache.delete(id));
    cache.set(id, p);
  }
  return p;
}

export function useLivrable(id: number | null) {
  const [etat, setEtat] = useState<{ data: JsonObject | null; erreur: string | null; charge: boolean }>({ data: null, erreur: null, charge: false });
  useEffect(() => {
    if (id === null) return;
    let annule = false;
    lireLivrable(id)
      .then((data) => { if (!annule) setEtat({ data, erreur: null, charge: true }); })
      .catch((e: unknown) => { if (!annule) setEtat({ data: null, erreur: msg(e), charge: true }); });
    return () => { annule = true; };
  }, [id]);
  return etat;
}

/**
 * Mission plateforme Fontanel (§4) — revue de l'atelier : gestes rangés côté serveur pour la porte
 * d'architecture (`/api/pm-orchestrator/execute/{id}/revue-atelier`). Écrit seulement par un geste
 * explicite du client ; une erreur (porte fermée, décision inconnue) est gardée et montrée.
 */
export function useRevueAtelier(executionId: number, actif: boolean) {
  const [revue, setRevue] = useState<RevueAtelier | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const base = `/api/pm-orchestrator/execute/${executionId}/revue-atelier`;
  const relire = useCallback(() => {
    if (!actif) return;
    api.get(base).then((d: RevueAtelier) => { setRevue(d); setErreur(null); }).catch((e: unknown) => setErreur(msg(e)));
  }, [base, actif]);
  useEffect(() => { relire(); }, [relire]);
  const ecrire = useCallback(async (f: () => Promise<RevueAtelier>) => {
    setEnvoi(true);
    try { setRevue(await f()); setErreur(null); return true; } catch (e) { setErreur(msg(e)); relire(); return false; } finally { setEnvoi(false); }
  }, [relire]);
  const poser = useCallback((id: string, corps: { statut: 'ok' | 'a_modifier'; commentaire: string | null }) =>
    ecrire(() => api.put(`${base}/${encodeURIComponent(id)}`, corps)), [base, ecrire]);
  const retirer = useCallback((id: string) => ecrire(() => api.delete(`${base}/${encodeURIComponent(id)}`)), [base, ecrire]);
  return { revue, erreur, envoi, poser, retirer, relire };
}
