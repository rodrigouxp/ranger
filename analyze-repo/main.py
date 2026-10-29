import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from agents import DocAgents
from graph import build_graph
from llm import build_models
from repository import Repository

DEFAULT_REPO = Path(__file__).parent / os.getenv("REPO_PATH")
# ao lado deste arquivo, de onde quer que se execute
CARDS_FILE = Path(__file__).parent / "analise.json"


def print_usage_report(usage: list[dict]):
    totals = defaultdict(lambda: [0, 0, 0])   # nó -> [chamadas, tokens de entrada, tokens de saída]
    for u in usage:
        totals[u["node"]][0] += 1
        totals[u["node"]][1] += u["input"]
        totals[u["node"]][2] += u["output"]

    print(f"{'nó':<10}{'chamadas':>10}{'entrada':>10}{'saída':>10}")
    for node, (calls, tin, tout) in totals.items():
        print(f"{node:<10}{calls:>10}{tin:>10}{tout:>10}")
    print(f"{'total':<10}{sum(t[0] for t in totals.values()):>10}"
          f"{sum(t[1] for t in totals.values()):>10}{sum(t[2] for t in totals.values()):>10}")


parser = argparse.ArgumentParser(description="Gera um relatório de design patterns de um repositório com múltiplos agentes")
parser.add_argument("repo", nargs="?", default=str(DEFAULT_REPO.resolve()), help="caminho do repositório a analisar")
parser.add_argument("--out", default="DOCUMENTACAO.md")
parser.add_argument("--concurrency", type=int, default=1, help="analyzers em paralelo (cuidado com rate limit)")
parser.add_argument("--graph", action="store_true", help="só imprime o grafo em mermaid")
args = parser.parse_args()

if not Path(args.repo).is_dir():
    parser.error(f"pasta não encontrada: {Path(args.repo).resolve()}")

# ==== [Montagem do grafo] ====
agents = DocAgents(repository=Repository(root_dir=args.repo), models=build_models())
app = build_graph(agents)

if args.graph:
    print(app.get_graph().draw_mermaid())
    raise SystemExit

# ==== [Execução] ====
initial_state = {"cards": [], "usage": [], "revision": 0, "feedback": ""}
result = app.invoke(initial_state, config={"max_concurrency": args.concurrency, "recursion_limit": 50})

# o relatório cobre uma amostra: deixa isso explícito
scope = (f"> Escopo: {len(result['cards'])} de {len(result['files'])} arquivos analisados "
         f"(amostra escolhida pelo planner).\n\n")
draft = scope + result["draft"]
if result.get("diagrams"):
    draft += f"\n\n{result['diagrams']}\n"
if not result.get("approved"):
    # limite de revisões atingido: sai mesmo assim, com as pendências
    pending = "\n".join(f"> {line}" for line in result.get("feedback", "").splitlines())
    draft = f"> **Atenção:** esta versão não foi aprovada pelo revisor. Pendências:\n{pending}\n\n{draft}"

with open(args.out, "w", encoding="utf-8") as f:
    f.write(draft)

# fichas estruturadas, para consulta
with open(CARDS_FILE, "w", encoding="utf-8") as f:
    json.dump(result["cards"], f, ensure_ascii=False, indent=2)

print(f"\nDocumentação salva em {args.out} (aprovada: {result.get('approved')}, revisões: {result.get('revision')})")
print_usage_report(result["usage"])
