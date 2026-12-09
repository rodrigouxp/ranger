from agents import DocAgents
from graph import build_graph
from llm import build_models
from patterns import select
from repository import Repository

# Uma análise completa, usada pela CLI (main.py) e pela API (api.py).


def build_app(repo_path: str, pattern_names):
    agents = DocAgents(repository=Repository(root_dir=repo_path), models=build_models(),
                       patterns=select(pattern_names))
    return build_graph(agents)


# Devolve o estado final com o relatório em "report". on_node(nome) é chamado a cada nó concluído.
def run_analysis(repo_path: str, pattern_names, concurrency: int = 1, on_node=None) -> dict:
    app = build_app(repo_path, pattern_names)
    state = {"cards": [], "usage": [], "revision": 0, "feedback": ""}
    config = {"max_concurrency": concurrency, "recursion_limit": 50}
    for mode, chunk in app.stream(state, config=config, stream_mode=["updates", "values"]):
        if mode == "values":
            state = chunk
        elif on_node:
            for node in chunk:
                on_node(node)
    return {**state, "report": build_report(state)}


def build_report(result: dict) -> str:
    # o relatório cobre uma amostra: deixa isso explícito
    report = (f"> Escopo: {len(result['cards'])} de {len(result['files'])} arquivos analisados "
              f"(amostra escolhida pelo planner).\n\n{result['draft']}")
    if result.get("diagrams"):
        report += f"\n\n{result['diagrams']}\n"
    if not result.get("approved"):
        # limite de revisões atingido: sai mesmo assim, com as pendências
        pending = "\n".join(f"> {line}" for line in result.get("feedback", "").splitlines())
        report = f"> **Atenção:** esta versão não foi aprovada pelo revisor. Pendências:\n{pending}\n\n{report}"
    return report
