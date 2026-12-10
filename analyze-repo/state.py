import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

from patterns import PATTERN_NAMES

PatternName = Literal[PATTERN_NAMES]   # todo o catálogo; o analyzer descarta os não escolhidos


# Junta as fichas dos analyzers paralelos; mesmo caminho substitui (é assim que o verifier devolve as revisadas)
def merge_cards(old: list[dict], new: list[dict]) -> list[dict]:
    merged = {c["path"]: c for c in old}
    merged.update((c["path"], c) for c in new)
    return list(merged.values())


# ==== [Estado compartilhado do grafo] ====
# Campos com Annotated[..., reducer] acumulam em vez de sobrescrever.
class DocState(TypedDict, total=False):
    files: dict[str, int]                         # caminho -> tamanho (scanner)
    hints: dict[str, list[str]]                   # caminho -> patterns sugeridos (scanner)
    project_hint: str                             # resumo do projeto (planner)
    selected: list[str]                           # arquivos a ler (planner)
    cards: Annotated[list[dict], merge_cards]     # fichas (analyzer, revisadas pelo verifier)
    draft: str                                    # relatório (writer)
    written_cards: int                            # fichas já incorporadas ao draft (writer)
    feedback: str                                 # o que corrigir (reviewer)
    missing: list[str]                            # arquivos pedidos (reviewer)
    approved: bool                                # passou na conferência sem LLM (reviewer)
    revision: int                                 # revisões feitas (reviewer)
    diagrams: str                                 # diagramas UML (diagrammer)
    usage: Annotated[list[dict], operator.add]    # tokens por chamada (todos)


# Entrada de cada analyzer via Send (map-reduce)
class AnalyzerInput(TypedDict):
    batch: list[str]
    project_hint: str


# ==== [Saídas estruturadas dos agentes] ====
# O schema também vai para o modelo: descrições curtas. Sem valores padrão, que o modo estrito não aceita.

class Plan(BaseModel):
    project_hint: str = Field(description="1 frase: tipo de projeto e stack")
    files: list[str] = Field(description="caminhos exatos dos arquivos a ler, do mais ao menos importante")


# A evidência vem antes do nome: o modelo gera em ordem, então descreve a estrutura antes de concluir.
class Pattern(BaseModel):
    evidence: str = Field(description="estrutura do código que comprova, máx. 15 palavras")
    name: PatternName
    role: str = Field(description="papel desta classe no pattern, ex.: Context, ConcreteState, Facade, Subsystem, "
                                  "Handler, ConcreteHandler, Component, Composite, Leaf, Subject, ConcreteObserver, "
                                  "Decorator, ConcreteDecorator, ConcreteComponent, Strategy, ConcreteStrategy, "
                                  "Target, Adapter, Adaptee, Singleton, Command, ConcreteCommand, Invoker, Receiver")
    confidence: Literal["confirmado", "possivel"]


class FileCard(BaseModel):
    path: str
    purpose: str = Field(description="propósito do arquivo, máx. 15 palavras")
    components: list[str] = Field(description="classes/funções principais")
    patterns: list[Pattern]


class BatchAnalysis(BaseModel):
    cards: list[FileCard]


# um veredito por arquivo para o pattern em análise
class Verdict(BaseModel):
    path: str
    analysis: str = Field(description="estrutura vista no código que sustenta o veredito, máx. 20 palavras")
    verdict: Literal["confirmado", "possivel", "rejeitado"]
    lookalike: Literal["nenhum", "Adapter", "Decorator", "Proxy", "Strategy", "Mediator", "Composite",
                       "Template Method", "Observer", "Iterator", "outro"] = Field(
        description="pattern que o código realmente lembra, se for outro")
    role: str = Field(description="papel da classe no pattern; vazio se rejeitado")


class Verification(BaseModel):
    verdicts: list[Verdict]


# só sugere: quem aprova é a conferência sem LLM
class Review(BaseModel):
    feedback: list[str] = Field(description="até 5 tópicos curtos com o que corrigir; lista vazia se está fiel às fichas")
    missing_files: list[str] = Field(description="arquivos ainda não analisados essenciais para a doc")
