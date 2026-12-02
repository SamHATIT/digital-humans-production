import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      // Lot B UI adaptative : @openuidev/react-lang monterait en développement un inspecteur
      // chargé depuis un CDN (lié au cloud Thesys). Interdit : on le remplace par un module vide.
      '@openuidev/devtools': fileURLToPath(new URL('./src/openui/devtools-stub.ts', import.meta.url)),
    },
  },
  server: {
    host: '0.0.0.0',
  }
})
