"""Interface PatternDetector e o fluxo comum a todos os detectors.

Cada detector tem 3 partes:
  (a) pré-filtro estático  -> candidatos(): gera candidatos sem gastar tokens;
  (b) prompt curto de LLM  -> system_prompt fixo + outline do candidato;
  (c) conversão da resposta -> Result.
O fluxo (a) -> (b) -> (c) é igual para todos e fica em detect(); cada detector só implementa o pré-filtro,
o texto do prompt e, se precisar, o ajuste fino do Result.
"""
from abc import ABC, abstractmethod

from estrutura import base_nome
from llm_client import LimiteDeTokensAtingido
from result import Candidato, Result

LEGENDA_OUTLINE = (
    "Cada método pode trazer {instr=nº de instruções, itera=campos percorridos em laço, "
    "chama=alvos chamados, escreve=campos atribuídos}."
)

FORMATO_SAIDA = (
    'Responda SOMENTE com JSON puro, sem texto fora dele: {"padrao": "%s", "encontrado": true|false, '
    '"variante": string|null, "papeis": {"Classe": "papel"}, '
    '"evidencia": "no máximo 2 frases citando campos ou métodos concretos", "confianca": 0 a 1}. '
    "Se o padrão não se aplica: encontrado=false e papeis={}."
)


# Definição e critérios de cada padrão, guardados quando o system_prompt do detector é montado.
# É a ÚNICA fonte desses textos: o prompts.py (fichas, planner, reviewer) lê daqui em vez de repetir.
DEFINICOES = {}


def criterios_dos_padroes(nomes=None) -> str:
    """Texto com a definição e os critérios dos padrões, para os prompts dos outros agentes."""
    linhas = []
    for nome, (definicao, criterios) in DEFINICOES.items():
        if nomes is None or nome in nomes:
            linhas.append(f"- {nome}: {definicao}")
            linhas += [f"  {i}. {c}" for i, c in enumerate(criterios, 1)]
    return chr(10).join(linhas)


def montar_system_prompt(nome: str, definicao: str, criterios: list, variantes: str = "") -> str:
    """Monta o system prompt FIXO do detector (mesmo texto em toda chamada, para aproveitar cache de prompt)."""
    DEFINICOES[nome] = (definicao, list(criterios))
    linhas = [
        "Você é um detector de padrões de projeto. Analise APENAS o outline recebido "
        "(tipos, campos, assinaturas); não invente classes.",
        f"Padrão: {nome}. {definicao}",
        "Critérios:",
        *[f"{i}. {c}" for i, c in enumerate(criterios, 1)],
    ]
    if variantes:
        linhas.append(variantes)
    linhas += [LEGENDA_OUTLINE, FORMATO_SAIDA % nome]
    return "\n".join(linhas)


class PatternDetector(ABC):
    nome = ""              # chave do padrão (ex.: "composite")
    versao_prompt = "1"    # mude ao alterar o prompt, para invalidar o cache de respostas
    system_prompt = ""
    variantes_validas = ()

    def __init__(self, max_candidatos: int = 15):
        self.max_candidatos = max_candidatos
        self.avisos = []
        self.nao_analisados = 0     # candidatos que ficaram sem análise por causa do limite de tokens
        self.interrompido = False

    # ---------- (a) pré-filtro estático ----------

    @abstractmethod
    def candidatos(self, index) -> list:
        """Candidatos (lista de Candidato) ordenados do mais para o menos suspeito. Sem LLM."""

    def unicos(self, index) -> list:
        """Todos os candidatos, sem repetição, do mais para o menos suspeito (ainda sem o corte de max_candidatos)."""
        vistos, unicos = set(), []
        for c in sorted(self.candidatos(index), key=lambda c: (-c.pontuacao, c.id)):
            chave = (frozenset(c.tipos), c.pre_resultado is not None)
            if chave not in vistos:
                vistos.add(chave)
                unicos.append(c)
        return unicos

    def selecionar(self, index) -> list:
        """Candidatos efetivamente analisados: sem repetição e limitados a max_candidatos."""
        unicos = self.unicos(index)
        # O limite vale só para candidatos que gastam LLM; os pré-decididos são de graça e ficam todos.
        com_llm = [c for c in unicos if c.pre_resultado is None][: self.max_candidatos]
        return com_llm + [c for c in unicos if c.pre_resultado is not None]

    def novo_candidato(self, index, central, prioritarios=(), pontuacao=0.0, trechos=None, sufixo="") -> Candidato:
        """Monta o Candidato: o tipo central + os tipos relacionados, já em forma de outline."""
        grupo = index.agrupar(central, prioritarios)
        return Candidato(
            id=f"{self.nome}:{central.nome}{sufixo}",
            tipos=[t.nome for t in grupo],
            arquivos={t.nome: t.arquivo for t in grupo},
            outline=index.renderizar_grupo(grupo),
            trechos=trechos or [],
            pontuacao=pontuacao,
        )

    # ---------- (b) prompt ----------

    def mensagem_usuario(self, cand: Candidato) -> str:
        return f"Candidato (grupo de classes relacionadas):\n{cand.evidencia_bruta()}"

    def estimar_tokens(self, cands) -> dict:
        """Estimativa grosseira (1 token ~ 4 caracteres), usada só no --dry_run."""
        entrada = sum((len(self.system_prompt) + len(self.mensagem_usuario(c))) // 4 for c in cands if c.pre_resultado is None)
        return {"entrada": entrada, "chamadas": sum(1 for c in cands if c.pre_resultado is None)}

    # ---------- (c) conversão da resposta ----------

    def _validador(self, cand: Candidato):
        """Cria a função que confere/normaliza o JSON da LLM para este candidato."""
        def validar(dado):
            if not isinstance(dado.get("encontrado"), bool):
                return None
            papeis = dado.get("papeis") if isinstance(dado.get("papeis"), dict) else {}
            # só aceitamos classes que realmente estão no candidato (a LLM pode alucinar nomes)
            papeis = {base_nome(k): str(v) for k, v in papeis.items() if base_nome(k) in cand.tipos}
            try:
                confianca = min(1.0, max(0.0, float(dado.get("confianca", 0))))
            except (TypeError, ValueError):
                confianca = 0.0
            # variante fora da lista do detector (ou qualquer uma, se a lista é vazia) vira None: a LLM não inventa nomes
            variante = dado.get("variante")
            variante = str(variante) if str(variante) in self.variantes_validas else None
            return {
                "encontrado": dado["encontrado"],
                "variante": variante,
                "papeis": papeis,
                "evidencia": str(dado.get("evidencia", ""))[:400],
                "confianca": confianca,
            }
        return validar

    def converter(self, cand: Candidato, dado: dict) -> Result:
        resultado = Result(
            padrao=self.nome, encontrado=dado["encontrado"], variante=dado["variante"],
            papeis=dado["papeis"], evidencia=dado["evidencia"], confianca=dado["confianca"],
            candidato_id=cand.id, classes=list(dado["papeis"]), candidato=cand,
        )
        if resultado.encontrado and not resultado.classes:
            resultado.encontrado = False
            resultado.motivo_descarte = "a resposta não citou nenhuma classe do candidato"
        return self.ajustar(cand, resultado)

    def ajustar(self, cand: Candidato, resultado: Result) -> Result:
        """Gancho para regras próprias do padrão (ex.: flag de estado nunca é confirmada)."""
        return resultado

    # ---------- fluxo completo ----------

    def analisar(self, cand: Candidato, llm) -> Result:
        """Analisa UM candidato: devolve o pré-resultado, ou uma chamada de LLM convertida em Result.

        Levanta LimiteDeTokensAtingido; quem chama decide o que fazer. É o que o nó analyzer do grafo usa (um por Send).
        """
        if cand.pre_resultado is not None:      # já decidido pelo pré-filtro, sem gastar tokens
            return cand.pre_resultado
        dado = llm.perguntar_json(
            self.nome, self.versao_prompt, self.system_prompt,
            self.mensagem_usuario(cand), self._validador(cand),
        )
        if dado is None:
            self.avisos.append(f"{self.nome}: candidato {cand.id} descartado (resposta inválida).")
            return Result(
                padrao=self.nome, encontrado=False, candidato_id=cand.id, classes=[],
                motivo_descarte="resposta da LLM inválida ou falha na chamada", candidato=cand,
            )
        return self.converter(cand, dado)

    def detect(self, index, llm, emitir=None) -> list:
        """Roda o detector: pré-filtro -> uma chamada de LLM por candidato -> lista de Result."""
        emitir = emitir or (lambda *a: None)
        cands = self.selecionar(index)
        emitir(f"detector:{self.nome}", "candidatos", len(cands))

        resultados = []
        for i, cand in enumerate(cands, 1):
            try:
                resultados.append(self.analisar(cand, llm))
            except LimiteDeTokensAtingido:
                self.interrompido = True
                self.nao_analisados = sum(1 for c in cands[i - 1:] if c.pre_resultado is None)
                self.avisos.append(f"{self.nome}: limite de tokens atingido; {self.nao_analisados} candidatos ficaram sem análise.")
                break
            emitir(f"detector:{self.nome}", "analisados", i)
        return resultados
