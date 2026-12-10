import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // In dev the browser calls same-origin /v1/* and Vite forwards it to the backend,
  // so no CORS is needed locally. In production the app calls VITE_API_BASE_URL directly.
  const target = env.VITE_DEV_PROXY_TARGET || 'https://verity-wg3x.onrender.com'

  return {
    plugins: [react(), tailwindcss()],
    test: {
      environment: 'jsdom',
      testTimeout: 20_000, // simulated typing is slow on modest machines
      setupFiles: './src/test/setup.ts',
    },
    server: {
      proxy: {
        '/v1': { target, changeOrigin: true, secure: true },
        '/privacy': { target, changeOrigin: true, secure: true },
      },
    },
  }
})
