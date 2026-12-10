# Imagem da versão online do Ranger (Render). Dois estágios:
# 1) compila a interface Next.js em arquivos estáticos; 2) roda a API Flask, que serve a interface e os agentes.

FROM node:22-slim AS front
WORKDIR /app/detector-front
COPY detector-front/package.json detector-front/package-lock.json ./
RUN npm ci
COPY detector-front/ ./
RUN npm run build:app

FROM python:3.12-slim
# git: a API baixa os repositórios do GitHub com git clone
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY analyze-repo/requirements.txt analyze-repo/
RUN pip install --no-cache-dir -r analyze-repo/requirements.txt gunicorn
COPY analyze-repo/ analyze-repo/
COPY --from=front /app/detector-front/out detector-front/out
WORKDIR /app/analyze-repo
# LUPA_ONLINE: só GitHub, sem janela de pastas; cada pessoa usa a própria chave da Groq (fica no navegador dela)
ENV LUPA_ONLINE=1 PYTHONUNBUFFERED=1 PORT=8000
# 1 processo só: as análises em andamento ficam na memória dele; as threads atendem várias pessoas ao mesmo tempo
CMD gunicorn --workers 1 --threads 8 --timeout 120 --bind 0.0.0.0:$PORT api:app
