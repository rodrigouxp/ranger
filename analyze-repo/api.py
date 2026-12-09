import os
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from flask import Flask, jsonify, request
from flask_cors import CORS

from analysis import run_analysis
from patterns import CATALOG, PATTERN_NAMES
from repository import Repository

# API para a interface web:
#   GET  /patterns    catálogo para o usuário escolher
#   POST /scan        roda só o scanner (sem LLM) numa pasta local
#   POST /jobs        inicia a análise da pasta com 3 patterns
#   GET  /jobs/<id>   consulte até status virar "done" ou "error"
# O caminho é da máquina do servidor (absoluto ou relativo a analyze-repo/): para uso local.
# As análises ficam em memória: reiniciar o servidor as perde.

PICK = 3

app = Flask(__name__)
app.json.sort_keys = False      # mantém a ordem do catálogo
app.json.ensure_ascii = False
CORS(app, origins=os.getenv("CORS_ORIGINS", "http://localhost:3000").split(","))

jobs: dict[str, dict] = {}
# uma análise por vez: a cota gratuita da Groq não comporta análises simultâneas
executor = ThreadPoolExecutor(max_workers=1)


def error(status: int, message: str):
    return jsonify(error=message), status


# pasta do corpo da requisição, ou None se não existir
def repo_path(body: dict) -> str | None:
    path = Path(__file__).parent / body.get("path", "")
    return str(path.resolve()) if body.get("path") and path.is_dir() else None


@app.get("/patterns")
def list_patterns():
    return {"pick": PICK, "patterns": [{"name": p.name, "summary": p.summary} for p in CATALOG]}


# candidates: quantos arquivos a regex aponta por pattern, para ajudar na escolha
@app.post("/scan")
def scan():
    path = repo_path(request.get_json(silent=True) or {})
    if path is None:
        return error(404, "pasta não encontrada")
    repo = Repository(root_dir=path)
    files = repo.scan()
    hints = repo.pattern_hints(files, PATTERN_NAMES)
    return {"path": path, "files": len(files),
            "candidates": {name: sum(name in h for h in hints.values()) for name in PATTERN_NAMES}}


@app.post("/jobs")
def create_job():
    body = request.get_json(silent=True) or {}
    path, patterns = repo_path(body), body.get("patterns")
    if path is None:
        return error(404, "pasta não encontrada")
    if not isinstance(patterns, list) or len(set(patterns)) != PICK or not set(patterns) <= set(PATTERN_NAMES):
        return error(422, f"escolha {PICK} patterns distintos entre: {', '.join(PATTERN_NAMES)}")
    job_id = uuid.uuid4().hex
    jobs[job_id] = {"status": "queued", "steps": [], "result": None, "error": None}
    executor.submit(run_job, jobs[job_id], path, patterns)
    return {"id": job_id}, 202


# steps: nós do grafo já concluídos, para mostrar o progresso
@app.get("/jobs/<job_id>")
def get_job(job_id: str):
    if job_id not in jobs:
        return error(404, "análise não encontrada")
    return jobs[job_id]


def run_job(job: dict, path: str, patterns: list[str]):
    job["status"] = "running"
    try:
        result = run_analysis(path, patterns, on_node=job["steps"].append)
        job["result"] = {key: result.get(key) for key in ("report", "approved", "cards", "usage")}
        job["status"] = "done"
    except Exception as e:
        traceback.print_exc()
        job["error"], job["status"] = str(e), "error"


if __name__ == "__main__":
    app.run(port=8000)
