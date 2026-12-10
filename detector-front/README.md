# Detector de design patterns: interface

Front em Next.js para a API do detector ([`../analyze-repo/api.py`](../analyze-repo/api.py)). O usuário informa a
pasta de um projeto, escolhe 3 patterns, acompanha a análise e lê o relatório com os diagramas UML.

## Como rodar

1. Suba a API Flask, em `../analyze-repo`: `python api.py` (porta 8000).
2. Aqui: `npm install` e `npm run dev`, e abra http://localhost:3000.

As chamadas a `/api/*` são encaminhadas para a API pelo `rewrites` do [`next.config.ts`](next.config.ts). Se a
API estiver em outro endereço, defina `API_URL` (padrão `http://127.0.0.1:8000`).

O caminho da pasta é lido na máquina da API: absoluto ou relativo a `analyze-repo/`.

## Arquivos

| Arquivo | Papel |
|---|---|
| [`app/page.tsx`](app/page.tsx) | Página: título e o componente `Analyzer` |
| [`app/analyzer.tsx`](app/analyzer.tsx) | Fluxo: pasta → escolha dos patterns → progresso (consulta a cada 3 s) → relatório |
| [`app/report.tsx`](app/report.tsx) | Relatório em Markdown (`react-markdown` + `remark-gfm`) com diagramas `mermaid` |
| [`app/lib/api.ts`](app/lib/api.ts) | Tipos e chamadas da API |
| [`app/globals.css`](app/globals.css) | Tema claro/escuro e estilos do relatório |
