"""Grafo de agentes (LangGraph) que liga as etapas do Orchestrator.

    lister_reader -> analisar_padrao (um por padrão, em paralelo se --concorrencia > 1) -> relatorio

Cada nó é um método do Orchestrator. O grafo só decide a ORDEM e o paralelismo; o trabalho em si
(índice estático, detectors, verificador) continua em módulos sem dependência do LangGraph.
"""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


class EstadoGrafo(TypedDict, total=False):
    padroes: list                                 # padrões escolhidos pelo usuário
    arquivos_listados: int                        # preenchido pelo lister_reader
    # Annotated[..., operator.add] faz as respostas dos nós paralelos serem somadas em vez de sobrescritas.
    analises: Annotated[list, operator.add]       # uma entrada por padrão analisado
    relatorio: dict                               # relatório final


class EntradaPadrao(TypedDict):
    """Estado parcial enviado a cada nó analisar_padrao via Send (map-reduce)."""
    padrao: str


def montar_grafo(orquestrador):
    grafo = StateGraph(EstadoGrafo)
    grafo.add_node("lister_reader", orquestrador.no_ler_e_indexar)
    grafo.add_node("analisar_padrao", orquestrador.no_analisar_padrao)
    grafo.add_node("relatorio", orquestrador.no_relatorio)

    grafo.add_edge(START, "lister_reader")
    # Send cria uma execução de analisar_padrao para cada padrão; o nó "relatorio" só roda quando TODAS terminam.
    grafo.add_conditional_edges("lister_reader", orquestrador.despachar_padroes, ["analisar_padrao"])
    grafo.add_edge("analisar_padrao", "relatorio")
    grafo.add_edge("relatorio", END)
    return grafo.compile()


def despachar(padroes: list) -> list:
    return [Send("analisar_padrao", {"padrao": p}) for p in padroes]
