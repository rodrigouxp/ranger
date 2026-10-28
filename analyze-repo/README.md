# Detector de padrões de projeto

Lê qualquer repositório (URL do GitHub ou pasta local) em tempo de execução e identifica
Facade, Chain of Responsibility, Observer, State, Composite e Decorator.

## Como funciona

```
lister_reader  ->  analisar_padrao (um por padrão)  ->  relatorio
 (lista + índice      (pré-filtro estático -> LLM          (JSON, texto
  estático, sem LLM)   -> verificador)                      e Markdown)
```

O fluxo é um grafo LangGraph (`grafo.py`, veja com `python main.py --repo . --graph`).
O trabalho em si fica em módulos sem LangGraph:

| Arquivo | Papel |
|---|---|
| `repository.py` | clone raso com sparse-checkout (URL) ou pasta local, filtros de teste e código gerado |
| `class_index.py`, `extrator_java.py`, `extrator_generico.py` | outline estático dos tipos (tree-sitter para Java, regex para o resto) |
| `estrutura.py`, `detectors/` | pré-filtros estruturais e um detector por padrão |
| `llm.py` | Groq com cache em disco, contagem de tokens, limite global e retry em 429 |
| `verificador.py` | segunda opinião mais estrita, vê só a evidência bruta |
| `relatorio.py` | relatório em JSON, texto e Markdown |
| `avaliar.py`, `gabaritos/` | precisão e recall contra gabarito |
| `teste_cego.py` | renomeia pacotes (e tipos) e compara o resultado |

## Uso

```bash
pip install -r requirements.txt
cp .env.example .env        # preencha GROQ_API_KEY

python main.py --repo https://github.com/qos-ch/slf4j --subdir slf4j-api/src/main/java --padroes composite
python main.py --repo ./minha_pasta --dry_run          # candidatos e estimativa de tokens, sem LLM
python main.py --repo ./minha_pasta --saida_md relatorio.md
python avaliar.py                                      # precisão e recall dos dois gabaritos
python teste_cego.py --repo <url> --subdir <pasta> --nivel tipos
```

Opções úteis: `--padroes a,b`, `--sem_verificador`, `--max_tokens_total N`, `--concorrencia N`,
`--limite_arquivos N`, `--max_candidatos N`.

Variáveis de ambiente (ou `.env`): `GROQ_API_KEY`, `LLM_MODEL` (verificador),
`LLM_MODEL_FAST` (detectors, padrão igual ao `LLM_MODEL`), `LLM_MAX_TOKENS_SAIDA`,
`LLM_REASONING_EFFORT`, `LLM_MAX_RETRIES`, `CACHE_DIR`.

## Origem das partes

Motor de detecção (índice estático, detectors, verificador, cache, avaliação): branch `main`.
Da branch `feat/kaneda`: orquestração em LangGraph, retry de rate limit, modelo separado para
tarefas baratas, leitura de `.env`, a tabela Papel/Classe/Arquivo do relatório e o texto dos
critérios de Facade. O pipeline scanner/planner/analyzer/writer/reviewer foi substituído:
o pré-filtro estático faz o papel do scanner e do planner (sem gastar tokens e sem limite de
arquivos) e o verificador por candidato faz o papel do reviewer.

## Limitações conhecidas

- Os pré-filtros foram validados em slf4j-api e commons-chain2, além de exemplos sintéticos de
  Observer, State, Chain encadeada, Decorator e Facade.
- `LLM_MODEL_FAST=openai/gpt-oss-20b` nos detectors foi mais rápido, mas perdeu recall no commons-chain.
- O extrator genérico (não Java) é aproximado e marca tudo como `confianca_baixa`.
- O teste cego só funciona com Java.
