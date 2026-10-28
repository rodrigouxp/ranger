"""Monta o relatório final (dict com formato estável, salvo em JSON), o texto legível e o DOCUMENTACAO.md.

A tabela Papel | Classe | Arquivo do DOCUMENTACAO.md é gerada aqui, por código: a LLM do writer escreve só a
narrativa. Assim nenhuma classe da tabela pode ser inventada, e a narrativa é conferida contra os resultados.
"""
import json
import re

from llm_client import LLMClient

NOS = ("planner", "analyzer", "verificador", "writer", "reviewer")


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


def _uso_zerado() -> dict:
    return {"entrada": 0, "saida": 0, "chamadas": 0, "chamadas_cache": 0}


def uso_por_no(uso: dict) -> dict:
    """Soma o consumo por nó do pipeline: planner, analyzer, verificador, writer e reviewer."""
    nos = {n: _uso_zerado() for n in NOS}
    for rotulo, u in uso.items():
        for chave in nos["planner"]:
            nos[LLMClient.no_do_rotulo(rotulo)][chave] += u[chave]
    return nos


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
        "tokens": {"por_no": uso_por_no(uso), "por_detector": tokens_por_detector, "total": total},
        "limite_tokens_atingido": limite_atingido,
        "avisos": avisos,
    }


def salvar_json(relatorio: dict, caminho: str):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)


# ---------- cards (formato que o writer do pipeline espera) ----------

def confianca_do_card(r) -> str:
    """'confirmado' quando o verificador concordou (ou, sem verificador, quando o detector tinha alta confiança)."""
    if r.verificado is True or (r.verificado is None and r.confianca >= 0.8):
        return "confirmado"
    return "possivel"


def cards_dos_resultados(resultados, nomes_padroes: dict) -> list:
    """Converte Result confirmados em cards por arquivo: {path, purpose, components, patterns[...]}.

    Cada entrada de 'patterns' tem os campos do Pattern do Guilherme (name, role, evidence, confidence)
    mais variant, class e file.
    """
    por_arquivo = {}
    for r in resultados:
        arquivos = r.candidato.arquivos if r.candidato else {}
        for classe in r.classes:
            arquivo = arquivos.get(classe, "")
            card = por_arquivo.setdefault(arquivo, {"path": arquivo, "purpose": "", "components": [], "patterns": []})
            if classe not in card["components"]:
                card["components"].append(classe)
            card["patterns"].append({
                "name": nomes_padroes.get(r.padrao, r.padrao),
                "role": r.papeis.get(classe, ""),
                "evidence": r.evidencia,
                "confidence": confianca_do_card(r),
                "variant": r.variante or "",
                "class": classe,
                "file": arquivo,
            })
    return [por_arquivo[k] for k in sorted(por_arquivo)]


def texto_dos_achados(resultados, nomes_padroes: dict) -> str:
    """Entrada do writer no modo detectores: uma linha por instância encontrada, em ordem estável."""
    linhas = []
    for r in sorted(resultados, key=lambda r: (r.padrao, r.candidato_id)):
        variante = f" (variante {r.variante})" if r.variante else ""
        papeis = "; ".join(f"{c}={p}" for c, p in r.papeis.items())
        linhas.append(f"{nomes_padroes.get(r.padrao, r.padrao)}{variante}: {papeis}. Evidência: {r.evidencia}")
    return "\n".join(linhas) or "(nenhum pattern confirmado)"


# ---------- DOCUMENTACAO.md: narrativa (LLM) + tabelas (código) ----------

NAO_ENCONTRADO = "Não encontrado nos arquivos analisados."


def separar_narrativa(texto: str, nomes_padroes: dict) -> tuple:
    """Divide a narrativa do writer em (visão geral, {padrão: texto}) pelos títulos '## Nome do pattern'."""
    chave_de = {nome.lower(): padrao for padrao, nome in nomes_padroes.items()}
    visao, secoes, atual = [], {}, None
    for linha in texto.splitlines():
        titulo = re.match(r"^#{1,3}\s*(.+?)\s*$", linha)
        if titulo:
            atual = chave_de.get(titulo.group(1).lower())
            if atual:
                secoes.setdefault(atual, [])
                continue
            if titulo.group(1).lower().startswith("vis"):   # "Visão geral"
                atual = None
                continue
        (secoes[atual] if atual else visao).append(linha)
    return "\n".join(visao).strip(), {p: "\n".join(v).strip() for p, v in secoes.items()}


def tabela_do_padrao(instancias) -> str:
    """Tabela | Papel | Classe | Arquivo | de cada instância do padrão, gerada só a partir dos resultados."""
    blocos = []
    for r in sorted(instancias, key=lambda r: r.candidato_id):
        arquivos = r.candidato.arquivos if r.candidato else {}
        linhas = []
        if r.variante:
            linhas += [f"*Variante: {r.variante}*", ""]
        linhas += ["| Papel | Classe | Arquivo |", "|---|---|---|"]
        linhas += [f"| {papel} | `{classe}` | `{arquivos.get(classe, '')}` |" for classe, papel in r.papeis.items()]
        blocos.append("\n".join(linhas))
    return "\n\n".join(blocos)


def narrativa_deterministica(confirmados, nomes_padroes: dict, escopo: dict) -> str:
    """Narrativa sem LLM (plano B: limite de tokens, falha da LLM ou texto que continua citando classe inventada)."""
    por_padrao = {}
    for r in confirmados:
        por_padrao.setdefault(r.padrao, []).append(r)
    nomes = ", ".join(nomes_padroes[p] for p in nomes_padroes if p in por_padrao) or "nenhum pattern"
    partes = [f"Foram indexados {escopo['tipos_indexados']} tipos em {escopo['arquivos_lidos']} arquivos. Patterns confirmados: {nomes}."]
    for padrao, instancias in por_padrao.items():
        partes += ["", f"## {nomes_padroes[padrao]}", ""]
        for r in sorted(instancias, key=lambda r: r.candidato_id):
            variante = f", variante {r.variante}" if r.variante else ""
            partes.append(f"Instância com as classes {', '.join(f'`{c}`' for c in r.classes)}{variante}.")
    return "\n".join(partes)


def montar_documento(narrativa: str, confirmados, nomes_padroes: dict, padroes: list, rejeitados: int = 0) -> str:
    """DOCUMENTACAO.md final: visão geral e textos da LLM + tabelas geradas por código."""
    visao, secoes = separar_narrativa(narrativa, nomes_padroes)
    por_padrao = {}
    for r in confirmados:
        por_padrao.setdefault(r.padrao, []).append(r)
    linhas = ["## Visão geral", "", visao or "Relatório de design patterns gerado a partir do código do repositório.", ""]
    for padrao in padroes:
        linhas += [f"## {nomes_padroes[padrao]}", ""]
        if padrao not in por_padrao:
            linhas += [NAO_ENCONTRADO, ""]
            continue
        if secoes.get(padrao):
            linhas += [secoes[padrao], ""]
        linhas += [tabela_do_padrao(por_padrao[padrao]), ""]
    if rejeitados:
        linhas += ["## Observações", "", f"- {rejeitados} candidato(s) foram rejeitados pelo verificador (detalhes em relatorio.json).", ""]
    return "\n".join(linhas)


_CLASSE_EM_CRASES = re.compile(r"`([^`\n]+)`")
_CAMEL = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+\b")
_SUFIXOS_DE_CLASSE = ("Factory", "Handler", "Manager", "Adapter", "Logger", "Marker", "Command", "Chain", "State",
                      "Facade", "Observer", "Listener", "Decorator", "Composite", "Context", "Builder", "Impl", "Service")


def classes_fora_dos_resultados(texto: str, permitidas: set, tipos_do_indice: set, vocabulario: set) -> list:
    """Classes que o texto cita e que NÃO estão nos resultados confirmados.

    Duas regras: (1) tudo entre crases com cara de classe tem de estar nos resultados;
    (2) palavra CamelCase fora das crases é suspeita se é um tipo do projeto ou termina como nome de classe,
    a menos que seja vocabulário de padrões (nomes dos patterns e papéis).
    """
    invalidas = []
    for trecho in _CLASSE_EM_CRASES.findall(texto):
        nome = re.split(r"[.(\s<]", trecho.strip())[0]
        if nome[:1].isupper() and nome not in permitidas and nome not in vocabulario and nome not in invalidas:
            invalidas.append(nome)
    for palavra in _CAMEL.findall(_CLASSE_EM_CRASES.sub(" ", texto)):
        if palavra in permitidas or palavra in vocabulario or palavra in invalidas:
            continue
        if palavra in tipos_do_indice or palavra.endswith(_SUFIXOS_DE_CLASSE):
            invalidas.append(palavra)
    return invalidas


# ---------- texto para o terminal ----------

def _linha_uso(u: dict) -> str:
    return f"entrada {u['entrada']}, saída {u['saida']}, chamadas {u['chamadas']}, do cache {u['chamadas_cache']}"


def tabela_de_tokens(por_no: dict, total: dict) -> list:
    """Tabela por nó (planner, analyzer, verificador, writer, reviewer) e total."""
    linhas = [f"  {'nó':<12}{'chamadas':>9}{'cache':>7}{'entrada':>9}{'saída':>8}{'total':>8}"]
    for nome in NOS:
        u = por_no[nome]
        linhas.append(f"  {nome:<12}{u['chamadas']:>9}{u['chamadas_cache']:>7}{u['entrada']:>9}{u['saida']:>8}{u['entrada'] + u['saida']:>8}")
    linhas.append(f"  {'TOTAL':<12}{total['chamadas']:>9}{total['chamadas_cache']:>7}{total['entrada']:>9}{total['saida']:>8}{total['entrada'] + total['saida']:>8}")
    return linhas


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
        for padrao, d in rel["dry_run"]["candidatos"].items():
            linhas.append(f"\n[{padrao}] {d['total']} candidatos, {d['no_plano']} no plano ({d['pre_decididos']} decididos sem LLM)")
            for c in d["lista"]:
                marca = "*" if c["no_plano"] else " "
                linhas.append(f"  {marca} {c['id']}: {', '.join(c['tipos'])} (pontos {c['pontuacao']})")
        linhas.append("\n(* = vai para os detectores no plano determinístico)")
        linhas.append("\nESTIMATIVA DE TOKENS (entrada estimada + saída máxima, pior caso)")
        for nome, t in rel["dry_run"]["tokens_estimados"].items():
            linhas.append(f"  {nome:<12}{t:>8}")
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
        linhas.append("\nTOKENS POR NÓ")
        linhas += tabela_de_tokens(rel["tokens"]["por_no"], rel["tokens"]["total"])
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
            linhas += ["", NAO_ENCONTRADO, ""]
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
    linhas += ["## Tokens", ""] + tabela_de_tokens(rel["tokens"]["por_no"], rel["tokens"]["total"])
    if rel["avisos"]:
        linhas += ["", "## Avisos", ""] + [f"- {a}" for a in rel["avisos"]]
    return "\n".join(linhas) + "\n"
