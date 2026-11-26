import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Der Dev-Server läuft im Container hinter dem Nginx-Proxy (TLS, /api → Backend).
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    // Zugriff erfolgt über den FQDN des Proxys, nicht über localhost
    allowedHosts: true,
    // Nur für den direkten Zugriff auf den Dev-Server (z. B. per SSH-Tunnel):
    // hinter dem Nginx-Proxy erreicht /api den Dev-Server gar nicht.
    proxy: {
      '/api': 'http://backend:8000',
    },
  },
});
