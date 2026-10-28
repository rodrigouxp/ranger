"""Verificador (critic): segunda opinião, mais estrita, sobre o que o detector marcou como encontrado.

Ele recebe SÓ a evidência bruta (outline e trechos) e o nome do padrão. Nunca vê a evidência,
os papéis nem a confiança do detector, para não ser influenciado pelo raciocínio dele.
"""
from llm_client import LimiteDeTokensAtingido
from result import Result

VERSAO_PROMPT = "verificador-v2"

SYSTEM_PROMPT = """Você é um revisor crítico e rigoroso de padrões de projeto. Recebe o nome de um padrão e a evidência bruta (outline de tipos, campos, assinaturas e trechos). Julgue só pela evidência; na dúvida, rejeite.
Critérios estritos:
- composite: tipo com coleção de filhos do mesmo tipo (ou da sua interface) e add/remove de filhos.
- chain_of_responsibility: handlers em sequência (campo next ou lista) e o processamento para quando um resolve.
- observer: ouvintes registrados, removidos e notificados em laço; a coleção não é do próprio tipo.
- state: o comportamento muda conforme o estado, representado por classes ou enum com transições. Campo int/boolean ou constantes NÃO é State.
- decorator: implementa a interface X, guarda um X e ACRESCENTA comportamento nos métodos de X. Se quase todos só repassam (instr=1), mesmo com lógica em métodos auxiliares, inicialização preguiçosa ou troca do alvo, é Proxy: rejeite.
- facade: classe que orquestra vários tipos de um subsistema atrás de poucos métodos.
Rejeite os vizinhos: Adapter, Proxy (só repassa ou controla acesso, sem acrescentar), Builder, Factory, Template Method e Null Object NÃO contam como estes padrões.
Variantes são aceitas (state_enum, chain em lista): confirme e cite a variante no motivo.
Responda SOMENTE com JSON puro: {"confirmado": true|false, "motivo": "1 frase"}"""


def _validar(dado):
    if not isinstance(dado.get("confirmado"), bool):
        return None
    return {"confirmado": dado["confirmado"], "motivo": str(dado.get("motivo", ""))[:300]}


class Verificador:

    def __init__(self, llm):
        self.llm = llm
        self.avisos = []

    def mensagem_usuario(self, resultado: Result) -> str:
        cand = resultado.candidato
        return (
            f"Padrão a verificar: {resultado.padrao}\n"
            f"Classes do candidato: {', '.join(cand.tipos)}\n"
            f"Evidência bruta:\n{cand.evidencia_bruta()}"
        )

    def verificar(self, resultado: Result) -> Result:
        """Preenche resultado.verificado e resultado.motivo_verificacao. Não levanta erro por resposta ruim."""
        try:
            dado = self.llm.perguntar_json(
                f"verificador:{resultado.padrao}", VERSAO_PROMPT, SYSTEM_PROMPT,
                self.mensagem_usuario(resultado), _validar,
                modelo=self.llm.modelo,  # o verificador usa o modelo forte, mesmo que os detectors usem o rápido
            )
        except LimiteDeTokensAtingido:
            resultado.motivo_verificacao = "não verificado: limite de tokens atingido"
            return resultado
        if dado is None:
            resultado.motivo_verificacao = "não verificado: resposta inválida do verificador"
            self.avisos.append(f"verificador: {resultado.candidato_id} sem resposta válida.")
            return resultado
        resultado.verificado = dado["confirmado"]
        resultado.motivo_verificacao = dado["motivo"]
        return resultado

    def estimar_tokens(self, resultados_possiveis: int, tokens_por_candidato: int) -> int:
        return resultados_possiveis * (len(SYSTEM_PROMPT) // 4 + tokens_por_candidato)
