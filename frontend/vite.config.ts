import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173 },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        // 按「图表 / 3D / MUI / 其余依赖」分块，避免 react 相关包互相引用形成环
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('echarts') || id.includes('zrender')) return 'charts'
          if (id.includes('/three/')) return 'three'
          if (id.includes('@mui') || id.includes('@emotion')) return 'mui'
          return 'vendor'
        },
      },
    },
  },
})
