"""Cliente de LLM (Groq) usado por detectors e verificador, e livro-caixa de tokens de TODOS os nós.

Cuida de: configuração por variáveis de ambiente, cache em disco, contagem de tokens,
limite global de tokens, limite de tokens por minuto e a regra "JSON inválido: tenta 1 vez de novo,
depois descarta". Não usa tool calling nem loops: cada pergunta é UMA chamada.

O llm.py (planner, writer, reviewer) tem as próprias chamadas via LangChain, mas registra o consumo
aqui (registrar_uso) e usa o mesmo cache e o mesmo limitador: por isso há UM contador de tokens.

Variáveis de ambiente (podem ficar num arquivo .env, veja .env.example):
  GROQ_API_KEY            chave da API (obrigatória fora do --dry_run)
  LLM_MODEL               modelo forte, usado no verificador (padrão: openai/gpt-oss-120b)
  LLM_MODEL_DETECTOR      modelo dos detectors, a maior parte das chamadas (padrão: o mesmo de LLM_MODEL)
  LLM_MAX_TOKENS_SAIDA    limite de tokens da resposta (padrão: 300)
  LLM_REASONING_EFFORT    esforço de raciocínio de modelos gpt-oss (padrão: low; vazio desliga)
  LLM_MAX_RETRIES         tentativas do SDK em erro 429/5xx, esperando o tempo que a Groq pedir (padrão: 8)
  LLM_TPM                 teto de tokens por minuto por modelo (padrão 8000, o plano gratuito da Groq; 0 desliga)
  CACHE_DIR               pasta dos caches em disco (padrão: .cache ao lado do código)
"""
import hashlib
import json
import os
import re
import threading
import time

# Usa os certificados do sistema (Windows/macOS) em vez do pacote do certifi. Sem isso, antivírus e redes que
# interceptam HTTPS fazem toda chamada à Groq falhar com "CERTIFICATE_VERIFY_FAILED". Se faltar, segue sem.
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

MODELO_PADRAO = "openai/gpt-oss-120b"
MENSAGEM_SEM_CONEXAO = ("Não foi possível conectar à Groq (APIConnectionError). Verifique a internet e o certificado SSL "
                        "(antivírus ou proxy que intercepta HTTPS). Rode 'pip install truststore' e tente de novo.")
PASTA_CACHE_PADRAO = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")


class LimiteDeTokensAtingido(Exception):
    """Sinaliza que o --max_tokens_total foi alcançado; quem chamou deve parar e reportar o que já fez."""


class ErroLLM(Exception):
    """Erro fatal da LLM (chave ausente ou inválida). O main mostra a mensagem, sem stack trace."""


def extrair_json(texto: str):
    """Pega o objeto JSON de uma resposta, tolerando cercas de código (```json) e texto em volta."""
    if not texto:
        return None
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim <= inicio:
        return None
    try:
        dado = json.loads(texto[inicio:fim + 1])
    except ValueError:
        return None
    return dado if isinstance(dado, dict) else None


class LimitadorTokens:
    """Janela deslizante de 60 s: espera antes de uma chamada que estouraria o teto de tokens/min do modelo.

    Sem isso a Groq responde 429 (ou 413, se UM pedido passar do teto) e o SDK fica repetindo. Aqui evitamos o erro.
    """

    def __init__(self, tpm=None):
        self.tpm = int(os.environ.get("LLM_TPM") or 8000) if tpm is None else tpm
        self._janela = {}                     # modelo -> [[instante, tokens], ...]
        self._trava = threading.Lock()

    def reservar(self, modelo: str, estimativa: int):
        """Bloqueia até a estimativa caber na janela. Devolve a reserva, para ajustar() corrigir com o valor real."""
        if self.tpm <= 0:
            return None
        estimativa = min(estimativa, self.tpm)
        while True:
            with self._trava:
                agora = time.monotonic()
                eventos = [e for e in self._janela.get(modelo, []) if agora - e[0] < 60]
                self._janela[modelo] = eventos
                if sum(e[1] for e in eventos) + estimativa <= self.tpm:
                    reserva = [agora, estimativa]
                    eventos.append(reserva)
                    return reserva
                espera = 60 - (agora - eventos[0][0]) + 0.3
            time.sleep(max(0.3, espera))

    @staticmethod
    def ajustar(reserva, tokens_reais: int):
        if reserva is not None:
            reserva[1] = tokens_reais


# Um só limitador para o processo: llm.py e este módulo disputam o mesmo teto por modelo.
LIMITADOR = LimitadorTokens()


class LLMClient:

    def __init__(self, modelo=None, chave=None, cache_dir=None, max_tokens_total=None, max_tokens_saida=None, usar_cache=True):
        self.modelo = modelo or os.environ.get("LLM_MODEL") or MODELO_PADRAO
        # Os detectors podem usar um modelo mais barato; o verificador (poucas chamadas) fica com o forte.
        self.modelo_detector = os.environ.get("LLM_MODEL_DETECTOR") or self.modelo
        self.chave = chave or os.environ.get("GROQ_API_KEY")
        self.cache_dir_base = cache_dir or os.environ.get("CACHE_DIR") or PASTA_CACHE_PADRAO   # índice, llm e fichas ficam dentro dela
        self.cache_dir = os.path.join(self.cache_dir_base, "llm")
        self.max_tokens_total = max_tokens_total
        self.max_tokens_saida = max_tokens_saida or int(os.environ.get("LLM_MAX_TOKENS_SAIDA") or 300)
        self.max_retries = int(os.environ.get("LLM_MAX_RETRIES") or 8)
        self.usar_cache = usar_cache
        self.avisos = []
        # uso por rótulo (ex.: "composite" ou "verificador:composite")
        self.uso = {}
        self._cliente = None
        # Os detectors podem rodar em paralelo (grafo com concorrência > 1): os contadores precisam de trava.
        self._trava = threading.Lock()

    # ---------- contabilidade de tokens ----------

    def _somar(self, rotulo, **valores):
        with self._trava:
            registro = self.uso.setdefault(rotulo, {"entrada": 0, "saida": 0, "chamadas": 0, "chamadas_cache": 0})
            for chave, valor in valores.items():
                registro[chave] += valor

    def registrar_uso(self, rotulo: str, entrada: int, saida: int, chamadas: int = 1, chamadas_cache: int = 0):
        """Usado pelo llm.py (planner, writer, reviewer) para somar o consumo dele no mesmo contador."""
        self._somar(rotulo, entrada=entrada, saida=saida, chamadas=chamadas, chamadas_cache=chamadas_cache)

    @staticmethod
    def no_do_rotulo(rotulo: str) -> str:
        """Agrupa os rótulos por nó do pipeline: planner, analyzer (detectores e fichas), verificador, writer, reviewer."""
        if rotulo.startswith("verificador"):
            return "verificador"
        return rotulo if rotulo in ("planner", "writer", "reviewer") else "analyzer"

    def uso_por_no(self) -> dict:
        nos = {n: {"entrada": 0, "saida": 0, "chamadas": 0, "chamadas_cache": 0}
               for n in ("planner", "analyzer", "verificador", "writer", "reviewer")}
        with self._trava:
            for rotulo, u in self.uso.items():
                for chave, valor in u.items():
                    nos[self.no_do_rotulo(rotulo)][chave] += valor
        return nos

    @property
    def tokens_usados(self) -> int:
        return sum(u["entrada"] + u["saida"] for u in list(self.uso.values()))

    @property
    def limite_atingido(self) -> bool:
        return self.max_tokens_total is not None and self.tokens_usados >= self.max_tokens_total

    # ---------- cache em disco ----------

    def _arquivo_cache(self, modelo, versao_prompt, texto_usuario):
        # chave = hash(modelo + versão do prompt + outline): trocar de modelo ou de prompt invalida o cache
        chave = hashlib.sha256(f"{modelo}\n{versao_prompt}\n{texto_usuario}".encode("utf-8")).hexdigest()
        return os.path.join(self.cache_dir, chave + ".json")

    def _ler_cache(self, caminho):
        if not self.usar_cache or not os.path.isfile(caminho):
            return None
        try:
            with open(caminho, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    # Cache genérico para o llm.py (texto ou JSON). A chave inclui modelo, versão e a mensagem inteira.
    def cache_obter(self, rotulo, modelo, versao, texto):
        achado = self._ler_cache(self._arquivo_cache(modelo, versao, texto))
        if achado is not None:
            self._somar(rotulo, chamadas_cache=1)
        return achado

    def cache_gravar(self, modelo, versao, texto, valor):
        self._gravar_cache(self._arquivo_cache(modelo, versao, texto), valor)

    def _gravar_cache(self, caminho, resposta):
        if not self.usar_cache:
            return
        os.makedirs(self.cache_dir, exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(resposta, f, ensure_ascii=False)

    # ---------- chamada à API ----------

    def exigir_chave(self):
        """Falha cedo, com mensagem clara, se não houver chave de API."""
        if not self.chave:
            raise ErroLLM("Defina a variável de ambiente GROQ_API_KEY com a sua chave da Groq (ou use --dry_run).")

    def _chamar_api(self, system: str, usuario: str, max_tokens: int, modelo: str):
        """Uma chamada à API. Devolve (texto, tokens_entrada, tokens_saida). Separado para facilitar testes."""
        if self._cliente is None:
            self.exigir_chave()
            from groq import Groq
            # max_retries alto: em erro 429 (limite de tokens/min) o SDK espera o tempo que a Groq informa e repete.
            self._cliente = Groq(api_key=self.chave, max_retries=self.max_retries)
        # O raciocínio do gpt-oss conta nos tokens de saída; "low" basta para estas tarefas curtas.
        raciocinio = os.environ.get("LLM_REASONING_EFFORT", "low" if "gpt-oss" in modelo else "")
        extra = {"reasoning_effort": raciocinio} if raciocinio else {}
        reserva = LIMITADOR.reservar(modelo, (len(system) + len(usuario)) // 3 + max_tokens)
        try:
            resposta = self._cliente.chat.completions.create(
                model=modelo,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": usuario}],
                temperature=0,
                max_completion_tokens=max_tokens,
                response_format={"type": "json_object"},  # garante JSON sintaticamente válido
                extra_body=extra or None,
            )
        except Exception as erro:
            if type(erro).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                raise ErroLLM("A Groq recusou a chave de API (GROQ_API_KEY inválida ou sem permissão).")
            if type(erro).__name__ == "APIConnectionError":   # sem conexão não adianta seguir: todas as chamadas falhariam
                raise ErroLLM(MENSAGEM_SEM_CONEXAO)
            raise
        uso = resposta.usage
        LIMITADOR.ajustar(reserva, (uso.prompt_tokens + uso.completion_tokens) if uso else 0)
        return (resposta.choices[0].message.content or ""), (uso.prompt_tokens if uso else 0), (uso.completion_tokens if uso else 0)

    def perguntar_json(self, rotulo: str, versao_prompt: str, system: str, usuario: str, validar, modelo: str | None = None):
        """Faz UMA pergunta e devolve o dict validado, ou None se a resposta não prestar.

        'validar' recebe o dict bruto e devolve o dict normalizado, ou None se for inválido.
        'modelo' escolhe o modelo da chamada (padrão: o dos detectors).
        Ordem: cache -> checa limite -> chamada -> (se inválido) 1 nova tentativa -> descarta.
        """
        modelo = modelo or self.modelo_detector
        arquivo = self._arquivo_cache(modelo, versao_prompt, usuario)

        em_cache = self._ler_cache(arquivo)
        if em_cache is not None:
            self._somar(rotulo, chamadas_cache=1)
            return em_cache

        pedido = usuario
        for tentativa in (1, 2):
            if self.limite_atingido:
                raise LimiteDeTokensAtingido()
            # Na 2ª tentativa dobramos o limite de saída: a causa mais comum de JSON quebrado é o corte por tamanho.
            max_tokens = self.max_tokens_saida * tentativa
            try:
                texto, t_entrada, t_saida = self._chamar_api(system, pedido, max_tokens, modelo)
            except ErroLLM:
                raise
            except Exception as erro:
                with self._trava:
                    self.avisos.append(f"{rotulo}: falha na chamada à LLM ({type(erro).__name__}: {str(erro)[:120]})")
                return None
            self._somar(rotulo, chamadas=1, entrada=t_entrada, saida=t_saida)

            dado = extrair_json(texto)
            dado = validar(dado) if dado is not None else None
            if dado is not None:
                self._gravar_cache(arquivo, dado)
                return dado
            pedido = usuario + "\n\nResponda só o JSON, sem nenhum texto fora dele."

        with self._trava:
            self.avisos.append(f"{rotulo}: resposta da LLM não era um JSON válido; candidato descartado.")
        return None
