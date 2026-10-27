"""Detector de Observer."""
from estrutura import (
    VERBOS_ADICIONAR, VERBOS_REMOVER, campos_colecao_de, elementos,
    metodos_que_mutam, metodos_que_percorrem,
)
from pattern_detector import PatternDetector, montar_system_prompt


class ObserverDetector(PatternDetector):
    nome = "observer"
    versao_prompt = "observer-v1"
    system_prompt = montar_system_prompt(
        "observer",
        "Um sujeito guarda uma lista de ouvintes, permite registrá-los e removê-los, "
        "e os notifica quando algo muda.",
        [
            "Interface/tipo de ouvinte com método(s) de callback.",
            "O sujeito tem campo coleção de ouvintes e métodos de registrar e remover.",
            "Um método do sujeito percorre a coleção chamando o ouvinte (notificar).",
            "A coleção NÃO é do próprio tipo do sujeito (isso seria composite).",
        ],
    )

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            if tipo.tipo == "enum":
                continue
            proprios = {tipo.nome} | index.nomes_supertipos(tipo)
            for campo in campos_colecao_de(tipo, set(index.por_nome)):
                ouvintes = [e for e in elementos(campo.tipo) if e not in proprios and index.buscar(e, tipo.pacote) is not None]
                if not ouvintes:
                    continue  # coleção do próprio tipo é composite; coleção de tipos externos não dá para analisar
                registram = metodos_que_mutam(tipo, campo.nome, VERBOS_ADICIONAR)
                removem = metodos_que_mutam(tipo, campo.nome, VERBOS_REMOVER)
                # notificar = percorrer a coleção chamando um método num elemento (variável local do laço, como "l.update()")
                nomes_campos = {c.nome for c in tipo.campos}
                notificam = [m for m in metodos_que_percorrem(tipo, campo.nome) if self._chama_elemento(m, nomes_campos)]
                if not (notificam and (registram or removem)):
                    continue
                pontuacao = 2 + bool(registram) + bool(removem) + bool(notificam)
                alvo = index.buscar(ouvintes[0], tipo.pacote)
                pontuacao += 1 if alvo.abstrato else 0
                relacionados = ouvintes + index.subtipos(ouvintes[0])[:2]
                candidatos.append(self.novo_candidato(index, tipo, relacionados, pontuacao))
        return candidatos

    @staticmethod
    def _chama_elemento(metodo, nomes_campos) -> bool:
        for chamada in metodo.chama:
            raiz = chamada.split(".")[0]
            if raiz not in nomes_campos and raiz != "this" and not raiz[:1].isupper() and not raiz.endswith("()"):
                return True
        return False
