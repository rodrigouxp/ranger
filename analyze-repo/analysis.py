from agents import DocAgents
from graph import build_graph
from llm import build_models
from patterns import select
from repository import Repository

# Roda a análise e devolve o estado final com o relatório em "report".
# on_node(nome) é chamado a cada nó concluído (progresso no front).
def run_analysis(repo_path: str, pattern_names, on_node=None) -> dict:
    agents = DocAgents(Repository(root_dir=repo_path), build_models(), select(pattern_names))
    app = build_graph(agents)

    state = {}
    # "updates" diz qual nó terminou; "values" traz o estado completo (o último é o final)
    for mode, chunk in app.stream({}, stream_mode=["updates", "values"]):
        if mode == "values":
            state = chunk
        elif on_node:
            for node in chunk:
                on_node(node)
    return {**state, "report": build_report(state)}


def build_report(state: dict) -> str:
    # o relatório cobre uma amostra: deixa isso explícito
    report = (f"> Escopo: {len(state['cards'])} de {len(state['files'])} arquivos analisados "
              f"(amostra escolhida pelo planner).\n\n{state['draft']}")
    if state.get("diagrams"):
        report += f"\n\n{state['diagrams']}\n"
    if not state.get("approved"):
        # limite de revisões atingido: sai mesmo assim, com as pendências
        pending = "\n".join(f"> {line}" for line in state.get("feedback", "").splitlines())
        report = f"> **Atenção:** esta versão não foi aprovada pelo revisor. Pendências:\n{pending}\n\n{report}"
    return report
