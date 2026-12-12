import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const { GATEWAY_API_TARGET = 'http://127.0.0.1:8080', RECOMMENDATIONS_API_TARGET } =
    loadEnv(mode, process.cwd(), ['GATEWAY_', 'RECOMMENDATIONS_'])
  const gateway = { target: GATEWAY_API_TARGET, changeOrigin: true }
  const proxy = { '/graphql': gateway, '/auth': gateway, '/v1': gateway, '/observability': gateway, '/assistant': gateway }
  if (RECOMMENDATIONS_API_TARGET) {
    proxy['/recommendations-api/'] = {
      target: RECOMMENDATIONS_API_TARGET,
      changeOrigin: true,
      rewrite: path => path.replace(/^\/recommendations-api/, ''),
    }
  }
  return {
    server: { host: '127.0.0.1', strictPort: true, proxy },
    preview: { host: '127.0.0.1', strictPort: true, proxy },
  }
})
