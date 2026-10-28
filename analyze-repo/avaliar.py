"""Avalia o resultado do programa contra um gabarito: precisão e recall por padrão.

Níveis de cada item do gabarito:
  conferido          -> verdade confirmada: entra no recall (se faltar) e na precisão (se vier como esperado)
  provavel           -> plausível, mas não confirmado: reportado à parte; faltar NÃO é erro e vir NÃO é erro
  negativo_esperado  -> o padrão NÃO deve aparecer (nas classes citadas, ou em nenhuma se a lista for vazia)

A conta é por CLASSE dentro de cada padrão:
  VP = classes previstas que estão nos itens "conferido"
  FP = classes previstas que não são "conferido" nem "provavel"
  FN = classes "conferido" que não foram previstas
  precisão = VP / (VP + FP)    recall = VP / (VP + FN)

Uso:
  python avaliar.py                                   # roda os dois gabaritos (usa o cache; 2ª vez custa 0 token)
  python avaliar.py --gabarito gabaritos/slf4j_api.json --relatorio relatorio.json   # avalia um relatório pronto
"""
import argparse
import json
import os
import sys

from detectors import DETECTORS
from llm_client import ErroLLM
from fonte_repositorio import RepositoryError

PASTA_GABARITOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gabaritos")
GABARITOS_PADRAO = ["slf4j_api.json", "commons_chain2.json"]


def carregar(caminho: str) -> dict:
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def razao(numerador: int, denominador: int):
    return None if denominador == 0 else numerador / denominador


def formatar(valor) -> str:
    return "  n/a" if valor is None else f"{valor:5.2f}"


def avaliar(gabarito: dict, relatorio: dict) -> list:
    """Devolve uma linha de métricas por padrão que foi executado."""
    linhas = []
    for padrao in relatorio["parametros"]["padroes"]:
        itens = [i for i in gabarito["itens"] if i["padrao"] == padrao]
        conferido = {c for i in itens if i["nivel"] == "conferido" for c in i["classes"]}
        provavel = {c for i in itens if i["nivel"] == "provavel" for c in i["classes"]}
        negativo = {c for i in itens if i["nivel"] == "negativo_esperado" for c in i["classes"]}
        instancias = [p for p in relatorio["padroes_confirmados"] if p["padrao"] == padrao]
        previstas = {c for p in instancias for c in p["classes"]}

        vp = previstas & conferido
        fp = previstas - conferido - provavel
        fn = conferido - previstas
        # "negativo_esperado" com lista vazia significa "nenhum": qualquer classe prevista viola. Com lista, só as citadas.
        tem_negativo = any(i["nivel"] == "negativo_esperado" for i in itens)
        if not tem_negativo:
            negativos_violados = []
        else:
            negativos_violados = sorted(previstas & negativo) if negativo else sorted(previstas)

        variantes_esperadas = {i["variante"] for i in itens if i["nivel"] == "conferido" and i.get("variante")}
        variantes_obtidas = {p["variante"] for p in instancias if p["variante"]}

        linhas.append({
            "padrao": padrao,
            "tem_gabarito": bool(itens),
            "precisao": razao(len(vp), len(vp) + len(fp)) if (vp or fp) else (1.0 if itens and not conferido else None),
            "recall": razao(len(vp), len(vp) + len(fn)),
            "vp": sorted(vp), "fp": sorted(fp), "fn": sorted(fn),
            "provavel_achados": sorted(previstas & provavel),
            "provavel_faltando": sorted(provavel - previstas),
            "negativos_violados": negativos_violados,
            "variante_esperada": sorted(variantes_esperadas),
            "variante_ok": (variantes_esperadas <= variantes_obtidas) if variantes_esperadas else None,
        })
    return linhas


def imprimir(nome: str, linhas: list, relatorio: dict):
    print("=" * 78)
    print(f"Gabarito: {nome}   (tokens gastos: {relatorio['tokens']['total']['entrada'] + relatorio['tokens']['total']['saida']})")
    print("=" * 78)
    print(f"{'padrão':<26}{'precisão':>9}{'recall':>8}   VP  FP  FN")
    for l in linhas:
        if not l["tem_gabarito"]:
            print(f"{l['padrao']:<26}  (sem itens no gabarito; não avaliado)")
            continue
        print(f"{l['padrao']:<26}{formatar(l['precisao']):>9}{formatar(l['recall']):>8}   {len(l['vp']):>2}  {len(l['fp']):>2}  {len(l['fn']):>2}")
    print("\nDetalhes:")
    for l in linhas:
        if not l["tem_gabarito"]:
            continue
        print(f"- {l['padrao']}")
        if l["vp"]:
            print(f"    acertos: {', '.join(l['vp'])}")
        if l["fp"]:
            print(f"    a mais (erro): {', '.join(l['fp'])}")
        if l["fn"]:
            print(f"    faltando (erro): {', '.join(l['fn'])}")
        if l["provavel_achados"] or l["provavel_faltando"]:
            print(f"    provável, achados: {', '.join(l['provavel_achados']) or '-'} | faltando (não é erro): {', '.join(l['provavel_faltando']) or '-'}")
        if l["negativos_violados"]:
            print(f"    NEGATIVO ESPERADO VIOLADO: {', '.join(l['negativos_violados'])}")
        if l["variante_ok"] is not None:
            print(f"    variante esperada {l['variante_esperada']}: {'ok' if l['variante_ok'] else 'NÃO encontrada'}")
    print()


def main(argv=None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Precisão e recall contra um gabarito.")
    p.add_argument("--gabarito", action="append", help="arquivo de gabarito (pode repetir). Padrão: os dois de gabaritos/")
    p.add_argument("--relatorio", help="relatório JSON já gerado (exige um único --gabarito). Sem isso, o programa é executado.")
    p.add_argument("--padroes", default=",".join(DETECTORS), help="padrões a executar (ignorado com --relatorio)")
    p.add_argument("--sem_verificador", action="store_true")
    p.add_argument("--sem_planner", action="store_true", help="plano determinístico, sem LLM no planner")
    p.add_argument("--so_deteccao", action="store_true", help="pula writer e reviewer (só scanner, planner e analyzer): gasta menos tokens")
    p.add_argument("--max_tokens_total", type=int, default=None)
    p.add_argument("--cache_dir", default=None)
    args = p.parse_args(argv)

    caminhos = args.gabarito or [os.path.join(PASTA_GABARITOS, n) for n in GABARITOS_PADRAO]
    if args.relatorio and len(caminhos) != 1:
        print("Erro: --relatorio exige exatamente um --gabarito.", file=sys.stderr)
        return 2

    from main import executar_pipeline  # importado aqui para o --relatorio funcionar sem dependências de LLM
    for caminho in caminhos:
        gabarito = carregar(caminho)
        try:
            if args.relatorio:
                relatorio = carregar(args.relatorio)
            else:
                relatorio = executar_pipeline(
                    gabarito["repo"], gabarito["subdirs"], [x for x in args.padroes.split(",") if x],
                    usar_verificador=not args.sem_verificador, usar_planner=not args.sem_planner,
                    max_tokens_total=args.max_tokens_total, cache_dir=args.cache_dir, so_deteccao=args.so_deteccao,
                )["relatorio"]
        except (RepositoryError, ErroLLM, ValueError) as erro:
            print(f"Erro: {erro}", file=sys.stderr)
            return 2
        imprimir(gabarito["nome"], avaliar(gabarito, relatorio), relatorio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
