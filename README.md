# Detector de design patterns com múltiplos agentes

Analisa um repositório de código e gera um relatório em Markdown (`DOCUMENTACAO.md`) dizendo onde aparecem os
patterns **State, Facade, Chain of Responsibility, Composite, Observer e Decorator**, com o papel de cada classe,
a evidência no código e diagramas UML. É um grafo [LangGraph](https://langchain-ai.github.io/langgraph/) em que
cada nó é um agente com uma tarefa só; parte dos nós usa LLM (Groq) e parte é código determinístico.

O código fica em [`analyze-repo/`](analyze-repo/). O notebook `6_LangGraph_AgentesMultiplos.ipynb` é o exemplo
da disciplina que serviu de base (loop writer → reviewer).

## Como rodar

```bash
cd analyze-repo
pip install -r requirements.txt
```

Crie `analyze-repo/.env`:

```
GROQ_API_KEY=...
REPO_PATH=../../Head-First-Design-Patterns   # repositório analisado, relativo a analyze-repo/
```

```bash
python main.py              # analisa REPO_PATH e grava DOCUMENTACAO.md na pasta atual
python main.py <caminho>    # analisa outro repositório
python main.py --graph      # só imprime o grafo em Mermaid
```

Opções: `--out` (arquivo do relatório) e `--concurrency` (analyzers em paralelo; o padrão 1 evita rate limit).
Modelos e provedor vêm do `.env`: `LLM_MODEL` (padrão `openai/gpt-oss-120b`), `LLM_MODEL_FAST`
(padrão `openai/gpt-oss-20b`) e `LLM_PROVIDER` (padrão `groq`; `google_genai` usa o Gemini).

**Saídas:** `DOCUMENTACAO.md` (relatório + diagramas), `analyze-repo/analise.json` (fichas estruturadas) e, no
terminal, os tokens gastos por agente.

## Fluxo

```mermaid
flowchart LR
    S[scanner] --> P[planner]
    P -->|um Send por lote| A[analyzer]
    A --> V[verifier]
    V --> W[writer]
    W --> R[reviewer]
    R -->|pede arquivos| A
    R -->|reprovado| W
    R -->|aprovado ou limite| D[diagrammer]
```

| # | Nó | LLM | Entrada → saída |
|---|---|---|---|
| 1 | **scanner** | não | Lista os arquivos do repositório e marca candidatos a pattern por regex → `files`, `hints` |
| 2 | **planner** | 120b | Árvore + candidatos → até 30 arquivos para ler (`selected`) |
| 3 | **analyzer** | 20b | Um lote de arquivos → uma **ficha** por arquivo: propósito, componentes e patterns com papel e evidência (`cards`) |
| 4 | **verifier** | 120b | Relê o código das fichas novas, pattern por pattern, e confirma, rebaixa ou descarta cada citação |
| 5 | **writer** | 120b | Fichas → relatório em Markdown (`draft`); na volta, reescreve com o feedback |
| 6 | **reviewer** | 120b + código | Confere o relatório, aprova ou reprova e pede arquivos que faltam |
| 7 | **diagrammer** | não | Fichas + código → um diagrama de classes Mermaid por instância de pattern |

### O que cada etapa faz de especial

- **scanner:** os sinais são de propósito amplos (falso positivo é aceitável): nomes (`*Decorator`, `*Observer`),
  métodos (`notifyObservers`, `getChild`) e um sinal estrutural, *classe que guarda o próprio supertipo* (coleção
  → Composite, referência única → Decorator). É isso que acha classes sem pista no nome, como `Flock`.
- **planner → analyzer (map-reduce):** os arquivos escolhidos são agrupados em lotes que cabem no orçamento de
  uma chamada, e cada lote vira um `Send("analyzer", ...)`. Os analyzers rodam em paralelo e suas fichas se
  somam no estado.
- **verifier:** o analyzer usa o modelo rápido e tende a ver pattern onde não há. O verifier usa o modelo forte e
  confere, além das citações, os **suspeitos**: arquivos que a regex apontou e o analyzer não citou, e os
  **parentes por herança** de quem cita o pattern (ex.: `Beverage`, superclasse de `CondimentDecorator`).
  Citação descartada vira nota ("lembra Adapter") e nunca entra nas tabelas.
- **reviewer:** tem duas partes.
  - *Conferência sem LLM* (`check_paths`): todo caminho citado existe, e cada linha de tabela na seção de um
    pattern corresponde a uma citação desse pattern numa ficha. **É ela que aprova ou reprova.**
  - *LLM*: sugere correções e arquivos para ampliar a amostra.

  Antes dos pedidos do LLM entram os **papéis que faltam** nas instâncias encontradas, achados por herança na
  mesma pasta (o Leaf de um Composite, um ConcreteDecorator). O loop termina quando o relatório é aprovado sem
  pedir arquivos, ou depois de 2 revisões.
- **diagrammer:** classes, herança e associações vêm do código por regex (Java, TS e Python); os papéis vêm das
  fichas verificadas. Em Java e TS, um campo que é coleção de outro tipo vira agregação `o-- "*"`.

## Como os arquivos se chamam

```mermaid
flowchart TD
    main[main.py] --> graph[graph.py]
    main --> agents[agents.py]
    main --> llm[llm.py]
    main --> repository[repository.py]
    graph --> agents
    graph --> state[state.py]
    agents --> llm
    agents --> prompts[prompts.py]
    agents --> repository
    agents --> uml[uml.py]
    agents --> state
    prompts --> state
    uml --> repository
```

| Arquivo | Papel |
|---|---|
| [`main.py`](analyze-repo/main.py) | Lê argumentos e `.env`, monta `DocAgents` + grafo, executa e grava as saídas |
| [`graph.py`](analyze-repo/graph.py) | `build_graph`: registra os 7 nós, as arestas e as duas rotas condicionais |
| [`agents.py`](analyze-repo/agents.py) | Classe `DocAgents` com um método por nó, as rotas (`dispatch_selected`, `route_after_review`) e as funções sem LLM (`apply_verdicts`, `check_paths`, `_relatives`, formatação dos prompts) |
| [`state.py`](analyze-repo/state.py) | `DocState` (estado compartilhado) e os schemas Pydantic das respostas de cada agente; `PatternName` define os patterns procurados |
| [`prompts.py`](analyze-repo/prompts.py) | Prompt de sistema de cada agente e os critérios estruturais de cada pattern, compartilhados por analyzer, verifier e reviewer |
| [`llm.py`](analyze-repo/llm.py) | Cria os modelos (`build_models`) e faz as chamadas; `invoke_structured` usa JSON schema estrito e tenta 2 vezes |
| [`repository.py`](analyze-repo/repository.py) | Acesso ao repositório analisado: varredura, leitura compactada (sem comentários, truncada), heurística de patterns, árvore compacta |
| [`uml.py`](analyze-repo/uml.py) | Extrai classes e relações por regex e monta os diagramas Mermaid |

## Estado compartilhado

Todos os nós leem e escrevem o mesmo `DocState`. Cada nó devolve só os campos que mudou. Dois campos têm
*reducer*, que junta escritas em vez de sobrescrever:

- `cards` (`merge_cards`): soma as fichas dos analyzers paralelos; ficha com o mesmo caminho substitui a anterior.
  É assim que o verifier devolve as fichas revisadas (marcadas com `verified`).
- `usage` (`operator.add`): acumula os tokens de cada chamada para o relatório final.

## Limites

O plano gratuito da Groq aceita cerca de 8 mil tokens por minuto por modelo e 200 mil por dia no modelo forte.
Por isso toda entrada variável tem teto, em caracteres, no topo de `agents.py` (`FILE_CHARS`, `BATCH_CHARS`,
`TREE_CHARS`, …), assim como a amostra (`MAX_FILES = 30`) e o loop (`MAX_REVISIONS = 2`). O relatório analisa
uma **amostra** do repositório e diz isso na primeira linha. Uma execução completa consome boa parte da cota
diária do modelo forte; se ela acabar, a chamada falha com erro 429 (`tokens per day`).

Para procurar outro pattern: acrescente o nome em `PatternName` (`state.py`), o critério estrutural em
`PATTERN_CRITERIA` (`prompts.py`) e, se quiser, um sinal em `PATTERN_SIGNALS` (`repository.py`). O verifier, o
writer, o reviewer e o diagrammer percorrem a lista sozinhos.
