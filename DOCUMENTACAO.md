> **Atenção:** esta versão não foi aprovada pelo revisor. Pendências:
> - O padrão Chain of Responsibility não foi encontrado em nenhum dos arquivos analisados.
> - Verifique se há classes que implementam a cadeia (handler com referência ao próximo) em pacotes ainda não analisados; caso existam, inclua-as no relatório.
> - Confirme que todas as classes necessárias para cada padrão (Context, State, ConcreteState etc.) estão listadas; o relatório está correto para State, Facade, Composite, Observer e Decorator.
> - Para o padrão Observer, a presença de interfaces BPMObserver e BeatObserver está marcada como "possível"; confirme se elas realmente seguem a estrutura de Subject/Observer ou se são apenas marcadores.
> - Garanta que nenhum papel de padrão esteja ausente (por exemplo, falta de ConcreteSubject em Observer ou de ConcreteDecorator em Decorator).

> Escopo: 27 de 561 arquivos analisados (amostra escolhida pelo planner; aumente com --max-files).

## Visão geral  
O projeto reúne exemplos ilustrativos de padrões de projeto em Java, organizados em pacotes que demonstram a aplicação prática de cada pattern. Cada módulo contém as classes‑fonte necessárias para observar como o padrão se comporta em um contexto real.

---

## State  

### src/headfirst/designpatterns/state/gumballstate  

| Papel            | Classe               | Arquivo                                                                 | Evidência                                                                                           | Confiança   |
|------------------|----------------------|--------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|-------------|
| Context          | GumballMachine       | src/headfirst/designpatterns/state/gumballstate/GumballMachine.java    | “Context que delega comportamento a objetos State”                                                   | confirmado |
| State (interface) | State                | src/headfirst/designpatterns/state/gumballstate/State.java              | “Interface de estado para GumballMachine”                                                            | confirmado |
| ConcreteState    | HasQuarterState      | src/headfirst/designpatterns/state/gumballstate/HasQuarterState.java    | “Estado concreto quando há moeda inserida”                                                          | confirmado |
| ConcreteState    | NoQuarterState       | src/headfirst/designpatterns/state/gumballstate/NoQuarterState.java     | “Estado concreto quando não há moeda”                                                               | confirmado |
| ConcreteState    | SoldOutState         | src/headfirst/designpatterns/state/gumballstate/SoldOutState.java       | “Estado concreto quando máquina está esgotada”                                                     | confirmado |
| ConcreteState    | SoldState            | src/headfirst/designpatterns/state/gumballstate/SoldState.java          | “Estado concreto durante dispensação”                                                              | confirmado |

---

## Facade  

### src/headfirst/designpatterns/facade/hometheater  

| Papel   | Classe               | Arquivo                                                                      | Evidência                                                                                     | Confiança |
|---------|----------------------|-----------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|-----------|
| Facade  | HomeTheaterFacade    | src/headfirst/designpatterns/facade/hometheater/HomeTheaterFacade.java     | “provides simplified interface to control home theater”                                      | confirmado |

*Os demais componentes (Amplifier, Tuner, …) são subsistemas usados pelo Facade, mas não exercem papéis de padrão na ficha.*

---

## Chain of Responsibility  

Não encontrado nos arquivos analisados.

---

## Composite  

### src/headfirst/designpatterns/composite/menu  

| Papel      | Classe        | Arquivo                                                                    | Evidência                                                                                     | Confiança |
|------------|---------------|-----------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|-----------|
| Component  | MenuComponent | src/headfirst/designpatterns/composite/menu/MenuComponent.java            | “classe abstrata de componentes de menu”                                                    | confirmado |
| Composite  | Menu          | src/headfirst/designpatterns/composite/menu/Menu.java                      | “componente composto de menus”                                                               | confirmado |
| Leaf       | MenuItem      | src/headfirst/designpatterns/composite/menu/MenuItem.java                  | “item de menu individual”                                                                    | confirmado |

---

## Observer  

### src/headfirst/designpatterns/observer/simple  

| Papel          | Classe          | Arquivo                                                                    | Evidência                                                                                     | Confiança |
|----------------|-----------------|-----------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|-----------|
| Observer       | Observer        | src/headfirst/designpatterns/observer/simple/Observer.java                | “define observer interface”                                                                  | confirmado |
| ConcreteObserver | SimpleObserver | src/headfirst/designpatterns/observer/simple/SimpleObserver.java          | “concrete observer implementation”                                                          | confirmado |
| Subject        | Subject         | src/headfirst/designpatterns/observer/simple/Subject.java                  | “define interface para notificação de observadores”                                         | confirmado |
| ConcreteSubject | SimpleSubject  | src/headfirst/designpatterns/observer/simple/SimpleSubject.java           | “subject maintaining observers list”                                                         | confirmado |

### src/headfirst/designpatterns/combined/djview  

| Papel          | Classe   | Arquivo                                                                | Evidência                                                                                     | Confiança |
|----------------|----------|-------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|-----------|
| Observer       | BPMObserver   | src/headfirst/designpatterns/combined/djview/BPMObserver.java          | “Observer interface for BPM updates” (possível)                                             | possivel |
| Observer       | BeatObserver  | src/headfirst/designpatterns/combined/djview/BeatObserver.java         | “Observer interface for beat updates” (possível)                                            | possivel |
| ConcreteObserver | DJView   | src/headfirst/designpatterns/combined/djview/DJView.java               | “Visão e controle da aplicação DJ, observando modelo” (confirmado)                         | confirmado |

---

## Decorator  

### src/headfirst/designpatterns/decorator/starbuzz  

| Papel               | Classe               | Arquivo                                                                    | Evidência                                                                                     | Confiança |
|---------------------|----------------------|-----------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|-----------|
| Component           | Beverage             | src/headfirst/designpatterns/decorator/starbuzz/Beverage.java            | “classe abstrata de bebidas”                                                                | confirmado |
| Decorator (abstract) | CondimentDecorator   | src/headfirst/designpatterns/decorator/starbuzz/CondimentDecorator.java   | “decorador de bebidas” (abstract)                                                            | confirmado |
| ConcreteComponent   | DarkRoast            | src/headfirst/designpatterns/decorator/starbuzz/DarkRoast.java            | “Concrete component in decorator example”                                                    | confirmado |
| ConcreteDecorator   | Milk                 | src/headfirst/designpatterns/decorator/starbuzz/Milk.java                 | “Concrete decorator adding milk”                                                             | confirmado |
| ConcreteDecorator   | Mocha                | src/headfirst/designpatterns/decorator/starbuzz/Mocha.java                | “Concrete decorator adding mocha”                                                            | confirmado |

---

## Observações  

* O padrão **Chain of Responsibility** não aparece em nenhum dos módulos analisados.  
* Em *observer/simple* o Subject/Observer seguem a estrutura clássica; já em *combined/djview* há apenas interfaces de observador e um observador concreto, sem implementação explícita de Subject.  
* O *Facade* inclui apenas a classe principal; os subsistemas são tratados como componentes externos ao padrão.

## Diagramas UML

Gerados a partir do código, sem LLM: classes e relações extraídas dos arquivos, papéis vindos das fichas verificadas (`?` = possível).

### Composite: `src/headfirst/designpatterns/composite/menu`

```mermaid
classDiagram
  class Menu {
    <<Composite>>
    +add()
    +remove()
    +getChild()
    +getName()
    +getDescription()
    +print()
  }
  class MenuComponent {
    <<Component>>
    +add()
    +remove()
    +getChild()
    +getName()
    +getDescription()
    +getPrice()
  }
  class MenuItem {
    <<Leaf>>
    +getName()
    +getDescription()
    +getPrice()
    +isVegetarian()
    +print()
  }
  MenuComponent <|-- Menu
  Menu o-- "*" MenuComponent
  MenuComponent <|-- MenuItem
```

### Decorator: `src/headfirst/designpatterns/decorator/starbuzz`

```mermaid
classDiagram
  class Beverage {
    <<Component>>
    +getDescription()
    +cost()
  }
  class CondimentDecorator {
    <<ConcreteDecorator>>
    +getDescription()
  }
  class DarkRoast {
    <<ConcreteComponent>>
    +cost()
  }
  class Milk {
    <<ConcreteDecorator>>
    +getDescription()
    +cost()
  }
  class Mocha {
    <<ConcreteDecorator>>
    +getDescription()
    +cost()
  }
  Beverage <|-- CondimentDecorator
  CondimentDecorator --> Beverage
  Beverage <|-- DarkRoast
  CondimentDecorator <|-- Milk
  CondimentDecorator <|-- Mocha
```

### Facade: `src/headfirst/designpatterns/facade/hometheater`

```mermaid
classDiagram
  class HomeTheaterFacade {
    <<Facade>>
    +watchMovie()
    +endMovie()
    +listenToRadio()
    +endRadio()
  }
  class Amplifier
  class Tuner
  class StreamingPlayer
  class CdPlayer
  class Projector
  class TheaterLights
  class Screen
  class PopcornPopper
  HomeTheaterFacade --> Amplifier
  HomeTheaterFacade --> Tuner
  HomeTheaterFacade --> StreamingPlayer
  HomeTheaterFacade --> CdPlayer
  HomeTheaterFacade --> Projector
  HomeTheaterFacade --> TheaterLights
  HomeTheaterFacade --> Screen
  HomeTheaterFacade --> PopcornPopper
```

### Observer: `src/headfirst/designpatterns/combined/djview`

```mermaid
classDiagram
  class DJView {
    <<ConcreteObserver>>
    +createView()
    +createControls()
    +enableStopMenuItem()
    +disableStopMenuItem()
    +enableStartMenuItem()
    +disableStartMenuItem()
  }
  class BPMObserver {
    <<Observer?>>
    +updateBPM()
  }
  class BeatObserver {
    <<Observer?>>
    +updateBeat()
  }
  class BeatModelInterface {
    <<interface>>
  }
  class ControllerInterface {
    <<interface>>
  }
  class BeatBar
  BeatObserver <|.. DJView
  BPMObserver <|.. DJView
  DJView --> BeatModelInterface
  DJView --> ControllerInterface
  DJView --> BeatBar
```

### Observer: `src/headfirst/designpatterns/observer/simple`

```mermaid
classDiagram
  class Observer {
    <<Observer>>
    +update()
  }
  class SimpleObserver {
    <<ConcreteObserver>>
    +update()
    +display()
  }
  class SimpleSubject {
    <<ConcreteSubject>>
    +registerObserver()
    +removeObserver()
    +notifyObservers()
    +setValue()
  }
  class Subject {
    <<Subject>>
    +registerObserver()
    +removeObserver()
    +notifyObservers()
  }
  Observer <|.. SimpleObserver
  SimpleObserver --> Subject
  Subject <|.. SimpleSubject
  SimpleSubject o-- "*" Observer
```

### State: `src/headfirst/designpatterns/state/gumballstate`

```mermaid
classDiagram
  class GumballMachine {
    <<Context>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +getState()
    +getSoldOutState()
    +getNoQuarterState()
  }
  class State {
    <<State  interface>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +dispense()
    +refill()
  }
  class HasQuarterState {
    <<ConcreteState>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +dispense()
    +refill()
    +toString()
  }
  class NoQuarterState {
    <<ConcreteState>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +dispense()
    +refill()
    +toString()
  }
  class SoldOutState {
    <<ConcreteState>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +dispense()
    +refill()
    +toString()
  }
  class SoldState {
    <<ConcreteState>>
    +insertQuarter()
    +ejectQuarter()
    +turnCrank()
    +dispense()
    +refill()
    +toString()
  }
  GumballMachine --> State
  State <|.. HasQuarterState
  HasQuarterState --> GumballMachine
  State <|.. NoQuarterState
  NoQuarterState --> GumballMachine
  State <|.. SoldOutState
  SoldOutState --> GumballMachine
  State <|.. SoldState
  SoldState --> GumballMachine
```
