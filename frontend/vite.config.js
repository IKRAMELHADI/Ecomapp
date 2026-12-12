import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const { CATALOG_API_TARGET = 'http://127.0.0.1:8000' } = loadEnv(mode, process.cwd(), 'CATALOG_')
  const proxy = { '/graphql': { target: CATALOG_API_TARGET, changeOrigin: true } }
  return {
    server: { host: '127.0.0.1', strictPort: true, proxy },
    preview: { host: '127.0.0.1', strictPort: true, proxy },
  }
})
