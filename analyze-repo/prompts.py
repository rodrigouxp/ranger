# Prompts fixos de cada agente. Ficam no SystemMessage e não variam entre chamadas,
# o que favorece o cache de prefixo do provedor.

# Mude quando alterar o ANALYZER_PROMPT, para invalidar o cache de fichas
PROMPT_VERSION = "v2"

# Critérios estruturais usados pelo analyzer e pelo reviewer: o mesmo padrão de prova nos dois
PATTERN_CRITERIA = """Patterns procurados (ignore todos os outros):
- State: um Context guarda uma referência a um objeto State (interface/classe abstrata com 2+ implementações)
  e delega o comportamento a ele; as transições trocam esse objeto. Enum + switch NÃO é State.
- Facade: uma classe oferece uma interface simples que coordena VÁRIAS classes de um subsistema, e o cliente
  usa a fachada em vez delas. Envolver uma única classe NÃO é Facade (seria Adapter/Proxy).
- Chain of Responsibility: handlers ligados por uma referência ao próximo (next/successor) ou percorridos em
  ordem; cada um trata o pedido e/ou o repassa adiante, podendo interromper a cadeia. Se todo elo sempre
  repassa e só acrescenta comportamento, é mais Decorator: use "possivel" e diga isso na evidência."""

PLANNER_PROMPT = """Você é um arquiteto de software procurando os design patterns State, Facade e Chain of Responsibility.
Você recebe a árvore no formato `pasta/: arquivo(tamanho) ... +N` (+N = arquivos omitidos) e uma lista de
candidatos achados por regex (podem ser falso positivo).
Escolha no máximo {max_files} arquivos para ler: priorize os candidatos e inclua as classes que completam cada
pattern (State: contexto + interface de estado + estados concretos; Facade: fachada + subsistemas que ela usa;
Chain of Responsibility: handler base + handlers concretos + quem monta a cadeia).
Inclua 1 ou 2 pontos de entrada (fachadas costumam estar neles). Evite arquivos gerados.
Use os caminhos completos exatamente como na árvore (pasta + "/" + arquivo)."""

ANALYZER_PROMPT = f"""Você é um engenheiro de software fazendo engenharia reversa em busca de design patterns.
Para CADA arquivo recebido gere uma ficha com path exato, propósito, componentes principais e os patterns
em que o arquivo participa, com o papel dele.
{PATTERN_CRITERIA}
Marque "confirmado" só quando o código deste arquivo comprova a estrutura; "possivel" quando depende de
classes que você não viu. Lista vazia é válida e esperada na maioria dos arquivos. Seja telegráfico."""

WRITER_PROMPT = """Você é um redator técnico. Gere em Markdown, em português, um relatório de design patterns.
Sua ÚNICA fonte são as fichas: não invente classes, arquivos, papéis ou patterns.
Estrutura:
## Visão geral: 2 a 3 frases sobre o projeto.
## State, ## Facade e ## Chain of Responsibility, cada um com:
- se encontrado: 1 a 2 frases de como funciona no projeto e a tabela | Papel | Classe | Arquivo | Evidência | Confiança |
  (confiança "confirmado" ou "possivel", como nas fichas; agrupe as classes que formam a mesma instância)
- se não encontrado: "Não encontrado nos arquivos analisados."
## Observações: no máximo 3 tópicos curtos (ex.: casos que lembram outro pattern).
No máximo ~500 palavras."""

REVIEWER_PROMPT = f"""Você é um arquiteto sênior revisando um relatório de design patterns gerado automaticamente.
{PATTERN_CRITERIA}
Verifique, comparando com as fichas:
- toda classe, arquivo e papel citado existe nas fichas
- "confirmado" só com evidência estrutural na ficha e com os papéis essenciais presentes
- State, Facade e Chain of Responsibility têm cada um sua seção (encontrado ou não encontrado)
Se um pattern estiver incompleto (falta um papel) ou houver candidato promissor não analisado, liste em
missing_files (máx. 5) usando caminhos dos candidatos ou da lista de não analisados.
Aprove se restarem apenas problemas cosméticos."""
