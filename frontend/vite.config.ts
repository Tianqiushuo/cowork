import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const chatEmbedMessage = path.resolve(
  __dirname,
  'src/lib/chat-embed-protocol/Message.tsx',
);
const chatEmbedBuilder = path.resolve(
  __dirname,
  'src/lib/chat-embed-protocol/ResponseBuilder.ts',
);

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [
      {
        find: /[/\\]node_modules[/\\]@agentscope-ai[/\\]chat[/\\]lib[/\\]AgentScopeRuntimeWebUI[/\\]core[/\\]AgentScopeRuntime[/\\]Response[/\\]Message\.js$/,
        replacement: chatEmbedMessage,
      },
      {
        find: /[/\\]node_modules[/\\]@agentscope-ai[/\\]chat[/\\]lib[/\\]AgentScopeRuntimeWebUI[/\\]core[/\\]AgentScopeRuntime[/\\]Response[/\\]Builder\.js$/,
        replacement: chatEmbedBuilder,
      },
      { find: '@', replacement: path.resolve(__dirname, 'src') },
    ],
  },
  optimizeDeps: {
    // 避免预构建绕过 resolve.alias，导致自定义 Message / Builder 未生效
    exclude: ['@agentscope-ai/chat'],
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
