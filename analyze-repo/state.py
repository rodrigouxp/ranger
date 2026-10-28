import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field


# Os seis padrões. A chave é a usada pelos detectores (detectors/); o nome é o que aparece no relatório.
PADROES = {
    "facade": "Facade",
    "chain_of_responsibility": "Chain of Responsibility",
    "observer": "Observer",
    "state": "State",
    "composite": "Composite",
    "decorator": "Decorator",
}
NOME_DO_PADRAO = Literal["Facade", "Chain of Responsibility", "Observer", "State", "Composite", "Decorator"]


# ==== [Estado compartilhado do grafo] ====
# Campos com Annotated[..., operator.add] acumulam: os analyzers em paralelo somam suas fichas.
class DocState(TypedDict, total=False):
    files: dict[str, int]                         # caminho -> tamanho (scanner)
    hints: dict[str, list[str]]                   # caminho -> patterns sugeridos pela regex (scanner)
    candidates: dict[str, list[dict]]             # padrão (chave) -> [{id, tipos, pontuacao}] do pré-filtro estático (scanner)
    project_hint: str                             # resumo do projeto em 1 frase (planner)
    selected: list[str]                           # arquivos escolhidos para ler (planner)
    patterns: list[str]                           # padrões (chaves) que o plano manda investigar (planner)
    candidate_ids: list[str]                      # candidatos que vão para os detectores (planner)
    analyzed: Annotated[list[str], operator.add]  # candidatos que já passaram pelos detectores (analyzer)
    cards: Annotated[list[dict], operator.add]    # fichas por arquivo (analyzers)
    draft: str                                    # relatório gerado (writer); no modo detectores, só a narrativa
    document: str                                 # DOCUMENTACAO.md final: narrativa + tabelas geradas por código (writer)
    written_cards: int                            # quantas fichas o writer já incorporou ao draft
    feedback: str                                 # o que corrigir (reviewer)
    missing: list[str]                            # arquivos que o reviewer pediu para analisar
    approved: bool                                # (reviewer)
    revision: int                                 # número de revisões feitas (reviewer)
    usage: Annotated[list[dict], operator.add]    # tokens gastos por chamada (todos os nós)


# Estado parcial enviado para cada analyzer via Send (map-reduce)
class AnalyzerInput(TypedDict):
    batch: list[str]
    project_hint: str


# Estado parcial enviado para cada analyzer no modo detectores: um candidato por Send
class DetectorInput(TypedDict):
    candidate_id: str


# ==== [Saídas estruturadas dos agentes] ====
# Campos curtos e descrições objetivas: o schema também é enviado ao modelo e consome tokens.
# Sem valores padrão: o modo estrito exige todos os campos obrigatórios (lista vazia continua válida).

# planner
class Plan(BaseModel):
    project_hint: str = Field(description="1 frase: tipo de projeto e stack")
    files: list[str] = Field(description="caminhos exatos dos arquivos a ler, do mais ao menos importante")
    # usados no modo detectores (no modo fichas voltam como lista vazia)
    patterns: list[NOME_DO_PADRAO] = Field(description="patterns que valem investigar neste projeto")
    candidate_ids: list[str] = Field(description="ids exatos dos candidatos a analisar, copiados da lista recebida")


# analyzer: só os patterns que o projeto procura, o schema impede o modelo de relatar outros
class Pattern(BaseModel):
    name: NOME_DO_PADRAO
    role: str = Field(description="papel desta classe no pattern, ex.: Context, ConcreteState, Facade, Subsystem, "
                                  "Handler, ConcreteHandler")
    evidence: str = Field(description="elemento do código que comprova, máx. 15 palavras")
    confidence: Literal["confirmado", "possivel"]


class FileCard(BaseModel):
    path: str
    purpose: str = Field(description="propósito do arquivo, máx. 15 palavras")
    components: list[str] = Field(description="classes/funções principais")
    patterns: list[Pattern]


class BatchAnalysis(BaseModel):
    cards: list[FileCard]


# reviewer
class Review(BaseModel):
    approved: bool
    feedback: list[str] = Field(description="até 5 tópicos curtos com o que corrigir; lista vazia se aprovado")
    missing_files: list[str] = Field(description="arquivos ainda não analisados essenciais para a doc")
