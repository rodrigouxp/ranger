import type { NextConfig } from "next";

// endereço da API Flask (analyze-repo/api.py)
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

// npm run build:app gera a interface em arquivos estáticos (pasta out/), que a própria API serve:
// assim o app abre com um clique, sem Node.js na máquina de quem apresenta.
const EXPORT = process.env.npm_lifecycle_event === "build:app" || process.env.EXPORT === "1";

const nextConfig: NextConfig = {
  ...(EXPORT
    ? { output: "export" }
    : {
        // em desenvolvimento, /api/* vai para a API Flask: o navegador fala só com o Next, sem CORS
        async rewrites() {
          return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
        },
      }),
  experimental: {
    agentFeedback: true,
  },
  // a exportação estática ainda não aceita estas duas opções: ficam só no modo com servidor
  cacheComponents: !EXPORT,
  partialPrefetching: !EXPORT,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
