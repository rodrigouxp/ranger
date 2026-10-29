import operator
from typing import Annotated, Literal, TypedDict, get_args

from pydantic import BaseModel, Field

PatternName = Literal["State", "Facade", "Chain of Responsibility", "Composite", "Observer", "Decorator"]
PATTERN_NAMES = get_args(PatternName)


# Fichas acumulam entre os analyzers em paralelo; uma ficha com o mesmo caminho substitui a anterior
# na mesma posição (é assim que o verifier devolve as fichas revisadas)
def merge_cards(old: list[dict], new: list[dict]) -> list[dict]:
    merged = {c["path"]: c for c in old}
    merged.update((c["path"], c) for c in new)
    return list(merged.values())


# ==== [Estado compartilhado do grafo] ====
# Campos com Annotated[..., reducer] acumulam: os analyzers em paralelo somam suas fichas.
class DocState(TypedDict, total=False):
    files: dict[str, int]                         # caminho -> tamanho (scanner)
    hints: dict[str, list[str]]                   # caminho -> patterns sugeridos pela regex (scanner)
    project_hint: str                             # resumo do projeto em 1 frase (planner)
    selected: list[str]                           # arquivos escolhidos para ler (planner)
    cards: Annotated[list[dict], merge_cards]     # fichas por arquivo (analyzers, revisadas pelo verifier)
    draft: str                                    # relatório gerado (writer)
    written_cards: int                            # quantas fichas o writer já incorporou ao draft
    feedback: str                                 # o que corrigir (reviewer)
    missing: list[str]                            # arquivos que o reviewer pediu para analisar
    approved: bool                                # (reviewer)
    revision: int                                 # número de revisões feitas (reviewer)
    diagrams: str                                 # seção Markdown com os diagramas UML (diagrammer)
    usage: Annotated[list[dict], operator.add]    # tokens gastos por chamada (todos os nós)


# Estado parcial enviado para cada analyzer via Send (map-reduce)
class AnalyzerInput(TypedDict):
    batch: list[str]
    project_hint: str


# ==== [Saídas estruturadas dos agentes] ====
# Campos curtos e descrições objetivas: o schema também é enviado ao modelo e consome tokens.
# Sem valores padrão: o modo estrito exige todos os campos obrigatórios (lista vazia continua válida).

# planner
class Plan(BaseModel):
    project_hint: str = Field(description="1 frase: tipo de projeto e stack")
    files: list[str] = Field(description="caminhos exatos dos arquivos a ler, do mais ao menos importante")


# analyzer: só os patterns que o projeto procura, o schema impede o modelo de relatar outros.
# A evidência vem antes do nome: o modelo gera os campos em ordem, então descreve a estrutura antes de concluir.
class Pattern(BaseModel):
    evidence: str = Field(description="estrutura do código que comprova, máx. 15 palavras")
    name: PatternName
    role: str = Field(description="papel desta classe no pattern, ex.: Context, ConcreteState, Facade, Subsystem, "
                                  "Handler, ConcreteHandler, Component, Composite, Leaf, Subject, ConcreteObserver, "
                                  "Decorator, ConcreteDecorator, ConcreteComponent")
    confidence: Literal["confirmado", "possivel"]


class FileCard(BaseModel):
    path: str
    purpose: str = Field(description="propósito do arquivo, máx. 15 palavras")
    components: list[str] = Field(description="classes/funções principais")
    patterns: list[Pattern]


class BatchAnalysis(BaseModel):
    cards: list[FileCard]


# verifier: um veredito por arquivo para o pattern em análise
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


# reviewer
class Review(BaseModel):
    approved: bool
    feedback: list[str] = Field(description="até 5 tópicos curtos com o que corrigir; lista vazia se aprovado")
    missing_files: list[str] = Field(description="arquivos ainda não analisados essenciais para a doc")
