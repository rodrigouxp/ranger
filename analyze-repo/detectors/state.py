"""Detector de State, com as variantes state_classico, state_enum e flag_de_estado.

A variante flag_de_estado (um campo int/boolean/string alterado por métodos, mais constantes) NÃO é o padrão State.
Ela é reconhecida já no pré-filtro, e vira um Result descartado sem gastar tokens.
"""
from estrutura import base_nome, eh_colecao, eh_primitivo, metodos_que_escrevem
from pattern_detector import PatternDetector, montar_system_prompt
from result import Candidato, Result


class StateDetector(PatternDetector):
    nome = "state"
    versao_prompt = "state-v2"
    variantes_validas = ("state_classico", "state_enum", "flag_de_estado")
    system_prompt = montar_system_prompt(
        "state",
        "Um contexto delega seu comportamento a um objeto de estado atual, que muda quando o estado muda.",
        [
            "Clássico: hierarquia de estados (interface/base com 2 ou mais subtipos) e um contexto com campo dela, reatribuído.",
            "Enum: enum de estados (2 ou mais constantes) guardado num campo reatribuído, ou com transições (tabela/método).",
            "O comportamento varia conforme o estado; um campo int/boolean ou constantes NÃO é State.",
        ],
        'Variante: "state_classico" ou "state_enum"; "flag_de_estado" implica encontrado=false.',
    )

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            if tipo.tipo == "class":
                candidatos += self._classico_e_enum(index, tipo)
                candidatos += self._flags(tipo)
            elif tipo.tipo == "enum":
                candidatos += self._enum_com_transicoes(index, tipo)
        return candidatos

    def _classico_e_enum(self, index, contexto) -> list:
        achados = []
        proprios = {contexto.nome} | index.nomes_supertipos(contexto)
        for campo in contexto.campos:
            # o estado atual é um campo de instância; campos static (ex.: o PROVIDER do LoggerFactory) não são estado do objeto
            if campo.constante or "static" in campo.modificadores or eh_colecao(campo.tipo) or eh_primitivo(campo.tipo):
                continue
            estado = index.buscar(base_nome(campo.tipo), contexto.pacote)
            if estado is None or estado.nome in proprios:
                continue
            escrevem = metodos_que_escrevem(contexto, campo.nome)
            if not escrevem:
                continue  # estado nunca trocado depois do construtor: não há transição
            if estado.tipo == "enum":
                if len(estado.constantes_enum) >= 2:
                    achados.append(self.novo_candidato(index, contexto, [estado], 3 + len(escrevem), sufixo=":enum"))
            else:
                subtipos = index.subtipos(estado.nome)
                if len(subtipos) >= 2:
                    achados.append(self.novo_candidato(index, contexto, [estado] + subtipos[:3], 3 + len(subtipos), sufixo=":classico"))
        return achados

    def _enum_com_transicoes(self, index, enum) -> list:
        if len(enum.constantes_enum) < 2:
            return []
        # tabela de transições: campo que cita o próprio enum (ex.: Map<Estado, Set<Estado>>)
        tem_tabela = any(enum.nome in campo.tipo for campo in enum.campos if not campo.constante)
        # ou método de instância que devolve o próprio enum (ex.: proximo())
        tem_metodo = any(base_nome(m.retorno) == enum.nome and "static" not in m.modificadores and not m.construtor for m in enum.metodos)
        if not (tem_tabela or tem_metodo):
            return []
        return [self.novo_candidato(index, enum, [], 2 + tem_tabela + tem_metodo, sufixo=":enum")]

    def _flags(self, tipo) -> list:
        achados = []
        for campo in tipo.campos:
            if campo.constante or not eh_primitivo(campo.tipo):
                continue
            escrevem = metodos_que_escrevem(tipo, campo.nome)
            constantes = [c for c in tipo.campos if c.constante and base_nome(c.tipo) == base_nome(campo.tipo)]
            if not escrevem or len(constantes) < 2:
                continue
            resultado = Result(
                padrao=self.nome, encontrado=False, variante="flag_de_estado",
                papeis={tipo.nome: "contexto com flag de estado"}, classes=[tipo.nome], confianca=0.9,
                evidencia=(f"Campo {campo.tipo} {campo.nome} alterado por {', '.join(m.nome for m in escrevem[:3])} "
                           f"e {len(constantes)} constantes do mesmo tipo."),
                candidato_id=f"state:{tipo.nome}:flag",
                motivo_descarte="flag_de_estado: campo primitivo com constantes não é o padrão State",
            )
            # candidato "pré-decidido": carrega o Result pronto, então detect() não chama a LLM para ele
            candidato = Candidato(id=resultado.candidato_id, tipos=[tipo.nome], arquivos={tipo.nome: tipo.arquivo},
                                  outline="", pontuacao=1, pre_resultado=resultado)
            resultado.candidato = candidato
            achados.append(candidato)
        return achados
