"""Cliente de LLM (Groq) usado por detectors e verificador.

Cuida de: configuração por variáveis de ambiente, cache em disco, contagem de tokens,
limite global de tokens e a regra "JSON inválido: tenta 1 vez de novo, depois descarta".
Não usa tool calling nem loops: cada pergunta é UMA chamada.

Variáveis de ambiente:
  GROQ_API_KEY            chave da API (obrigatória fora do --dry_run)
  LLM_MODEL               modelo (padrão: openai/gpt-oss-120b)
  LLM_MAX_TOKENS_SAIDA    limite de tokens da resposta (padrão: 300)
  LLM_REASONING_EFFORT    esforço de raciocínio de modelos gpt-oss (padrão: low; vazio desliga)
  CACHE_DIR               pasta dos caches em disco (padrão: .cache ao lado do código)
"""
import hashlib
import json
import os
import re

MODELO_PADRAO = "openai/gpt-oss-120b"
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


class LLMClient:

    def __init__(self, modelo=None, chave=None, cache_dir=None, max_tokens_total=None, max_tokens_saida=None, usar_cache=True):
        self.modelo = modelo or os.environ.get("LLM_MODEL") or MODELO_PADRAO
        self.chave = chave or os.environ.get("GROQ_API_KEY")
        self.cache_dir = os.path.join(cache_dir or os.environ.get("CACHE_DIR") or PASTA_CACHE_PADRAO, "llm")
        self.max_tokens_total = max_tokens_total
        self.max_tokens_saida = max_tokens_saida or int(os.environ.get("LLM_MAX_TOKENS_SAIDA") or 300)
        padrao_raciocinio = "low" if "gpt-oss" in self.modelo else ""
        self.esforco_raciocinio = os.environ.get("LLM_REASONING_EFFORT", padrao_raciocinio)
        self.usar_cache = usar_cache
        self.avisos = []
        # uso por rótulo (ex.: "composite" ou "verificador:composite")
        self.uso = {}
        self._cliente = None

    # ---------- contabilidade de tokens ----------

    def _registro(self, rotulo):
        return self.uso.setdefault(rotulo, {"entrada": 0, "saida": 0, "chamadas": 0, "chamadas_cache": 0})

    @property
    def tokens_usados(self) -> int:
        return sum(u["entrada"] + u["saida"] for u in self.uso.values())

    @property
    def limite_atingido(self) -> bool:
        return self.max_tokens_total is not None and self.tokens_usados >= self.max_tokens_total

    # ---------- cache em disco ----------

    def _arquivo_cache(self, versao_prompt, texto_usuario):
        # chave = hash(modelo + versão do prompt + outline): trocar de modelo ou de prompt invalida o cache
        chave = hashlib.sha256(f"{self.modelo}\n{versao_prompt}\n{texto_usuario}".encode("utf-8")).hexdigest()
        return os.path.join(self.cache_dir, chave + ".json")

    def _ler_cache(self, caminho):
        if not self.usar_cache or not os.path.isfile(caminho):
            return None
        try:
            with open(caminho, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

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

    def _chamar_api(self, system: str, usuario: str, max_tokens: int):
        """Uma chamada à API. Devolve (texto, tokens_entrada, tokens_saida). Separado para facilitar testes."""
        if self._cliente is None:
            self.exigir_chave()
            from groq import Groq
            self._cliente = Groq(api_key=self.chave)
        extra = {"reasoning_effort": self.esforco_raciocinio} if self.esforco_raciocinio else {}
        try:
            resposta = self._cliente.chat.completions.create(
                model=self.modelo,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": usuario}],
                temperature=0,
                max_completion_tokens=max_tokens,
                extra_body=extra or None,
            )
        except Exception as erro:
            if type(erro).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                raise ErroLLM("A Groq recusou a chave de API (GROQ_API_KEY inválida ou sem permissão).")
            raise
        uso = resposta.usage
        return (resposta.choices[0].message.content or ""), (uso.prompt_tokens if uso else 0), (uso.completion_tokens if uso else 0)

    def perguntar_json(self, rotulo: str, versao_prompt: str, system: str, usuario: str, validar):
        """Faz UMA pergunta e devolve o dict validado, ou None se a resposta não prestar.

        'validar' recebe o dict bruto e devolve o dict normalizado, ou None se for inválido.
        Ordem: cache -> checa limite -> chamada -> (se inválido) 1 nova tentativa -> descarta.
        """
        registro = self._registro(rotulo)
        arquivo = self._arquivo_cache(versao_prompt, usuario)

        em_cache = self._ler_cache(arquivo)
        if em_cache is not None:
            registro["chamadas_cache"] += 1
            return em_cache

        pedido = usuario
        for tentativa in (1, 2):
            if self.limite_atingido:
                raise LimiteDeTokensAtingido()
            # Na 2ª tentativa dobramos o limite de saída: a causa mais comum de JSON quebrado é o corte por tamanho.
            max_tokens = self.max_tokens_saida * tentativa
            try:
                texto, t_entrada, t_saida = self._chamar_api(system, pedido, max_tokens)
            except ErroLLM:
                raise
            except Exception as erro:
                self.avisos.append(f"{rotulo}: falha na chamada à LLM ({type(erro).__name__}: {str(erro)[:120]})")
                return None
            registro["chamadas"] += 1
            registro["entrada"] += t_entrada
            registro["saida"] += t_saida

            dado = extrair_json(texto)
            dado = validar(dado) if dado is not None else None
            if dado is not None:
                self._gravar_cache(arquivo, dado)
                return dado
            pedido = usuario + "\n\nResponda só o JSON, sem nenhum texto fora dele."

        self.avisos.append(f"{rotulo}: resposta da LLM não era um JSON válido; candidato descartado.")
        return None

