import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'ROOMLY_');
  const django = env.ROOMLY_DJANGO_URL || 'http://127.0.0.1:8000';
  // Django compares the browser's Origin against the incoming Host for CSRF.
  const target = { target: django, changeOrigin: false };
  const proxy = { '/api': target, '/admin': target, '/static': target };

  return {
    plugins: [react()],
    server: { proxy },
    preview: { proxy },
  };
});
