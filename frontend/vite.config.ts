import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [{ find: '@', replacement: path.resolve(__dirname, 'src') }],
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: `http://localhost:${process.env.PORT_BACKEND || 8000}`,
        changeOrigin: true,
      },
      // 静态资源代理：/static/sundray-portal/... -> itminio.sangfor.com/sundray-portal/...
      '^/static/': {
        target: 'http://itminio.sangfor.com',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/static\//, '/'),
      },
    },
  },
});
