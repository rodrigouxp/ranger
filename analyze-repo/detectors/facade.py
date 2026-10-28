"""Detector de Facade."""
from estrutura import base_nome, metodos_publicos, raiz_da_chamada
from pattern_detector import PatternDetector, montar_system_prompt

MAX_METODOS_PUBLICOS = 12   # uma fachada expõe poucos métodos


class FacadeDetector(PatternDetector):
    nome = "facade"
    versao_prompt = "facade-v2"
    system_prompt = montar_system_prompt(
        "facade",
        "Uma classe oferece uma interface simples a um subsistema de vários tipos, "
        "repassando o trabalho a eles.",
        [
            "A classe usa (campos ou corpo dos métodos) vários tipos distintos do subsistema; "
            "envolver um único tipo NÃO é facade (seria adapter/proxy).",
            "Expõe poucos métodos públicos.",
            "Esses métodos orquestram ou repassam chamadas aos tipos do subsistema.",
        ],
    )

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            nome_sugere = "facade" in tipo.nome.lower() or "fachada" in tipo.nome.lower()
            if tipo.tipo != "class" and not nome_sugere:
                continue
            # o subsistema não inclui a própria classe nem a sua família de herança
            excluidos = {tipo.nome} | index.nomes_supertipos(tipo) | {s.nome for s in index.subtipos(tipo.nome)}
            # tipos aninhados (ex.: classes internas de implementação) fazem parte da classe, não do subsistema
            excluidos |= {t.nome for t in index.todos() if t.externo and (t.externo == tipo.nome or t.externo.startswith(tipo.nome + "."))}
            # Subsistema = tipos para os quais a classe DELEGA de fato: o tipo de um campo que recebe chamadas
            # (campo.metodo()) ou um tipo chamado de forma estática (Tipo.metodo()). Só citar ou instanciar um
            # tipo não conta, senão uma classe que usa um tipo auxiliar viraria "fachada".
            tipo_do_campo = {c.nome: base_nome(c.tipo) for c in tipo.campos}
            delegados = []
            for metodo in tipo.metodos:
                for chamada in metodo.chama:
                    raiz = raiz_da_chamada(chamada)
                    nome = tipo_do_campo.get(raiz) or (raiz if raiz[:1].isupper() else None)
                    alvo = index.buscar(nome, tipo.pacote) if nome else None
                    if alvo is not None and nome not in excluidos and alvo.tipo != "enum" and alvo not in delegados:
                        delegados.append(alvo)
            dependencias = delegados

            publicos = metodos_publicos(tipo)
            delegam = [m for m in publicos if m.chama]
            estrutura_ok = (
                len(dependencias) >= 3
                and 1 <= len(publicos) <= MAX_METODOS_PUBLICOS
                and len(delegam) * 2 >= len(publicos)
            )
            if estrutura_ok or nome_sugere:
                pontuacao = len(dependencias) + len(delegam) + (3 if nome_sugere else 0)
                candidatos.append(self.novo_candidato(index, tipo, [d.nome for d in dependencias[:5]], pontuacao))
        return candidatos
