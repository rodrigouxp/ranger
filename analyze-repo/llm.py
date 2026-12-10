import os

from langchain.chat_models import init_chat_model

PROVIDER = os.getenv("LLM_PROVIDER", "groq")
MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
MODEL_FAST = os.getenv("LLM_MODEL_FAST", "openai/gpt-oss-20b")

# O analyzer é o mais chamado e usa o modelo barato; o verifier confere com o forte.
# Temperatura baixa para decisões, um pouco mais alta para o writer redigir.
# api_key: a chave de quem pediu a análise (versão online); sem ela, vale a GROQ_API_KEY do ambiente.
def build_models(api_key: str | None = None) -> dict:
    return {
        "planner": _model(MODEL, 0.0, api_key),
        "analyzer": _model(MODEL_FAST, 0.0, api_key),
        "verifier": _model(MODEL, 0.0, api_key),
        "writer": _model(MODEL, 0.4, api_key),
        "reviewer": _model(MODEL, 0.1, api_key),
    }


def _model(name: str, temperature: float, api_key: str | None = None):
    extra = {"api_key": api_key} if api_key else {}
    if PROVIDER == "groq" and "gpt-oss" in name:
        # o raciocínio conta no limite de tokens/min
        extra["reasoning_effort"] = "low"
    # em 429 o SDK espera o tempo que a Groq indica e repete
    return init_chat_model(name, model_provider=PROVIDER, temperature=temperature, max_retries=10, **extra)


# ==== [Chamadas] ====
# Devolvem (resposta, tokens gastos) para o relatório de uso.

class InvalidOutput(ValueError):
    """O modelo respondeu fora do schema (JSON quebrado ou campos faltando)."""


def invoke_structured(model, schema, messages, node: str):
    # na Groq, json_schema estrito restringe a geração ao schema (a tool call padrão às vezes quebra o JSON)
    kwargs = {"method": "json_schema", "strict": True} if PROVIDER == "groq" else {}
    runnable = model.with_structured_output(schema, include_raw=True, **kwargs)

    for attempt in range(2):   # saída inválida costuma ser acaso: vale repetir uma vez
        try:
            out = runnable.invoke(messages)
        except Exception as e:
            # a Groq recusa com 400 quando o JSON gerado não bate com o schema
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
