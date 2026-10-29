from state import PATTERN_NAMES

# Mude quando alterar o ANALYZER_PROMPT (inclui PATTERN_CRITERIA) ou o schema Pattern, para invalidar o cache de fichas
PROMPT_VERSION = "v6"

PATTERNS = ", ".join(PATTERN_NAMES[:-1]) + " e " + PATTERN_NAMES[-1]
SECTIONS = ", ".join(f"## {name}" for name in PATTERN_NAMES)

PATTERN_CRITERIA = """Patterns procurados (ignore todos os outros):
- State: um Context guarda uma referência a um objeto State (interface/classe abstrata com 2+ implementações)
  e delega o comportamento a ele; as transições trocam esse objeto. Enum + switch NÃO é State.
- Facade: uma classe oferece uma interface simples que coordena VÁRIAS classes de um subsistema, e o cliente
  usa a fachada em vez delas. Envolver uma única classe NÃO é Facade (seria Adapter/Proxy).
- Chain of Responsibility: handlers ligados por uma referência ao próximo (next/successor) ou percorridos em
  ordem; cada um trata o pedido e/ou o repassa adiante, podendo interromper a cadeia. Se todo elo sempre
  repassa e só acrescenta comportamento, é Decorator, não Chain of Responsibility.
- Composite: um Component abstrato com folhas (Leaf) e um Composite que guarda uma COLEÇÃO de Components (do
  mesmo tipo abstrato que ele próprio) e implementa as operações repassando-as aos filhos. Coleção de objetos de
  outro tipo NÃO é Composite.
- Observer: um Subject mantém uma lista de observers (interface), com métodos para registrar/remover e um
  notify que percorre a lista chamando a atualização de cada um. Herdar de java.util.Observable ou implementar
  Observer/Listener de biblioteca também conta (o outro papel fica na biblioteca). Callback único NÃO é Observer.
- Decorator: a classe é do MESMO tipo (herda/implementa) do Component que envolve, guarda UMA referência a esse
  tipo (em geral recebida no construtor), delega a ela e acrescenta comportamento. Herdar de um decorator de
  biblioteca (ex.: FilterInputStream, que já guarda o stream) também conta. Envolver um tipo diferente é
  Adapter/Proxy; guardar vários filhos é Composite.
Também participam as classes que só definem um papel: a interface/classe abstrata (State, Component, Observer) e
as implementações concretas (Leaf, ConcreteComponent, ConcreteDecorator, ConcreteObserver). Quem só instancia ou
usa as classes (main de demonstração, teste, cliente) NÃO participa: não o cite.
Nomes de classes ou métodos (ex.: ...Facade, ...State, ...Chain, ...Decorator) não são evidência: julgue só pela
estrutura. Se o trecho que comprovaria a estrutura foi omitido ("[... caracteres omitidos ...]"), não confirme."""

PLANNER_PROMPT = f"""Você é um arquiteto de software procurando os design patterns {PATTERNS}.
Você recebe a árvore no formato `pasta/: arquivo(tamanho) ... +N` (+N = arquivos omitidos) e os candidatos
achados por regex no formato `pasta/: Pattern: arquivo ...; Pattern: arquivo ...` (podem ser falso positivo).
Escolha no máximo {{max_files}} arquivos para ler: priorize os candidatos e inclua as classes que completam cada
pattern (State: contexto + interface de estado + estados concretos; Facade: fachada + subsistemas que ela usa;
Chain of Responsibility: handler base + handlers concretos + quem monta a cadeia; Composite: component + composite
+ leaf; Observer: subject + interface observer + observers concretos; Decorator: component + decorator base +
1 ou 2 decorators concretos + componente concreto). Distribua os arquivos entre os patterns em vez de esgotar um só.
Inclua 1 ou 2 pontos de entrada (fachadas costumam estar neles). Evite arquivos gerados.
Use os caminhos completos exatamente como na árvore (pasta + "/" + arquivo)."""

ANALYZER_PROMPT = f"""Você é um engenheiro de software fazendo engenharia reversa em busca de design patterns.
Para CADA arquivo recebido gere uma ficha com path exato, propósito, componentes principais e os patterns
em que o arquivo participa, com o papel dele.
{PATTERN_CRITERIA}
Marque "confirmado" só quando o código deste arquivo comprova a estrutura; "possivel" quando depende de
classes que você não viu. Lista vazia é válida e esperada na maioria dos arquivos. Seja telegráfico."""

VERIFIER_PROMPT = f"""Você é um arquiteto sênior verificando no código se as classes apontadas participam de fato
de um pattern. Recebe o pattern, as fichas que o citam (geradas por outra análise, podem estar erradas) e o código
de alguns desses arquivos. Arquivos listados como suspeitos não foram citados: foram apontados por heurística
(nome, regex ou herança de uma classe citada) e só entram no pattern se a estrutura comprovar.
{PATTERN_CRITERIA}
Para CADA arquivo de código recebido devolva um veredito com o path exato:
- analysis: a estrutura que você vê no código (referências, herança, delegação, quem chama quem)
- verdict: "confirmado" se o código mostra o papel desta classe e os papéis essenciais do pattern estão presentes
  na mesma pasta (neste código ou nas fichas); "possivel" se a estrutura bate mas falta ver algum papel;
  "rejeitado" se a estrutura não é a do pattern
- lookalike: o pattern que o código realmente lembra, se for outro; senão "nenhum"
- role: papel da classe no pattern (vazio se rejeitado)
Um falso positivo é pior que um pattern omitido."""

WRITER_PROMPT = f"""Você é um redator técnico. Gere em Markdown, em português, um relatório de design patterns.
Sua ÚNICA fonte são as fichas: não invente classes, arquivos, papéis ou patterns.
As fichas já foram verificadas no código: use a confiança delas sem alterar. Itens em "descartados" NÃO são
o pattern: nunca os coloque nas tabelas (podem ir em Observações).
Estrutura:
## Visão geral: 2 a 3 frases sobre o projeto.
{SECTIONS}, cada um com:
- se encontrado: 1 a 2 frases de como funciona no projeto e a tabela | Papel | Classe | Arquivo | Evidência | Confiança |
  (confiança "confirmado" ou "possivel", como nas fichas; Papel e Arquivo exatamente como na ficha, com o caminho
  completo; uma linha por citação do pattern numa ficha: classe só mencionada na ficha de outro arquivo, sem ficha
  própria, não ganha linha)
- cada pasta é uma instância separada, mesmo com classes de mesmo nome: se houver mais de uma, faça uma tabela
  por instância, com a pasta num subtítulo ###; nunca misture pastas na mesma tabela
- se não encontrado: "Não encontrado nos arquivos analisados."
## Observações: no máximo 3 tópicos curtos (ex.: casos que lembram outro pattern).
No máximo ~800 palavras: evidências curtas, sem repetir na prosa o que está na tabela."""

REVIEWER_PROMPT = f"""Você é um arquiteto sênior revisando um relatório de design patterns gerado automaticamente.
{PATTERN_CRITERIA}
Verifique, comparando com as fichas:
- toda classe, arquivo e papel citado existe nas fichas
- a confiança de cada linha é a mesma da ficha, e nada listado em "descartados" aparece como encontrado
- {PATTERNS} têm cada um sua seção (encontrado ou não encontrado)
approved diz só se o relatório é fiel às fichas; problemas cosméticos não impedem a aprovação.
O projeto é analisado por amostra: arquivos ainda não analisados NÃO são motivo para reprovar nem para feedback.
Para ampliar a amostra, mesmo aprovando, liste em missing_files (máx. 5) os candidatos mais promissores ou os
arquivos que completam um pattern incompleto (falta um papel), com o caminho completo (pasta + "/" + arquivo)
dos candidatos ou dos não analisados.
Cada pasta é uma instância: um papel faltante se completa com arquivo da MESMA pasta. Não peça arquivo de mesmo
nome de um já analisado (é cópia em outra pasta)."""
