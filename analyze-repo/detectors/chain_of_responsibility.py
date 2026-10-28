"""Detector de Chain of Responsibility (variantes "encadeada" e "lista")."""
from estrutura import (
    base_nome, campos_colecao_de, campos_de_tipo, elementos,
    metodos_que_delegam, metodos_que_escrevem, metodos_que_percorrem,
)
from pattern_detector import PatternDetector, montar_system_prompt


class ChainOfResponsibilityDetector(PatternDetector):
    nome = "chain_of_responsibility"
    versao_prompt = "chain-v3"
    variantes_validas = ("encadeada", "lista")
    system_prompt = montar_system_prompt(
        "chain_of_responsibility",
        "Handlers do mesmo tipo são ligados em sequência; a requisição passa por eles até um resolvê-la.",
        [
            "Encadeada: o tipo tem um campo do próprio tipo (ou da interface) usado como próximo.",
            "Lista: o tipo guarda coleção de handlers do mesmo contrato e a percorre em ordem.",
            "O percorrer para ou devolve quando um handler resolve (return/break ou resultado).",
            "Em papeis, inclua TODAS as classes do grupo recebido que participam da cadeia: a classe que guarda "
            "os handlers, a interface dos handlers (e subinterfaces, como filtros), as implementações concretas "
            "e o enum ou tipo de resultado que o método de execução devolve.",
        ],
        'Variante: "encadeada" ou "lista".',
    )

    def ajustar(self, cand, resultado):
        """O pré-filtro montou o grupo só com tipos ligados à cadeia (handlers, subtipos, tipos das assinaturas).
        A LLM decide SE há cadeia e a variante, mas varia de uma execução para outra ao listar os papéis;
        por isso, achada a cadeia, os tipos do grupo que ela esqueceu entram como participantes."""
        if resultado.encontrado:
            for tipo in cand.tipos:
                if tipo not in resultado.papeis:
                    resultado.papeis[tipo] = "participante (apontado pelo pré-filtro)"
                    resultado.classes.append(tipo)
        return resultado

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            if tipo.tipo == "enum":
                continue
            supertipos = index.nomes_supertipos(tipo)
            nomes = {tipo.nome} | supertipos

            # Variante encadeada: campo "next" do próprio tipo ou da sua interface
            for campo in campos_de_tipo(tipo, nomes):
                escrevem = metodos_que_escrevem(tipo, campo.nome)
                pontuacao = 3 + min(len(metodos_que_delegam(tipo, campo.nome)), 3) + bool(escrevem)
                candidatos.append(self.novo_candidato(index, tipo, [base_nome(campo.tipo)], pontuacao, sufixo=":encadeada"))

            # Variante lista: coleção de handlers (tipos do repositório) percorrida por um método que pode parar
            for campo in campos_colecao_de(tipo, set(index.por_nome)):
                percorrem = [m for m in metodos_que_percorrem(tipo, campo.nome)
                             if m.sai_do_laco or (m.retorno and m.retorno != "void")]
                if not percorrem:
                    continue
                handlers = [e for e in elementos(campo.tipo) if index.buscar(e, tipo.pacote) is not None]
                relacionados = list(handlers)
                for h in handlers:
                    alvo = index.buscar(h, tipo.pacote)
                    relacionados += index.subtipos(h)[:3]
                    # tipos usados nas assinaturas do handler (ex.: o enum que o execute devolve)
                    for m in alvo.metodos:
                        for t in [m.retorno] + [p["tipo"] for p in m.parametros]:
                            vizinho = index.buscar(base_nome(t), alvo.pacote)
                            if vizinho is not None and vizinho.nome != h and vizinho not in relacionados:
                                relacionados.append(vizinho)
                pontuacao = 2 + (2 if any(h in nomes for h in handlers) else 0) + sum(m.sai_do_laco for m in percorrem)
                candidatos.append(self.novo_candidato(index, tipo, relacionados[:6], pontuacao, sufixo=":lista"))
        return candidatos
