# Detector de padrões de projeto (multi-agentes)

Lê qualquer repositório (URL do GitHub ou pasta local) em tempo de execução e identifica
Facade, Chain of Responsibility, Observer, State, Composite e Decorator.
Projeto de DSOO (PPG-CC UFSCar) feito em dupla: Rodrigo Formigon e Guilherme Kaneda.

## Arquitetura

O pipeline exigido pelo professor é **scanner -> planner -> analyzer -> writer -> reviewer**, com laço de revisão.
É um grafo LangGraph (`graph.py`, veja com `python main.py --graph`).

```
scanner --> planner --> analyzer (um Send por candidato, em paralelo) --> writer --> reviewer
                ^                                                          ^           |
                |                                                          +-----------+  reescrever
                +-------------------- mais evidência (rodar detectores em outros candidatos) ----+
```

| Etapa | O que faz | Usa LLM? |
|---|---|---|
| scanner (`agents.py`) | lista os arquivos (`repository.py`), marca candidatos por regex (`pattern_hints`), monta o índice de tipos por AST (`class_index.py`, `extrator_java.py`, `extrator_generico.py`) e roda o pré-filtro estático de cada detector. O índice e os candidatos ficam na instância de `DocAgents`; no state vai só o resumo (id, tipos, pontuação) | não |
| planner | LLM barata recebe a árvore compacta, as dicas e os candidatos, e devolve o `Plan` (`project_hint`, `files`, `patterns`, `candidate_ids`). Ids inventados são filtrados. Se a LLM falhar, ou com `--sem_planner`, vale o plano determinístico (maiores pontuações até `--max_candidatos` por padrão) | sim, barata |
| analyzer | para cada candidato do plano, roda `PatternDetector.analisar` (prompt fixo e curto, outline no lugar do arquivo, resposta JSON validada) e o verificador, que só vê a evidência bruta. Cada Result confirmado vira card (nome, papel, evidência, confiança, variante, arquivo). Com `--analyzer fichas` vale o caminho original: uma ficha por arquivo (`FileCard`, `CardCache`) | sim |
| writer | a LLM escreve só a narrativa. A tabela Papel / Classe / Arquivo é gerada por código (`relatorio.py`) e anexada | sim, só texto |
| reviewer | confere por código se o texto cita alguma classe fora dos resultados e, se estiver limpo, pede o parecer da LLM. Aprova, pede reescrita (volta ao writer) ou pede evidência (roda os detectores nos candidatos ainda não analisados). Nunca passa de `--max-revisions` | sim, só se o código aprovar |

Se o texto continuar citando classe inventada na última revisão, o reviewer troca a narrativa por uma versão
determinística que só usa os resultados.

## Quem fez o quê

**Guilherme (branch `feat/kaneda`, a base):** pipeline em LangGraph (`state.py`, `graph.py`, `agents.py`, `prompts.py`),
`llm.py` (`init_chat_model`, JSON schema estrito, retries), `cache.py` (cache de fichas), `repository.py` (scan, dicas
por regex, árvore compacta), `main.py`, o notebook `6_LangGraph_AgentesMultiplos.ipynb` e o `DOCUMENTACAO.md`.

**Rodrigo (branch `main`, encaixado na base):** índice estático por AST, um detector por padrão (`detectors/`,
`pattern_detector.py`), verificador (`verificador.py`), `llm_client.py` (cache em disco, contadores, limite global,
retry com `max_tokens` dobrado, limitador de tokens por minuto), `fonte_repositorio.py` (URL com clone raso e
sparse-checkout, filtros de testes e código gerado, proteção de caminho), `relatorio.py`, `avaliar.py`,
`teste_cego.py` e os gabaritos.

**Pontos de encontro:** os critérios dos padrões ficam num só lugar, o `system_prompt` de cada detector. O `prompts.py`
os lê de lá (`criterios_dos_padroes`). Os dois lados alimentam UM contador de tokens (`LLMClient`), reportado por nó
(planner, analyzer, verificador, writer, reviewer) e no total. O `llm.py` serve planner, writer e reviewer; o
`llm_client.py` serve detectores e verificador.

## Como rodar

```bash
pip install -r requirements.txt
cp .env.example .env        # preencha GROQ_API_KEY

# pipeline completo (padrão: --analyzer detectores)
python main.py --repo https://github.com/qos-ch/slf4j --subdir slf4j-api/src/main/java
python main.py --repo https://github.com/apache/commons-chain --subdir api/src/main/java --subdir base/src/main/java
python main.py ./minha_pasta --padroes composite,facade

python main.py --graph                         # desenho do grafo, sem repositório nem chave
python main.py --repo ./minha_pasta --dry_run  # scanner + plano determinístico + estimativa de tokens, sem LLM
python main.py --repo ./minha_pasta --analyzer fichas   # caminho original, para comparar

python avaliar.py                              # precisão e recall dos dois gabaritos (pipeline completo)
python avaliar.py --so_deteccao                # o mesmo sem writer e reviewer (gasta menos tokens)
python teste_cego.py --repo <url> --subdir <pasta> --nivel tipos
```

Flags do `main.py` (as do Guilherme aceitam as duas grafias, `--max-files` ou `--max_files`):

| Flag | Efeito |
|---|---|
| `--repo` ou argumento posicional | URL do GitHub ou pasta local |
| `--subdir` (repetível) | subpasta a analisar |
| `--padroes a,b` | padrões a investigar |
| `--analyzer detectores\|fichas` | motor do analyzer (padrão: detectores) |
| `--sem_verificador`, `--sem_planner` | desliga o verificador / o planner por LLM |
| `--max_tokens_total N` | limite global de tokens (entrada + saída) |
| `--dry_run` | só scanner, plano determinístico e estimativa por nó |
| `--max_candidatos N`, `--limite_arquivos N` | orçamento de candidatos por padrão / de arquivos lidos |
| `--concurrency N` (ou `--concorrencia`) | analyzers em paralelo |
| `--max-files`, `--max-revisions` | arquivos do planner (modo fichas) / revisões do reviewer |
| `--forcar_revisao N` | demonstra o laço: o reviewer recusa as N primeiras versões |
| `--out`, `--saida_json`, `--saida_md`, `--cache_dir` | arquivos de saída e pasta de cache |

Saídas: `DOCUMENTACAO.md` (narrativa + tabelas), `analise.json` (cards), `relatorio.json` (chaves fixas
`padroes_confirmados`, `rejeitados_pelo_verificador`, `nao_verificados`, `descartados`, `tokens`, `avisos`) e,
opcionalmente, o relatório em Markdown.

Variáveis de ambiente (ou `.env`): `GROQ_API_KEY`, `LLM_MODEL` (padrão `openai/gpt-oss-120b`: detectores, verificador,
writer, reviewer), `LLM_MODEL_FAST` (padrão `openai/gpt-oss-20b`: planner e fichas), `LLM_MODEL_DETECTOR` (padrão: o mesmo
de `LLM_MODEL`), `LLM_TPM` (tokens por minuto por modelo, padrão 8000), `LLM_MAX_TOKENS_SAIDA`, `LLM_REASONING_EFFORT`,
`LLM_MAX_RETRIES`, `CACHE_DIR`. O modelo do `llm.py` pode trocar de provedor com `LLM_PROVIDER`; detectores e
verificador usam só a Groq.

## Orçamento de tokens

O plano gratuito da Groq aceita ~8000 tokens/min por modelo. O limitador (`LIMITADOR` em `llm_client.py`) espera antes
de uma chamada que estouraria a janela de 60 s, e toda entrada variável do pipeline tem corte em caracteres. Respostas
iguais vêm do cache em disco (planner, detectores, verificador, writer e reviewer): a segunda execução igual custa 0 token.

## Limitações conhecidas

- Os pré-filtros foram validados em slf4j-api e commons-chain2, além de exemplos sintéticos de Observer, State, Chain
  encadeada, Decorator e Facade.
- A resposta da LLM varia entre execuções. No Chain of Responsibility, as classes que o pré-filtro ligou à cadeia e que a LLM
  esquece de listar entram como "participante (apontado pelo pré-filtro)".
- `LLM_MODEL_DETECTOR=openai/gpt-oss-20b` foi mais rápido, mas perdeu recall.
- O extrator genérico (não Java) é aproximado e marca tudo como `confianca_baixa`.
- O teste cego só funciona com Java.
- No modo fichas, `relatorio.json` não traz padrões confirmados (eles ficam em `analise.json`).
