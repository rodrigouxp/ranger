"""Monta o relatório final (dict com formato estável, salvo em JSON) e a versão em texto legível."""
import json


def _agrupar(resultados) -> dict:
    """Separa os Result em confirmados, rejeitados pelo verificador, não verificados e descartados."""
    grupos = {"confirmados": [], "rejeitados": [], "nao_verificados": [], "descartados": []}
    for r in resultados:
        if not r.encontrado:
            grupos["descartados"].append(r)
        elif r.verificado is False:
            grupos["rejeitados"].append(r)
        elif r.verificado is True or r.motivo_verificacao is None:
            grupos["confirmados"].append(r)   # verificado=None sem motivo: verificador desligado
        else:
            grupos["nao_verificados"].append(r)  # o verificador não conseguiu decidir
    return grupos


def montar_relatorio(parametros, escopo, resultados_por_detector, uso, avisos, limite_atingido) -> dict:
    """Devolve o relatório. As chaves são fixas, para o front e o avaliar.py não quebrarem."""
    confirmados, rejeitados, nao_verificados, descartados = [], [], [], []
    tokens_por_detector = {}
    for nome, resultados in resultados_por_detector.items():
        g = _agrupar(resultados)
        confirmados += [r.to_dict() for r in g["confirmados"]]
        rejeitados += [r.to_dict() for r in g["rejeitados"]]
        nao_verificados += [r.to_dict() for r in g["nao_verificados"]]
        descartados += [r.to_dict() for r in g["descartados"]]
        tokens_por_detector[nome] = {
            "detector": uso.get(nome, _uso_zerado()),
            "verificador": uso.get(f"verificador:{nome}", _uso_zerado()),
        }

    total = _uso_zerado()
    for u in uso.values():
        for chave in total:
            total[chave] += u[chave]

    return {
        "repo": parametros["repo"],
        "escopo": escopo,
        "parametros": {k: v for k, v in parametros.items() if k != "repo"},
        "padroes_confirmados": confirmados,
        "rejeitados_pelo_verificador": rejeitados,
        "nao_verificados": nao_verificados,
        "descartados": descartados,
        "tokens": {"por_detector": tokens_por_detector, "total": total},
        "limite_tokens_atingido": limite_atingido,
        "avisos": avisos,
    }


def _uso_zerado() -> dict:
    return {"entrada": 0, "saida": 0, "chamadas": 0, "chamadas_cache": 0}


def salvar_json(relatorio: dict, caminho: str):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)


def _linha_uso(u: dict) -> str:
    return f"entrada {u['entrada']}, saída {u['saida']}, chamadas {u['chamadas']}, do cache {u['chamadas_cache']}"


def formatar_texto(rel: dict) -> str:
    """Versão legível do relatório, para o terminal."""
    esc = rel["escopo"]
    linhas = [
        "=" * 70,
        f"Repositório: {rel['repo']}",
        f"Escopo: {', '.join(esc['subdirs']) or '(raiz)'} | {esc['arquivos_lidos']} arquivos, {esc['tipos_indexados']} tipos",
        "=" * 70,
    ]
    if rel["parametros"].get("dry_run"):
        linhas.append("MODO DRY RUN: nenhuma chamada de LLM foi feita.")
        for nome, d in rel["dry_run"].items():
            linhas.append(f"\n[{nome}] {d['candidatos']} candidatos ({d['pre_decididos']} decididos sem LLM)")
            for c in d["lista"]:
                linhas.append(f"  - {c['id']}: {', '.join(c['tipos'])} (pontos {c['pontuacao']})")
            linhas.append(f"  estimativa: ~{d['tokens_entrada_estimados']} tokens de entrada, até {d['tokens_saida_maximos']} de saída")
        linhas.append(f"\nVerificador (se algo for encontrado): até ~{rel['dry_run_verificador_max']} tokens extras.")
    else:
        linhas.append(f"\nPADRÕES CONFIRMADOS ({len(rel['padroes_confirmados'])})")
        for p in rel["padroes_confirmados"]:
            variante = f" [{p['variante']}]" if p["variante"] else ""
            verif = {True: "verificado", None: "sem verificador"}.get(p["verificado"], "")
            linhas.append(f"\n* {p['padrao']}{variante}  confiança {p['confianca']:.2f} ({verif})")
            for classe, papel in p["papeis"].items():
                linhas.append(f"    {classe}: {papel}")
            linhas.append(f"    evidência: {p['evidencia']}")
            if p["motivo_verificacao"]:
                linhas.append(f"    verificador: {p['motivo_verificacao']}")
        if rel["rejeitados_pelo_verificador"]:
            linhas.append(f"\nREJEITADOS PELO VERIFICADOR ({len(rel['rejeitados_pelo_verificador'])})")
            for p in rel["rejeitados_pelo_verificador"]:
                linhas.append(f"  - {p['padrao']}: {', '.join(p['classes'])} -> {p['motivo_verificacao']}")
        if rel["nao_verificados"]:
            linhas.append(f"\nENCONTRADOS, MAS NÃO VERIFICADOS ({len(rel['nao_verificados'])})")
            for p in rel["nao_verificados"]:
                linhas.append(f"  - {p['padrao']}: {', '.join(p['classes'])} ({p['motivo_verificacao']})")
        if rel["descartados"]:
            linhas.append(f"\nDESCARTADOS ({len(rel['descartados'])})")
            for p in rel["descartados"]:
                motivo = p["motivo_descarte"] or "a LLM não encontrou o padrão"
                alvo = ", ".join(p["classes"]) or p["candidato_id"]
                linhas.append(f"  - {p['padrao']} [{p['variante'] or '-'}] {alvo}: {motivo}")
        linhas.append("\nTOKENS")
        for nome, t in rel["tokens"]["por_detector"].items():
            linhas.append(f"  {nome}: {_linha_uso(t['detector'])}")
            if t["verificador"]["chamadas"] or t["verificador"]["chamadas_cache"]:
                linhas.append(f"    verificador: {_linha_uso(t['verificador'])}")
        linhas.append(f"  TOTAL: {_linha_uso(rel['tokens']['total'])}")
        if rel["limite_tokens_atingido"]:
            linhas.append("\nATENÇÃO: o limite de tokens foi atingido; o resultado é parcial.")
    if rel["avisos"]:
        linhas.append("\nAVISOS")
        linhas += [f"  - {a}" for a in rel["avisos"]]
    return "\n".join(linhas)


def formatar_markdown(rel: dict) -> str:
    """Relatório em Markdown (sem LLM): uma seção por padrão, com a tabela Papel | Classe | Arquivo."""
    esc = rel["escopo"]
    linhas = [
        "# Padrões de projeto encontrados",
        "",
        f"Repositório: {rel['repo']}  ",
        f"Escopo: {', '.join(esc['subdirs']) or '(raiz)'} ({esc['arquivos_lidos']} arquivos, {esc['tipos_indexados']} tipos)",
        "",
    ]
    for padrao in rel["parametros"]["padroes"]:
        linhas.append(f"## {padrao}")
        encontrados = [p for p in rel["padroes_confirmados"] if p["padrao"] == padrao]
        if not encontrados:
            linhas += ["", "Não encontrado nos arquivos analisados.", ""]
        for p in encontrados:
            variante = f", variante {p['variante']}" if p["variante"] else ""
            verificacao = "verificado" if p["verificado"] else "sem verificador"
            linhas += [
                "",
                f"Confiança {p['confianca']:.2f}{variante} ({verificacao}). {p['evidencia']}",
                "",
                "| Papel | Classe | Arquivo |",
                "|---|---|---|",
            ]
            for classe, papel in p["papeis"].items():
                linhas.append(f"| {papel} | `{classe}` | `{p['arquivos'].get(classe, '')}` |")
            if p["motivo_verificacao"]:
                linhas += ["", f"Verificador: {p['motivo_verificacao']}"]
            linhas.append("")
        rejeitados = [p for p in rel["rejeitados_pelo_verificador"] if p["padrao"] == padrao]
        for p in rejeitados:
            linhas.append(f"- Rejeitado pelo verificador: {', '.join(p['classes'])}. {p['motivo_verificacao']}")
        if rejeitados:
            linhas.append("")
    total = rel["tokens"]["total"]
    linhas += [
        "## Tokens",
        "",
        f"Entrada {total['entrada']}, saída {total['saida']}, chamadas {total['chamadas']}, respostas do cache {total['chamadas_cache']}.",
    ]
    if rel["avisos"]:
        linhas += ["", "## Avisos", ""] + [f"- {a}" for a in rel["avisos"]]
    return "\n".join(linhas) + "\n"
