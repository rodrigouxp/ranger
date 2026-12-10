from dataclasses import dataclass

# Catálogo dos patterns que o grafo sabe procurar; cada análise recebe uma seleção dele.
# Para acrescentar um, crie a entrada aqui e um sinal em PATTERN_SIGNALS (repository.py).


@dataclass(frozen=True)
class PatternSpec:
    name: str
    summary: str    # 1 frase para a interface
    criteria: str   # como reconhecer no código (analyzer, verifier e reviewer)
    plan: str       # arquivos que completam uma instância (planner)


CATALOG = [
    PatternSpec("State", "O objeto muda de comportamento trocando o objeto de estado a que delega.",
                "um Context guarda uma referência a um objeto State (interface/classe abstrata com 2+ implementações) "
                "e delega o comportamento a ele; as transições trocam esse objeto. Enum + switch NÃO é State.",
                "contexto + interface de estado + estados concretos"),
    PatternSpec("Facade", "Uma classe oferece uma interface simples para um subsistema de várias classes.",
                "uma classe oferece uma interface simples que coordena VÁRIAS classes de um subsistema, e o cliente "
                "usa a fachada em vez delas. Envolver uma única classe NÃO é Facade (seria Adapter/Proxy).",
                "fachada + subsistemas que ela usa"),
    PatternSpec("Chain of Responsibility", "Handlers encadeados: cada um trata o pedido ou o repassa ao próximo.",
                "handlers ligados por uma referência ao próximo (next/successor) ou percorridos em ordem; cada um "
                "trata o pedido e/ou o repassa adiante, podendo interromper a cadeia. Se todo elo sempre repassa e só "
                "acrescenta comportamento, é Decorator, não Chain of Responsibility.",
                "handler base + handlers concretos + quem monta a cadeia"),
    PatternSpec("Composite", "Árvore de objetos em que folhas e grupos são tratados pela mesma interface.",
                "um Component abstrato com folhas (Leaf) e um Composite que guarda uma COLEÇÃO de Components (do mesmo "
                "tipo abstrato que ele próprio) e implementa as operações repassando-as aos filhos. Coleção de objetos "
                "de outro tipo NÃO é Composite.",
                "component + composite + leaf"),
    PatternSpec("Observer", "Um Subject avisa uma lista de observers sempre que muda.",
                "um Subject mantém uma lista de observers (interface), com métodos para registrar/remover e um notify "
                "que percorre a lista chamando a atualização de cada um. Herdar de java.util.Observable ou implementar "
                "Observer/Listener de biblioteca também conta (o outro papel fica na biblioteca). Callback único NÃO é "
                "Observer.",
                "subject + interface observer + observers concretos"),
    PatternSpec("Decorator", "Um wrapper do mesmo tipo acrescenta comportamento ao objeto que envolve.",
                "a classe é do MESMO tipo (herda/implementa) do Component que envolve, guarda UMA referência a esse "
                "tipo (em geral recebida no construtor), delega a ela e acrescenta comportamento. Herdar de um "
                "decorator de biblioteca (ex.: FilterInputStream, que já guarda o stream) também conta. Envolver um "
                "tipo diferente é Adapter/Proxy; guardar vários filhos é Composite.",
                "component + decorator base + 1 ou 2 decorators concretos + componente concreto"),
    PatternSpec("Strategy", "Algoritmos intercambiáveis atrás de uma interface, escolhidos por quem usa o objeto.",
                "um Context guarda uma referência a uma interface Strategy (2+ implementações) e delega a ela um "
                "algoritmo; a estratégia é escolhida de fora (construtor, setter, parâmetro). Se as próprias "
                "implementações trocam o objeto do Context, é State. Uma única implementação NÃO é Strategy.",
                "contexto + interface de estratégia + 2 estratégias concretas"),
    PatternSpec("Adapter", "Converte a interface de uma classe na interface que o cliente espera.",
                "o Adapter implementa a interface Target que o cliente espera e guarda uma referência a um Adaptee de "
                "tipo DIFERENTE, traduzindo cada chamada para os métodos dele. Envolver o MESMO tipo é "
                "Decorator/Proxy; coordenar várias classes é Facade.",
                "interface alvo + adapter + classe adaptada"),
    PatternSpec("Singleton", "A classe garante uma única instância e um ponto de acesso global a ela.",
                "construtor privado, campo estático do próprio tipo e método estático (getInstance) que cria a "
                "instância na primeira chamada e devolve sempre a mesma (em Python, __new__ que guarda a instância). "
                "Campo estático público sem controle da criação NÃO é Singleton.",
                "só a própria classe"),
    PatternSpec("Command", "Um pedido vira objeto, que o invoker executa sem conhecer quem o atende.",
                "uma interface Command (execute, às vezes undo) com 2+ ConcreteCommands que guardam um Receiver e "
                "chamam métodos dele; um Invoker guarda Commands e os executa sem conhecer o Receiver. Callback solto, "
                "sem Receiver, NÃO é Command.",
                "interface command + 2 comandos concretos + invoker + receiver"),
]

PATTERNS = {p.name: p for p in CATALOG}
PATTERN_NAMES = tuple(PATTERNS)
DEFAULT_PATTERNS = PATTERN_NAMES[:6]   # os 6 do projeto original


# seleção na ordem do catálogo, que é a ordem das seções do relatório
def select(names) -> list[PatternSpec]:
    unknown = set(names) - set(PATTERNS)
    if unknown or not names:
        raise ValueError(f"escolha entre: {', '.join(PATTERN_NAMES)}")
    return [p for p in CATALOG if p.name in names]
