from langgraph.graph import END, START, StateGraph

from agents import DocAgents
from state import DocState


# ==== [Criação do grafo] ====
def build_graph(agents: DocAgents):
    graph = StateGraph(DocState)

    graph.add_node("scanner", agents.scanner)
    graph.add_node("planner", agents.planner)
    graph.add_node("analyzer", agents.analyzer)
    graph.add_node("writer", agents.writer)
    graph.add_node("reviewer", agents.reviewer)

    # Fluxo padrão
    graph.add_edge(START, "scanner")
    graph.add_edge("scanner", "planner")
    graph.add_conditional_edges("planner", agents.dispatch_selected, ["analyzer", "writer"])
    graph.add_edge("analyzer", "writer")   # o writer só roda depois que todos os lotes terminam
    graph.add_edge("writer", "reviewer")

    graph.add_conditional_edges(
        "reviewer",
        agents.route_after_review,
        ["analyzer", "writer", END]
    )

    return graph.compile()
