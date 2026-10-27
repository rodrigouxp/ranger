"""Detector de Composite."""
from estrutura import VERBOS_ADICIONAR, VERBOS_REMOVER, campos_colecao_de, elementos, metodos_que_mutam
from pattern_detector import PatternDetector, montar_system_prompt


class CompositeDetector(PatternDetector):
    nome = "composite"
    versao_prompt = "composite-v1"
    system_prompt = montar_system_prompt(
        "composite",
        "Um tipo contém uma coleção de filhos do mesmo tipo (ou da mesma interface/base) e é tratado "
        "de forma uniforme com eles.",
        [
            "Campo coleção cujo elemento é o próprio tipo ou um supertipo dele.",
            "Métodos add/remove (ou equivalentes) que alteram essa coleção.",
            "Operações do componente percorrem ou repassam aos filhos.",
        ],
    )

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            if tipo.tipo == "enum":
                continue
            # "mesmo tipo" inclui o próprio tipo e todos os seus supertipos (a interface do componente)
            nomes = {tipo.nome} | index.nomes_supertipos(tipo)
            for campo in campos_colecao_de(tipo, nomes):
                adicionam = metodos_que_mutam(tipo, campo.nome, VERBOS_ADICIONAR)
                removem = metodos_que_mutam(tipo, campo.nome, VERBOS_REMOVER)
                pontuacao = 2 + 2 * bool(adicionam) + 2 * bool(removem)
                # o componente é o tipo guardado na coleção; suas outras implementações (folhas) entram no grupo
                componentes = [e for e in elementos(campo.tipo) if e in nomes]
                folhas = []
                for comp in componentes:
                    folhas += [t for t in index.subtipos(comp) if t is not tipo][:2]
                candidatos.append(self.novo_candidato(index, tipo, componentes + folhas, pontuacao))
        return candidatos
