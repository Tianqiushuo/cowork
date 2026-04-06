import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const chatEmbedMessage = path.resolve(
  __dirname,
  'src/lib/chat-embed-protocol/Message.tsx',
);

/** 强制替换 Card → ./Message：仅靠 resolve.alias 时，预构建/解析顺序可能导致仍打进旧 Message。 */
function forceChatEmbedMessage(): Plugin {
  return {
    name: 'force-chat-embed-message',
    enforce: 'pre',
    resolveId(source, importer) {
      const src = source.replace(/\\/g, '/');
      if (src.includes('\0')) return null;
      if (
        src.endsWith('/AgentScopeRuntime/Response/Message.js') ||
        (src.endsWith('/Response/Message.js') &&
          src.includes('@agentscope-ai/chat'))
      ) {
        return chatEmbedMessage;
      }
      if (!importer) return null;
      const imp = importer.replace(/\\/g, '/');
      if (
        imp.includes('/AgentScopeRuntime/Response/Card.') &&
        (source === './Message' || source === 'Message')
      ) {
        return chatEmbedMessage;
      }
      return null;
    },
  };
}

export default defineConfig({
  plugins: [forceChatEmbedMessage(), react()],
  /**
   * 勿预打包 @agentscope-ai/chat：否则 Message.js 会被打进 .vite/deps/chunk，
   * 不会走下方 alias，[[iframe:...]] 嵌入协议永远不生效。
   */
  optimizeDeps: {
    exclude: ['@agentscope-ai/chat'],
  },
  resolve: {
    alias: [
      {
        find: /[/\\]node_modules[/\\]@agentscope-ai[/\\]chat[/\\]lib[/\\]AgentScopeRuntimeWebUI[/\\]core[/\\]AgentScopeRuntime[/\\]Response[/\\]Message\.js$/,
        replacement: chatEmbedMessage,
      },
      { find: '@', replacement: path.resolve(__dirname, 'src') },
    ],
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
