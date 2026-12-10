// Conteúdo da aba "Estudar". Onde o padrão está nos slides da disciplina (DSOO, Prof. Valter Camargo),
// o texto segue os slides e cita a aula. No app real, o exemplo vem do código encontrado no repositório.
export type Study = {
  aula: string;                 // de onde veio o conteúdo
  tipo: "Criacional" | "Estrutural" | "Comportamental";
  ideia: string;                // em uma frase
  quando: string;
  papeis: [string, string][];   // papel, o que faz
  reconhecer: string[];         // como achar no código
  pegadinha: string;
  keyRole: string;              // papel cuja classe vira o exemplo de código
  marcar: RegExp;               // linhas a destacar no exemplo
  exemploSlide: string;         // quando o padrão não foi encontrado
  quiz: [string, string][];
};

export const STUDY: Record<string, Study> = {
  Singleton: {
    aula: "Aula 4: Padrão Singleton", tipo: "Criacional",
    ideia: "Garante que uma classe tenha uma única instância e um ponto de acesso global a ela.",
    quando: "Quando a classe precisa ter só uma instância: sensores de um robô, log do sistema, conexão com o banco (não criar uma conexão nova a cada uso).",
    papeis: [["Singleton", "a própria classe: guarda a instância única e a entrega por getInstance()"]],
    reconhecer: ["Construtor privado", "Campo estático do próprio tipo", "Método estático getInstance() que cria na primeira chamada e devolve sempre a mesma"],
    pegadinha: "Com threads, duas chamadas simultâneas podem criar duas instâncias. Os slides mostram duas saídas: synchronized (ou double-checked locking) e enum em Java, que já tem instância única por definição. E não precisa existir uma classe chamada Singleton: é um papel.",
    keyRole: "Singleton", marcar: /private\s+static|private\s+\w+\s*\(\s*\)|getInstance|synchronized|volatile|== null/,
    exemploSlide: "public class Singleton {\n    private static Singleton instance;\n    private Singleton() { }\n    public static Singleton getInstance() {\n        if (instance == null) {\n            instance = new Singleton();\n        }\n        return instance;\n    }\n}",
    quiz: [
      ["Por que o construtor é privado?", "Para ninguém de fora conseguir dar new: a única forma de obter o objeto é pelo getInstance()."],
      ["Que problema aparece com duas threads?", "As duas podem ver instance == null ao mesmo tempo e criar duas instâncias, ou uma pode pegar um objeto ainda não inicializado."],
      ["Por que enum resolve em Java?", "Cada constante de um enum já é uma instância única, sem getInstance() e sem problema de concorrência. Só serve para conjuntos fixos de valores."],
    ],
  },
  Strategy: {
    aula: "Aula 5: Padrão Strategy", tipo: "Comportamental",
    ideia: "Separa uma família de algoritmos em classes trocáveis, e o objeto escolhe qual usar em tempo de execução.",
    quando: "Quando há variantes de um algoritmo e você quer trocar entre elas durante a execução: bubble sort para poucos dados e quick sort para muitos; resolução de vídeo conforme a conexão.",
    papeis: [["Context", "guarda uma referência à estratégia e delega o comportamento a ela"], ["Strategy", "interface comum das variantes"], ["ConcreteStrategy", "cada variante do algoritmo"]],
    reconhecer: ["Um atributo do tipo de uma interface com 2 ou mais implementações", "O Context chama um método dessa interface em vez de ter o algoritmo dentro", "A estratégia é escolhida de fora (construtor, setter)"],
    pegadinha: "Strategy e State têm o mesmo diagrama. A diferença: no Strategy quem escolhe é o cliente; no State são os próprios estados que trocam o objeto do Context.",
    keyRole: "Context", marcar: /Behavior\s+\w+;|perform\w+|set\w+Behavior|\.fly\(\)|\.quack\(\)/,
    exemploSlide: "class Context:\n    def __init__(self, strategy: Strategy):\n        self.__strategy = strategy\n    def method(self):\n        self.__strategy.behavior()",
    quiz: [
      ["O que o Strategy separa?", "O comportamento da estrutura: os comportamentos saem da classe e viram classes próprias, trocáveis por polimorfismo."],
      ["Como diferenciar de State?", "Em Strategy o cliente escolhe a estratégia; em State a transição é feita pelos próprios estados."],
    ],
  },
  Composite: {
    aula: "Aula 6: Padrões Composite e Observer", tipo: "Estrutural",
    ideia: "Monta objetos em árvore e deixa o cliente tratar uma folha e um grupo do mesmo jeito.",
    quando: "Quando é preciso representar parte e todo, e chamar o mesmo método sem saber se o objeto é individual ou composição: menus e itens, pastas e arquivos, caixas com objetos dentro.",
    papeis: [["Component", "interface comum a folhas e grupos"], ["Composite", "guarda uma coleção de Components e repassa a operação aos filhos"], ["Leaf", "a folha: a única que executa a operação de verdade"]],
    reconhecer: ["Pacotes com alto abstractness", "Uma classe filha com atributo que aponta para o tipo do pai (coleção de Component)", "Métodos clássicos add, remove, getChild"],
    pegadinha: "O Composite só agrupa: ele não sabe executar a operação, só repassa aos filhos. Guardar uma coleção de objetos de outro tipo não é Composite.",
    keyRole: "Composite", marcar: /ArrayList|List<|add\(|remove\(|getChild|for\s*\(|iterator/,
    exemploSlide: "class Box(Component):\n    def __init__(self):\n        self.children = []\n    def add(self, c: Component):\n        self.children.append(c)\n    def calculate_price(self):\n        return sum(c.calculate_price() for c in self.children)",
    quiz: [
      ["Quem executa a operação de verdade?", "A folha (Leaf). O Composite só repassa a chamada para os filhos."],
      ["Como localizar um Composite no código, segundo a aula?", "Procurar pacotes com alto abstractness, uma filha com atributo que aponta para o pai, e os métodos add e remove: um ciclo de duas classes."],
    ],
  },
  Observer: {
    aula: "Aula 6: Padrões Composite e Observer", tipo: "Comportamental",
    ideia: "Um Subject avisa automaticamente uma lista de observadores sempre que muda de estado.",
    quando: "Quando a mudança de um objeto exige atualizar outros, e o conjunto de interessados é desconhecido ou muda: seguidores numa rede social, eventos de interface, MVC, sensores IoT.",
    papeis: [["Subject", "interface com attach, detach e notify"], ["ConcreteSubject", "guarda o estado e a lista de observers; chama notify quando muda"], ["Observer", "interface com update"], ["ConcreteObserver", "reage à mudança"]],
    reconhecer: ["Uma lista de observers no Subject", "Métodos para registrar e remover", "Um notify que percorre a lista chamando update"],
    pegadinha: "Observer é um padrão de projeto, dentro de um mesmo programa, em que o Subject conhece os observers. Publish-Subscribe é arquitetural: tem um broker e publicador e assinante não se conhecem.",
    keyRole: "ConcreteSubject", marcar: /List<|ArrayList|registerObserver|removeObserver|notifyObservers|\.update\(/,
    exemploSlide: "class ConcreteSubject(Subject):\n    _observers = []\n    def attach(self, o):\n        self._observers.append(o)\n    def notify(self):\n        for o in self._observers:\n            o.update(self)",
    quiz: [
      ["Qual a motivação principal do Observer?", "Poder acoplar e desacoplar módulos interessados (observers) facilmente, sem mudar o sistema principal (subject)."],
      ["Observer é o mesmo que Publish-Subscribe?", "Não. No Observer o Subject chama os observers diretamente; no Pub-Sub há um broker e as partes não se conhecem."],
    ],
  },
  Adapter: {
    aula: "Aula 9: Padrões Adapter e Façade", tipo: "Estrutural",
    ideia: "Converte a interface de uma classe na interface que o seu código espera.",
    quando: "Quando você quer usar uma classe existente, mas a interface dela não é compatível com o resto do código: o adaptador de fita cassete no toca-fitas de 8 trilhas; um ArrayList onde se esperava Enumeration.",
    papeis: [["Target", "a interface que o cliente espera"], ["Adapter", "implementa o Target e guarda uma referência ao Adaptee"], ["Adaptee", "a classe existente, com a interface incompatível"]],
    reconhecer: ["Uma classe que implementa uma interface e guarda um objeto de outro tipo", "Cada método do Target repassa (delega) para um método diferente do Adaptee"],
    pegadinha: "Se envolve o mesmo tipo, é Decorator ou Proxy. Se coordena várias classes, é Façade. Adapter envolve um tipo diferente para traduzir chamadas.",
    keyRole: "Adapter", marcar: /implements|Turkey\s+\w+;|gobble|fly\(\)|this\.\w+\s*=/,
    exemploSlide: "class IterationAdapter implements Enumeration {\n    private Iterator arrayIterator;\n    public boolean hasMoreElements() {\n        return arrayIterator.hasNext();\n    }\n    public Object nextElement() {\n        return arrayIterator.next();\n    }\n}",
    quiz: [
      ["Quais as duas diretrizes da aula para criar um Adapter?", "1. Criar a classe Adapter como subtipo da interface antiga. 2. Colocar nela uma referência à nova interface."],
      ["Adapter x Decorator?", "Adapter muda a interface (envolve um tipo diferente); Decorator mantém a interface e acrescenta comportamento."],
    ],
  },
  Facade: {
    aula: "Aula 9: Padrões Adapter e Façade", tipo: "Estrutural",
    ideia: "Oferece uma interface unificada e mais simples para um conjunto de classes de um subsistema.",
    quando: "Quando é preciso diminuir o acoplamento e a comunicação entre subsistemas: o cliente fala só com a fachada (ex.: processar, carregar e ler dados de um computador).",
    papeis: [["Facade", "a interface simples que o cliente usa"], ["Subsystem", "as classes que a fachada coordena; não conhecem a fachada"]],
    reconhecer: ["Uma classe que guarda várias classes de um subsistema", "Métodos de alto nível que chamam vários métodos dessas classes em sequência"],
    pegadinha: "Mudar o nome dos métodos do subsistema não afeta o cliente, mas se os métodos passarem a pedir parâmetros, isso chega ao cliente. Envolver uma única classe não é Façade.",
    keyRole: "Facade", marcar: /Amplifier|Tuner|Projector|Screen|TheaterLights|PopcornPopper|watchMovie|endMovie/,
    exemploSlide: "class ComputerFacade:\n    def start(self):\n        self.cpu.process()\n        self.memory.load()\n        self.disk.read()",
    quiz: [
      ["Qual a intenção do Façade?", "Prover uma interface unificada para um conjunto de interfaces de um subsistema, tornando-o mais fácil de usar."],
      ["As classes do subsistema conhecem a fachada?", "Não. A dependência vai só da fachada para o subsistema."],
    ],
  },
  State: {
    aula: "Não está nos slides enviados (projeto da dupla: State, Façade e CoR)", tipo: "Comportamental",
    ideia: "O objeto muda de comportamento quando muda de estado, delegando a um objeto de estado que é trocado.",
    quando: "Quando o comportamento depende do estado e há muitos if/switch espalhados por estado.",
    papeis: [["Context", "guarda o estado atual e delega a ele"], ["State", "interface comum dos estados"], ["ConcreteState", "cada estado; decide a transição"]],
    reconhecer: ["O Context guarda um objeto de uma interface com 2 ou mais implementações", "Os estados recebem o Context e chamam setState nele"],
    pegadinha: "Enum + switch não é State. E se quem troca o objeto é o cliente, é Strategy.",
    keyRole: "Context", marcar: /State\s+\w+;|state\.\w+\(|setState|new \w+State\(this\)/,
    exemploSlide: "class Context:\n    def __init__(self, state):\n        self.state = state\n    def request(self):\n        self.state.handle(self)",
    quiz: [["Quem faz a transição de estado?", "Os próprios estados concretos, trocando o objeto de estado do Context."]],
  },
  Decorator: {
    aula: "Não está nos slides enviados (catálogo GoF)", tipo: "Estrutural",
    ideia: "Envolve um objeto com outro do mesmo tipo para acrescentar comportamento sem herança.",
    quando: "Quando você quer combinar responsabilidades extras em tempo de execução: condimentos num café, filtros num stream.",
    papeis: [["Component", "interface comum"], ["ConcreteComponent", "o objeto original"], ["Decorator", "é um Component e guarda um Component"], ["ConcreteDecorator", "acrescenta comportamento e repassa"]],
    reconhecer: ["A classe é do mesmo tipo que envolve", "Guarda uma única referência a esse tipo, recebida no construtor", "Chama o envolvido e acrescenta algo"],
    pegadinha: "Se guarda vários filhos é Composite; se envolve outro tipo é Adapter.",
    keyRole: "ConcreteDecorator", marcar: /Beverage\s+\w+;|beverage\.\w+\(|extends/,
    exemploSlide: "class Mocha(CondimentDecorator):\n    def cost(self):\n        return self.beverage.cost() + 0.20",
    quiz: [["Por que o decorator precisa ser do mesmo tipo?", "Para poder ser usado no lugar do original e ser empilhado com outros decorators."]],
  },
  Command: {
    aula: "Não está nos slides enviados (catálogo GoF)", tipo: "Comportamental",
    ideia: "Transforma um pedido em objeto, que o invocador executa sem saber o que ele faz.",
    quando: "Para filas de pedidos, desfazer, macros e botões configuráveis.",
    papeis: [["Command", "interface com execute"], ["ConcreteCommand", "guarda o receptor e chama métodos dele"], ["Invoker", "guarda e dispara comandos"], ["Receiver", "quem de fato faz o trabalho"]],
    reconhecer: ["Interface com execute() e várias implementações", "Cada implementação guarda um receptor", "Uma classe que guarda comandos e chama execute()"],
    pegadinha: "Callback solto, sem receptor, não é Command.",
    keyRole: "ConcreteCommand", marcar: /Light\s+\w+;|execute|light\.on/,
    exemploSlide: "class LightOnCommand(Command):\n    def __init__(self, light):\n        self.light = light\n    def execute(self):\n        self.light.on()",
    quiz: [["O Invoker conhece o Receiver?", "Não. Ele só chama execute(); quem conhece o Receiver é o ConcreteCommand."]],
  },
  "Chain of Responsibility": {
    aula: "Não está nos slides enviados (projeto da dupla: State, Façade e CoR)", tipo: "Comportamental",
    ideia: "Passa um pedido por uma corrente de handlers; cada um trata ou repassa ao próximo.",
    quando: "Quando mais de um objeto pode tratar um pedido e quem trata é decidido em tempo de execução: filtros, middlewares, aprovações por alçada.",
    papeis: [["Handler", "interface com handle e referência ao próximo"], ["ConcreteHandler", "trata o pedido ou repassa"], ["Client", "monta a cadeia"]],
    reconhecer: ["Referência ao próximo handler (next, successor)", "Cada handler pode parar a cadeia"],
    pegadinha: "Se todo elo sempre repassa e só acrescenta comportamento, é Decorator.",
    keyRole: "ConcreteHandler", marcar: /next|successor/,
    exemploSlide: "class Handler:\n    def __init__(self, next=None):\n        self.next = next\n    def handle(self, req):\n        if self.can_handle(req):\n            return self.process(req)\n        return self.next.handle(req) if self.next else None",
    quiz: [["Chain x Decorator?", "No Chain um elo pode parar a cadeia; no Decorator todos sempre repassam e só acrescentam."]],
  },
};
