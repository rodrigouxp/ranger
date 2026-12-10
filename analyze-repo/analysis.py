from agents import DocAgents
from graph import build_graph
from llm import build_models
from patterns import select
from repository import Repository

# Uma análise completa, usada pela CLI (main.py) e pela API (api.py).


class Cancelled(Exception):
    """O usuário pediu para parar a análise."""


def build_app(repo_path: str, pattern_names):
    agents = DocAgents(repository=Repository(root_dir=repo_path), models=build_models(),
                       patterns=select(pattern_names))
    return build_graph(agents)


# Devolve o estado final com o relatório em "report".
# on_event(evento) recebe o início e o fim de cada nó, para a interface mostrar o progresso real:
#   {"type": "start", "node", "task", "detail"}  e  {"type": "end", "node", "task", "detail", "tokens"}
# should_stop() é consultado a cada evento; se devolver True, a análise para com Cancelled.
def run_analysis(repo_path: str, pattern_names, concurrency: int = 1, on_event=None, should_stop=None) -> dict:
    app = build_app(repo_path, pattern_names)
    state = {"cards": [], "usage": [], "revision": 0, "feedback": ""}
    config = {"max_concurrency": concurrency, "recursion_limit": 50}
    # "tasks" avisa quando um nó começa e termina; "updates" traz o que ele mudou; "values", o estado inteiro
    for mode, chunk in app.stream(state, config=config, stream_mode=["tasks", "updates", "values"]):
        if should_stop and should_stop():
            raise Cancelled()
        if mode == "values":
            state = chunk
        elif mode == "tasks" and on_event and "result" not in chunk:
            on_event({"type": "start", "node": chunk["name"], "task": chunk["id"],
                      "detail": describe_start(chunk["name"], chunk.get("input"))})
        elif mode == "tasks" and on_event:
            update = dict(chunk.get("result") or [])
            on_event({"type": "end", "node": chunk["name"], "task": chunk["id"],
                      "detail": describe_end(chunk["name"], update),
                      "tokens": sum(u["input"] + u["output"] for u in update.get("usage", []))})
    return {**state, "report": build_report(state)}


# ==== [Frases de progresso] ====
# Verbo + objeto + número: "Escolheu 18 arquivos para ler" diz mais que "Concluído".
START = {
    "scanner": "Listando os arquivos e marcando candidatos por nome e estrutura (sem LLM)",
    "planner": "Escolhendo os arquivos mais promissores para ler",
    "verifier": "Relendo o código para confirmar ou descartar cada padrão citado",
    "writer": "Escrevendo o relatório a partir das fichas verificadas",
    "reviewer": "Conferindo se o relatório é fiel às fichas",
    "diagrammer": "Desenhando os diagramas de classe a partir do código (sem LLM)",
}


def describe_start(node: str, data) -> str:
    if node == "analyzer" and isinstance(data, dict) and data.get("batch"):
        names = [p.rpartition("/")[2] for p in data["batch"]]
        return f"Lendo {len(names)} arquivos: {', '.join(names)}"
    return START.get(node, "")


def describe_end(node: str, update: dict) -> str:
    if node == "scanner":
        return f"{len(update.get('files', {}))} arquivos de código, {len(update.get('hints', {}))} candidatos"
    if node == "planner":
        return f"Escolheu {len(update.get('selected', []))} arquivos. Projeto: {update.get('project_hint', '')}"
    if node == "analyzer":
        cards = update.get("cards", [])
        cited = sum(len(c["patterns"]) for c in cards)
        return f"{len(cards)} fichas, {cited} padrões citados (ainda sem verificação)"
    if node == "verifier":
        cards = update.get("cards", [])
        kept = [p["confidence"] for c in cards for p in c["patterns"]]
        rejected = sum(len(c.get("rejected", [])) for c in cards)
        return (f"{kept.count('confirmado')} confirmados, {kept.count('possivel')} possíveis, "
                f"{rejected} descartados")
    if node == "writer":
        return f"Relatório com {len(update.get('draft', ''))} caracteres"
    if node == "reviewer":
        verdict = "Aprovado" if update.get("approved") else "Reprovado"
        missing = update.get("missing", [])
        asked = f"; pediu mais {len(missing)} arquivos" if missing else ""
        return f"Revisão {update.get('revision')}: {verdict}{asked}"
    if node == "diagrammer":
        return f"{update.get('diagrams', '').count('```mermaid')} diagramas UML"
    return ""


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
