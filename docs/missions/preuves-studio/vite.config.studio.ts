// Mission UI-S — Vite à moi sur 127.0.0.1:3023 (non commité ; copie dans docs/missions/preuves-studio).
// /api/studio/executions → mon backend 8023 (nouvelles routes de la mission, depuis ce worktree) ;
// tout le reste de /api → dh-ui-backend 8022 (environnement de test partagé, non redémarré).
import { defineConfig, mergeConfig } from 'vite';
import base from './vite.config';

export default mergeConfig(base, defineConfig({
  server: {
    host: '127.0.0.1',
    port: 3023,
    strictPort: true,
    proxy: {
      '/api/studio/executions': { target: 'http://127.0.0.1:8023', changeOrigin: true },
      // Capture @mention : le chat de l'exécution 193 (compte de test) passe par 8023,
      // lancé avec DH_OPENUI_CHAT=1 (Sophie et Marcus répondent par un écran, sur Bolt).
      '^/api/pm-orchestrator/executions/193/chat': { target: 'http://127.0.0.1:8023', changeOrigin: true },
      '/api': { target: 'http://127.0.0.1:8022', changeOrigin: true },
    },
  },
}));
