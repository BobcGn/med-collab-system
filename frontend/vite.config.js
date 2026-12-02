import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  // The production build is served under /medcollab/ (nginx/Docker).
  // The dev server serves from the root so /login works directly and
  // Vite does not show its "public base URL" fallback page.
  const isDevelopment = mode === 'development'

  return {
    base: isDevelopment ? '/' : '/medcollab/',
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      open: '/login',
    },
    preview: {
      host: '127.0.0.1',
      port: 4173,
      strictPort: true,
      open: '/medcollab/login',
    },
  }
})
