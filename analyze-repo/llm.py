import os

from langchain.chat_models import init_chat_model

PROVIDER = os.getenv("LLM_PROVIDER", "groq")
MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
MODEL_FAST = os.getenv("LLM_MODEL_FAST", "openai/gpt-oss-20b")

# O analyzer é o nó chamado mais vezes, então usa o modelo mais barato.
# Planner/reviewer usam temperatura baixa (decisão), o writer um pouco mais (redação).
def build_models() -> dict:
    return {
        "planner": _model(MODEL_FAST, 0.0),    # só prioriza candidatos: a LLM barata basta
        "analyzer": _model(MODEL_FAST, 0.0),
        "writer": _model(MODEL, 0.4),
        "reviewer": _model(MODEL, 0.1),
    }


# Nome do modelo de cada nó (usado pelo limitador de tokens/min e pela chave do cache)
def model_names() -> dict:
    return {"planner": MODEL_FAST, "analyzer": MODEL_FAST, "writer": MODEL, "reviewer": MODEL}


def _model(name: str, temperature: float):
    extra = {}
    if PROVIDER == "groq" and "gpt-oss" in name:
        # o raciocínio conta no limite de tokens/min; as tarefas aqui são simples, "low" basta
        extra["reasoning_effort"] = "low"
    # Em rate limit (429) a Groq informa quanto esperar e o SDK espera esse tempo antes de repetir:
    # substitui o sleep(15) fixo do notebook. Com o limite gratuito apertado, são várias esperas.
    return init_chat_model(name, model_provider=PROVIDER, temperature=temperature, max_retries=10, **extra)


# ==== [Chamadas] ====
# Ambas devolvem (resposta, consumo de tokens) para o relatório de uso no final.

class InvalidOutput(ValueError):
    """O modelo respondeu fora do schema (JSON quebrado ou campos faltando)."""


def invoke_structured(model, schema, messages, node: str):
    # Na Groq, json_schema estrito restringe a geração ao schema: o JSON sai sempre válido,
    # ao contrário da tool call padrão, em que o gpt-oss às vezes quebra o JSON
    kwargs = {"method": "json_schema", "strict": True} if PROVIDER == "groq" else {}
    runnable = model.with_structured_output(schema, include_raw=True, **kwargs)

    # Saída fora do schema costuma ser acaso da amostragem: vale uma segunda tentativa
    for attempt in range(2):
        try:
            out = runnable.invoke(messages)
        except Exception as e:
            # a Groq recusa com 400 quando o JSON gerado é inválido ou não bate com o schema
            if "tool_use_failed" not in str(e) and "json_validate_failed" not in str(e):
                raise
            error = e
        else:
            if out["parsed"] is not None and not out["parsing_error"]:
                return out["parsed"], _usage(out["raw"], node)
            error = out["parsing_error"]
        print(f"[{node}] resposta fora do schema (tentativa {attempt + 1})")
    raise InvalidOutput(f"[{node}] resposta fora do schema: {error}")


def invoke_text(model, messages, node: str):
    resp = model.invoke(messages)
    return resp.content, _usage(resp, node)


def _usage(message, node: str) -> dict:
    meta = getattr(message, "usage_metadata", None) or {}
    return {"node": node, "input": meta.get("input_tokens", 0), "output": meta.get("output_tokens", 0)}
