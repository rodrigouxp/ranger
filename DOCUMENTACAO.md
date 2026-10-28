## Visão geral  
O projeto JUnit 4 fornece a infraestrutura de testes unitários para Java, reunindo componentes que permitem a definição, execução e relato de testes. Diversas classes implementam padrões de design para organizar a complexidade da execução e do gerenciamento de regras.

## State  

- **Como funciona no projeto**: `Throwables` contém o enum `State` que representa o estado interno do processamento de stack‑trace; o código altera o estado conforme avança no tratamento da exceção.  

| Papel | Classe | Arquivo | Evidência | Confiança |
|-------|--------|---------|-----------|-----------|
| Context / State | `State` (enum) | `src/main/java/org/junit/internal/Throwables.java` | `State state = State.PROCESSING_OTHER_CODE; state = state.processStackTraceElement(...);` | confirmado |
| ConcreteState | `State.PROCESSING_OTHER_CODE` | mesmo arquivo | enum value usado como estado concreto | confirmado |

## Facade  

- **Como funciona no projeto**: `JUnit4TestCaseFacade` oferece uma interface compatível com JUnit 3 delegando chamadas para objetos `Description` do JUnit 4, simplificando a interação entre as duas versões.  
- **Como funciona no projeto**: `MaxCore` atua como fachada central que orquestra `JUnitCore`, `Request`, `SortingRequest` etc., expondo um método único que adiciona listeners e executa o runner.  

| Papel | Classe | Arquivo | Evidência | Confiança |
|-------|--------|---------|-----------|-----------|
| Facade | `JUnit4TestCaseFacade` | `src/main/java/junit/framework/JUnit4TestCaseFacade.java` | `implements Test, Describable; delegates to Description` | confirmado |
| Facade | `MaxCore` (core) | `src/main/java/org/junit/experimental/max/MaxCore.java` | `core.addListener(history.listener()); return core.run(sortRequest(request).getRunner());` | confirmado |

## Chain of Responsibility  

- **Como funciona no projeto**: `RuleChain` cria uma cadeia de regras de teste; o método `apply` delega a execução ao próximo `RunRules` da cadeia.  
- **Como funciona no projeto**: `BlockJUnit4ClassRunner` monta uma cadeia de `Statement` (ex.: `RunBefores → InvokeMethod → RunAfters`) que são executados sequencialmente, permitindo que cada elemento trate a chamada ou a repasse.  

| Papel | Classe | Arquivo | Evidência | Confiança |
|-------|--------|---------|-----------|-----------|
| Context / Handler | `RuleChain` (e `RunRules`) | `src/main/java/org/junit/rules/RuleChain.java` | `around builds list, apply uses RunRules` | confirmado |
| Context / Handler | `BlockJUnit4ClassRunner` (methodBlock) | `src/main/java/org/junit/runners/BlockJUnit4ClassRunner.java` | `methodBlock builds a chain of Statements (RunBefores → InvokeMethod → RunAfters)` | confirmado |

## Observações  

- O uso de `RuleChain` lembra o padrão **Decorator**, pois cada regra adiciona comportamento ao `Statement` subsequente.  
- `MaxCore` também pode ser visto como um **Mediator**, centralizando a comunicação entre componentes de execução.  
- O enum `State` em `Throwables` ilustra bem a separação de comportamentos por estado, facilitando a manutenção do código de tratamento de exceções.