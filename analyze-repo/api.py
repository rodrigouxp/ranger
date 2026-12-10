import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).parent
ENV_FILE = HERE / ".env"
load_dotenv(ENV_FILE)

try:   # usa os certificados do Windows: antivírus que intercepta HTTPS quebrava as chamadas à Groq
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

import llm
from analysis import Cancelled, run_analysis
from patterns import CATALOG, PATTERN_NAMES
from repository import Repository

# API da interface. Tudo fica em /api; o resto do endereço serve a interface já compilada (detector-front/out).
#   GET  /api/status            se há chave da Groq e quais modelos estão configurados
#   POST /api/key               grava a chave da Groq no .env
#   POST /api/pick-folder       abre a janela do sistema para escolher uma pasta
#   GET  /api/patterns          catálogo para o usuário escolher
#   POST /api/scan              roda só o scanner (sem LLM) numa pasta local ou URL do GitHub
#   POST /api/jobs              inicia a análise com 1 a 3 patterns
#   GET  /api/jobs              análises anteriores (as salvas em disco; online, só as dos ids pedidos)
#   GET  /api/jobs/<id>         progresso (events) e, no fim, o resultado
#   POST /api/jobs/<id>/cancel  pede para parar
#   GET  /api/jobs/<id>/file    código de um arquivo analisado, para o usuário conferir a evidência
# Pensada para uso local: os caminhos são da máquina que roda o servidor.
# Com LUPA_ONLINE=1 (versão hospedada, ex.: Render) ela só aceita repositórios do GitHub e não abre janela de
# pastas. A chave da Groq é de cada pessoa: fica no navegador dela e vem junto com o POST /api/jobs, no
# cabeçalho X-Groq-Key. O servidor usa a chave só naquela análise e não grava em lugar nenhum.

PICK = 3
ONLINE = os.getenv("LUPA_ONLINE") == "1"
PORT = int(os.getenv("PORT", "8000"))
STATIC = HERE.parent / "detector-front" / "out"
RUNS = HERE / "execucoes"          # histórico: uma análise por arquivo .json
CLONES = HERE / ".repos"           # repositórios baixados do GitHub

app = Flask(__name__, static_folder=None)
app.json.sort_keys = False      # mantém a ordem do catálogo
app.json.ensure_ascii = False
CORS(app, origins=os.getenv("CORS_ORIGINS", "http://localhost:3000").split(","))

jobs: dict[str, dict] = {}
# uma análise por vez: a cota gratuita da Groq não comporta análises simultâneas
executor = ThreadPoolExecutor(max_workers=1)


def error(status: int, message: str):
    return jsonify(error=message), status


# ==== [Configuração] ====

@app.get("/api/status")
def status():
    key = "" if ONLINE else os.getenv("GROQ_API_KEY", "")   # online, a chave vem de cada pessoa
    return {"has_key": bool(key) or llm.PROVIDER != "groq",
            "provider": llm.PROVIDER, "model": llm.MODEL, "model_fast": llm.MODEL_FAST,
            "can_pick_folder": not ONLINE and can_pick_folder(),
            "key_hint": key[-4:] if key and not ONLINE else None,   # só o final, para a pessoa reconhecer a chave
            "online": ONLINE}


KEY_FORMAT = re.compile(r"[\w-]{20,}")


# A chave fica só no .env desta máquina (o .gitignore já o exclui)
@app.post("/api/key")
def save_key():
    if ONLINE:
        return error(403, "na versão online a chave fica no seu navegador, não no servidor")
    key = (request.get_json(silent=True) or {}).get("key", "").strip()
    if not KEY_FORMAT.fullmatch(key):
        return error(422, "essa chave não parece válida: copie de console.groq.com/keys")
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [l for l in lines if not l.startswith("GROQ_API_KEY=")] + [f"GROQ_API_KEY={key}"]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["GROQ_API_KEY"] = key
    return {"ok": True}


def can_pick_folder() -> bool:
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


# A janela roda em outro processo: o tkinter não pode rodar fora da thread principal do Flask
@app.post("/api/pick-folder")
def pick_folder():
    if ONLINE:
        return error(403, "na versão online não dá para escolher uma pasta do seu computador")
    code = ("import tkinter as tk; from tkinter import filedialog; r = tk.Tk(); r.withdraw(); "
            "r.attributes('-topmost', True); print(filedialog.askdirectory(title='Pasta do projeto a analisar'))")
    try:
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    except Exception as e:
        return error(501, f"não consegui abrir a janela de pastas: {e}")
    return {"path": out.stdout.strip() or None}


# ==== [Repositório] ====

GITHUB = re.compile(r"^https?://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


# Pasta local ou URL do GitHub (baixada uma vez em .repos/). Devolve o caminho absoluto ou None.
def resolve_path(raw: str) -> str | None:
    raw = (raw or "").strip().strip('"')
    match = GITHUB.match(raw)
    if match:
        target = CLONES / f"{match[1]}__{match[2]}"
        if not target.exists():
            CLONES.mkdir(exist_ok=True)
            subprocess.run(["git", "clone", "--depth", "1", raw, str(target)], check=True, capture_output=True,
                           timeout=600)
        return str(target.resolve())
    path = HERE / raw
    return str(path.resolve()) if raw and path.is_dir() else None


def body_path(body: dict):
    raw = (body.get("path") or "").strip()
    # online só vale link do GitHub, ou a pasta onde a própria API baixou um (a análise recebe o caminho do scan)
    inside_clones = Path(raw).is_absolute() and CLONES.resolve() in Path(raw).resolve().parents
    if ONLINE and not GITHUB.match(raw) and not inside_clones:
        return None, error(422, "na versão online, cole o endereço de um repositório público do GitHub")
    try:
        return resolve_path(body.get("path", "")), None
    except FileNotFoundError:
        return None, error(500, "o Git não está instalado: baixe a pasta do repositório e informe o caminho")
    except subprocess.CalledProcessError as e:
        return None, error(404, f"não consegui baixar o repositório: {e.stderr.decode(errors='ignore')[-300:]}")


@app.get("/api/patterns")
def list_patterns():
    return {"pick": PICK, "patterns": [{"name": p.name, "summary": p.summary} for p in CATALOG]}


# candidates: quantos arquivos a regex aponta por pattern, para ajudar na escolha
@app.post("/api/scan")
def scan():
    path, fail = body_path(request.get_json(silent=True) or {})
    if fail:
        return fail
    if path is None:
        return error(404, "pasta não encontrada")
    repo = Repository(root_dir=path)
    files = repo.scan()
    hints = repo.pattern_hints(files, PATTERN_NAMES)
    return {"path": path, "files": len(files),
            "candidates": {name: sum(name in h for h in hints.values()) for name in PATTERN_NAMES}}


# ==== [Análises] ====

@app.post("/api/jobs")
def create_job():
    body = request.get_json(silent=True) or {}
    user_key = request.headers.get("X-Groq-Key", "").strip() if ONLINE else None
    if ONLINE and not KEY_FORMAT.fullmatch(user_key):
        return error(422, "cole sua chave da Groq na aba Chave da API")
    path, fail = body_path(body)
    if fail:
        return fail
    patterns = body.get("patterns")
    if path is None:
        return error(404, "pasta não encontrada")
    if (not isinstance(patterns, list) or not 1 <= len(set(patterns)) <= PICK
            or not set(patterns) <= set(PATTERN_NAMES)):
        return error(422, f"escolha de 1 a {PICK} patterns entre: {', '.join(PATTERN_NAMES)}")
    if not ONLINE and not status()["has_key"]:
        return error(422, "falta a chave da Groq")
    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {"id": job_id, "path": path, "patterns": patterns, "status": "queued",
                    "started": time.time(), "finished": None, "events": [], "steps": [],
                    "result": None, "error": None, "error_detail": None, "cancel": False}
    # a chave vai direto para a análise: não entra no job, que é salvo em disco e devolvido pela API
    executor.submit(run_job, jobs[job_id], user_key)
    return {"id": job_id}, 202


# Online, cada navegador vê só as análises que ele mesmo iniciou: ele guarda os ids e manda em ?ids=a,b,c.
# Sem ids, a lista online vem vazia (ninguém vê as análises dos outros). No PC, lista as 20 mais recentes.
@app.get("/api/jobs")
def list_jobs():
    files = sorted(RUNS.glob("*.json"), reverse=True) if RUNS.exists() else []
    if ONLINE:
        ids = {i for i in request.args.get("ids", "").split(",") if re.fullmatch(r"\w+", i)}
        files = [f for f in files if f.stem.rpartition("-")[2] in ids]
    saved = []
    for file in files[:20]:
        job = json.loads(file.read_text(encoding="utf-8"))
        saved.append({k: job.get(k) for k in ("id", "path", "patterns", "status", "started", "finished")}
                     | {"tokens": total_tokens(job)})
    return {"jobs": saved}


@app.get("/api/jobs/<job_id>")
def get_job(job_id: str):
    job = find_job(job_id)
    if job is None:
        return error(404, "análise não encontrada")
    return {k: v for k, v in job.items() if k != "cancel"}


@app.post("/api/jobs/<job_id>/cancel")
def cancel_job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        return error(404, "análise não encontrada")
    job["cancel"] = True
    return {"ok": True}


# O código de um arquivo da análise, para conferir a evidência. Só arquivos dentro da pasta analisada.
@app.get("/api/jobs/<job_id>/file")
def get_file(job_id: str):
    job = find_job(job_id)
    if job is None:
        return error(404, "análise não encontrada")
    root = Path(job["path"]).resolve()
    target = (root / request.args.get("path", "")).resolve()
    if root not in target.parents or not target.is_file():
        return error(404, "arquivo não encontrado")
    return {"path": request.args["path"], "code": target.read_text(encoding="utf-8", errors="replace")[:200_000]}


def find_job(job_id: str) -> dict | None:
    if job_id in jobs:
        return jobs[job_id]
    if not re.fullmatch(r"\w+", job_id):
        return None
    files = list(RUNS.glob(f"*-{job_id}.json")) if RUNS.exists() else []
    return json.loads(files[0].read_text(encoding="utf-8")) if files else None


def total_tokens(job: dict) -> int:
    return sum(e.get("tokens") or 0 for e in job.get("events", []))


def run_job(job: dict, api_key: str | None = None):
    job["status"] = "running"

    def on_event(event: dict):
        event["at"] = time.time()
        job["events"].append(event)
        if event["type"] == "end":
            job["steps"].append(event["node"])   # compatível com a versão anterior da interface

    try:
        result = run_analysis(job["path"], job["patterns"], on_event=on_event, should_stop=lambda: job["cancel"],
                              api_key=api_key)
        job["result"] = {"report": result["report"], "approved": result.get("approved"),
                         "feedback": result.get("feedback", ""), "cards": result.get("cards", []),
                         "usage": result.get("usage", []), "files": len(result.get("files", {})),
                         "revision": result.get("revision")}
        job["status"] = "done"
    except Cancelled:
        job["status"] = "cancelled"
    except Exception as e:
        traceback.print_exc()
        job["error"], job["error_detail"], job["status"] = friendly(e), f"{type(e).__name__}: {e}", "error"
    job["finished"] = time.time()
    save(job)


# Diz o que aconteceu e o que fazer, em vez da exceção crua
def friendly(e: Exception) -> str:
    text = f"{type(e).__name__} {e}"
    if "tokens per day" in text or "TPD" in text:
        return "A cota diária gratuita da Groq acabou. Tente de novo amanhã ou use outra chave."
    if "invalid_api_key" in text or "401" in text or "AuthenticationError" in text:
        return "A Groq recusou a chave. Confira a chave da Groq e cole de novo."
    if "APIConnectionError" in text or "ConnectError" in text or "SSL" in text:
        return "Não consegui falar com a Groq. Confira a internet ou o antivírus que inspeciona HTTPS."
    if "413" in text or "too large" in text:
        return "Um pedido ficou grande demais para o limite por minuto da Groq. Tente com menos padrões."
    if "Nenhum arquivo de código" in text:
        return "Não achei arquivos de código (.java, .py, .ts, .js) nessa pasta."
    return f"A análise parou por um erro inesperado: {e}"


def save(job: dict):
    RUNS.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(job["started"]))
    data = {k: v for k, v in job.items() if k != "cancel"}
    (RUNS / f"{stamp}-{job['id']}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# ==== [Interface] ====
# Arquivos da interface compilada (npm run build:app); qualquer outro caminho volta para o index.html

@app.get("/")
@app.get("/<path:name>")
def front(name: str = "index.html"):
    if not STATIC.exists():
        return ("Interface não compilada. Rode 'npm run build:app' em detector-front/ "
                "ou use 'npm run dev' em http://localhost:3000."), 404
    if (STATIC / name).is_file():
        return send_from_directory(STATIC, name)
    if (STATIC / f"{name}.html").is_file():
        return send_from_directory(STATIC, f"{name}.html")
    return send_from_directory(STATIC, "index.html")


if __name__ == "__main__":
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  Detector de design patterns aberto em {url}\n  Para fechar, feche esta janela.\n")
    if STATIC.exists() and not ONLINE and "--no-browser" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # online o servidor precisa ouvir em todas as interfaces; no PC, só nesta máquina
    app.run(host="0.0.0.0" if ONLINE else "127.0.0.1", port=PORT, threaded=True)
