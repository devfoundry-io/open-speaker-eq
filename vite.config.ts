import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import fs from 'fs';
import path from 'path';
import { defineConfig } from 'vite';

const MIME_TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.txt': 'text/plain; charset=utf-8',
};

export default defineConfig(() => {
  return {
    plugins: [
      react(),
      tailwindcss(),
      {
        name: 'serve-vanilla-web-pwa-assets',
        configureServer(server) {
          server.middlewares.use((req, res, next) => {
            const rawUrl = (req.url || '/').split('?')[0];
            // Never intercept root HTML, Vite internal URLs, TypeScript src modules, or backend API routes.
            if (
              rawUrl === '/' ||
              rawUrl === '/index.html' ||
              rawUrl.startsWith('/api/') ||
              rawUrl.startsWith('/src/') ||
              rawUrl.startsWith('/@') ||
              rawUrl.startsWith('/node_modules/')
            ) {
              next();
              return;
            }

            const webPwaDir = path.resolve(__dirname, 'web-pwa');
            const dataDir = path.resolve(__dirname, 'data');

            let filePath: string | null = null;
            if (rawUrl.startsWith('/data/')) {
              const candidate = path.resolve(dataDir, rawUrl.replace('/data/', ''));
              if (candidate.startsWith(dataDir) && fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
                filePath = candidate;
              }
            } else {
              const rel = rawUrl.replace(/^\/+/, '').replace(/^web-pwa\//, '');
              const candidate = path.resolve(webPwaDir, rel);
              if (candidate.startsWith(webPwaDir) && fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
                filePath = candidate;
              }
            }

            if (filePath) {
              const ext = path.extname(filePath).toLowerCase();
              res.setHeader('Content-Type', MIME_TYPES[ext] || 'application/octet-stream');
              res.end(fs.readFileSync(filePath));
              return;
            }
            next();
          });
        },
      },
      {
        name: 'copy-web-pwa-assets-and-data',
        apply: 'build',
        closeBundle(error?: Error): void {
          if (error) {
            return;
          }
          const distDir = path.resolve(__dirname, 'dist');
          const webPwaDir = path.resolve(__dirname, 'web-pwa');
          const distWebPwaDir = path.join(distDir, 'web-pwa');
          const dataDir = path.resolve(__dirname, 'data');
          const staticEntries = ['css', 'js', 'icons', 'manifest.json', 'sw.js'];
          for (const entry of staticEntries) {
            const srcPath = path.join(webPwaDir, entry);
            const destPath = path.join(distDir, entry);
            const destPrefixedPath = path.join(distWebPwaDir, entry);
            if (fs.existsSync(distDir) && fs.existsSync(srcPath)) {
              fs.rmSync(destPath, { recursive: true, force: true });
              fs.cpSync(srcPath, destPath, { recursive: true, force: true });
              fs.mkdirSync(distWebPwaDir, { recursive: true });
              fs.rmSync(destPrefixedPath, { recursive: true, force: true });
              fs.cpSync(srcPath, destPrefixedPath, { recursive: true, force: true });
            }
          }
          if (fs.existsSync(distDir) && fs.existsSync(dataDir)) {
            const destData = path.join(distDir, 'data');
            fs.rmSync(destData, { recursive: true, force: true });
            fs.cpSync(dataDir, destData, { recursive: true, force: true });
          }
        },
      },
    ],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, '.'),
      },
    },
    server: {
      hmr: process.env.DISABLE_HMR !== 'true',
      watch: process.env.DISABLE_HMR === 'true' ? null : {},
    },
  };
});
