"""Detector de Decorator (e separação de Proxy)."""
from estrutura import base_nome, campos_de_tipo, metodos_que_delegam
from pattern_detector import PatternDetector, montar_system_prompt

# Interfaces "de marcação": ter um campo desse tipo não indica decoração.
SUPERTIPOS_IGNORADOS = {"Serializable", "Cloneable", "Object", "Comparable"}


class DecoratorDetector(PatternDetector):
    nome = "decorator"
    versao_prompt = "decorator-v1"
    system_prompt = montar_system_prompt(
        "decorator",
        "Um tipo implementa a interface X, guarda um objeto X e repassa as chamadas a ele "
        "ACRESCENTANDO comportamento antes ou depois.",
        [
            "O tipo implementa/estende X e tem um campo do tipo X.",
            "Os métodos repassam ao campo e fazem algo a mais (instr maior que 1, efeitos extras).",
            "Se só repassa, ou só controla acesso/cria sob demanda, é proxy.",
        ],
        'Variante: "decorator" se acrescenta comportamento; "proxy" se só repassa (então encontrado=false).',
    )

    def candidatos(self, index) -> list:
        candidatos = []
        for tipo in index.todos():
            if tipo.tipo != "class":
                continue
            supertipos = index.nomes_supertipos(tipo) - SUPERTIPOS_IGNORADOS
            for campo in campos_de_tipo(tipo, supertipos):
                if base_nome(campo.tipo) == tipo.nome:
                    continue
                delegam = metodos_que_delegam(tipo, campo.nome)
                # delegação indireta (ex.: delegate().info()) aparece como chamada "f()."
                delegam_por_metodo = [m for m in tipo.metodos if not m.construtor and any(c.split(".")[0].endswith("()") for c in m.chama)]
                nome_sugere = any(p in tipo.nome.lower() for p in ("decorator", "wrapper"))
                pontuacao = 3 + min(len(delegam) + len(delegam_por_metodo), 6) + (3 if nome_sugere else 0)

                componente = base_nome(campo.tipo)
                irmaos = [t for t in index.subtipos(componente) if t is not tipo][:2]
                trechos = []
                for m in (delegam + delegam_por_metodo)[:2]:
                    trecho = index.corpo_do_metodo(tipo, m, 8)
                    if trecho:
                        trechos.append(trecho)
                candidatos.append(self.novo_candidato(index, tipo, [componente] + irmaos, pontuacao, trechos))
        return candidatos
