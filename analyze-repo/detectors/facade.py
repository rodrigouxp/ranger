"""Detector de Facade."""
from estrutura import metodos_publicos, tipos_mencionados
from pattern_detector import PatternDetector, montar_system_prompt

MAX_METODOS_PUBLICOS = 12   # uma fachada expõe poucos métodos


class FacadeDetector(PatternDetector):
    nome = "facade"
    versao_prompt = "facade-v1"
    system_prompt = montar_system_prompt(
        "facade",
        "Uma classe oferece uma interface simples a um subsistema de vários tipos, "
        "repassando o trabalho a eles.",
        [
            "A classe usa (campos ou corpo dos métodos) vários tipos distintos do subsistema.",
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
            usados = []
            for campo in tipo.campos:
                usados += tipos_mencionados(campo.tipo)
            for metodo in tipo.metodos:
                usados += metodo.tipos_usados
            dependencias = []
            for nome in dict.fromkeys(usados):
                alvo = index.buscar(nome, tipo.pacote)
                if nome not in excluidos and alvo is not None and alvo.tipo != "enum" and alvo not in dependencias:
                    dependencias.append(alvo)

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
