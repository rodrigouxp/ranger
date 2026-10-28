"""Teste cego: prova que a detecção usa a ESTRUTURA do código e não os nomes.

O script faz uma cópia do escopo (só Java) com pacotes e pastas renomeados para nomes neutros
(grupo_a, grupo_b, ...), roda o programa nela e compara com o resultado da execução normal.

Níveis de renomeação:
  pacotes (padrão)  só pacotes e pastas
  tipos             também os nomes de classes/interfaces/enums (Tipo001, Tipo002...), um teste ainda mais duro;
                    métodos e campos mantêm o nome

Atenção: roda o programa DUAS vezes, então gasta tokens nas duas (a execução normal usa o cache se já existir).

Uso:
  python teste_cego.py --repo https://github.com/qos-ch/slf4j --subdir slf4j-api/src/main/java --padroes composite
"""
import argparse
import os
import re
import shutil
import string
import sys
import tempfile

from class_index import ClassIndex
from detectors import DETECTORS
from llm_client import ErroLLM
from main import executar_pipeline
from fonte_repositorio import RepositoryError, abrir_repositorio

REGEX_PACOTE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)


def nome_do_grupo(i: int) -> str:
    letras = string.ascii_lowercase
    return "grupo_" + (letras[i] if i < 26 else letras[i // 26 - 1] + letras[i % 26])


def criar_copia_neutra(repo, destino: str, nivel: str) -> dict:
    """Escreve a cópia renomeada em 'destino'. Devolve {nome_neutro: nome_original} dos tipos (vazio no nível pacotes)."""
    arquivos = [a for a in repo.list_files(".").get("entries", []) if a.endswith(".java")]
    if not arquivos:
        raise RepositoryError("O teste cego só suporta Java e o escopo não tem arquivos .java.")
    textos = {a: repo.read_file(a)["content"] for a in arquivos}

    # 1) pacotes: cada pacote vira grupo_a, grupo_b...
    pacotes = sorted({m.group(1) for t in textos.values() for m in [REGEX_PACOTE.search(t)] if m})
    mapa_pacotes = {p: nome_do_grupo(i) for i, p in enumerate(pacotes)}
    alternativas = "|".join(re.escape(p) for p in sorted(pacotes, key=len, reverse=True))
    regex_pacotes = re.compile(r"(?<![\w.])(" + alternativas + r")(?!\w)") if pacotes else None

    # 2) tipos (opcional): precisa conhecer todos os nomes declarados
    mapa_tipos = {}
    if nivel == "tipos":
        indice = ClassIndex.construir(repo, tempfile.mkdtemp(prefix="cego_idx_"), usar_cache=False)
        nomes = sorted({t.nome for t in indice.tipos.values()})
        mapa_tipos = {n: f"Tipo{i:03d}" for i, n in enumerate(nomes, 1)}
    regex_tipos = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(mapa_tipos, key=len, reverse=True)) + r")\b") if mapa_tipos else None

    for caminho, texto in textos.items():
        achado = REGEX_PACOTE.search(texto)
        pasta = mapa_pacotes.get(achado.group(1), "grupo_raiz") if achado else "grupo_raiz"
        if regex_pacotes:
            texto = regex_pacotes.sub(lambda m: mapa_pacotes[m.group(1)], texto)
        nome_arquivo = os.path.basename(caminho)
        if regex_tipos:
            texto = regex_tipos.sub(lambda m: mapa_tipos[m.group(1)], texto)
            base = nome_arquivo[:-5]
            nome_arquivo = mapa_tipos.get(base, base) + ".java"
        os.makedirs(os.path.join(destino, pasta), exist_ok=True)
        with open(os.path.join(destino, pasta, nome_arquivo), "w", encoding="utf-8") as f:
            f.write(texto)
    return {neutro: original for original, neutro in mapa_tipos.items()}


def classes_por_padrao(relatorio: dict, volta: dict) -> dict:
    """{padrao: conjunto de classes confirmadas}, já com os nomes neutros traduzidos de volta aos originais."""
    saida = {}
    for p in relatorio["padroes_confirmados"]:
        saida.setdefault(p["padrao"], set()).update(volta.get(c, c) for c in p["classes"])
    return saida


def rodar(repo, subdirs, args) -> dict:
    return executar_pipeline(
        repo, subdirs, [p for p in args.padroes.split(",") if p],
        usar_verificador=not args.sem_verificador, max_tokens_total=args.max_tokens_total,
        cache_dir=args.cache_dir, so_deteccao=args.so_deteccao,
    )["relatorio"]


def main(argv=None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Teste cego: renomeia pacotes (e opcionalmente tipos) e compara os resultados.")
    p.add_argument("--repo", required=True)
    p.add_argument("--subdir", action="append", default=[])
    p.add_argument("--padroes", default=",".join(DETECTORS))
    p.add_argument("--nivel", choices=["pacotes", "tipos"], default="pacotes")
    p.add_argument("--sem_verificador", action="store_true")
    p.add_argument("--so_deteccao", action="store_true", help="pula writer e reviewer: só scanner, planner e analyzer")
    p.add_argument("--max_tokens_total", type=int, default=None)
    p.add_argument("--cache_dir", default=None)
    args = p.parse_args(argv)

    pasta_copia = tempfile.mkdtemp(prefix="teste_cego_")
    try:
        print("1/3 Execução normal...", file=sys.stderr)
        normal = rodar(args.repo, args.subdir, args)

        print("2/3 Criando a cópia neutra...", file=sys.stderr)
        with abrir_repositorio(args.repo, args.subdir) as repo:
            volta = criar_copia_neutra(repo, pasta_copia, args.nivel)

        print("3/3 Execução na cópia neutra...", file=sys.stderr)
        cego = rodar(pasta_copia, [], args)
    except (RepositoryError, ErroLLM, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(pasta_copia, ignore_errors=True)

    a, b = classes_por_padrao(normal, {}), classes_por_padrao(cego, volta)
    print(f"\nTeste cego (nível: {args.nivel})")
    print(f"  normal: {len(a)} padrões confirmados | cego: {len(b)} padrões confirmados\n")
    # A LLM pode listar uma classe a mais ou a menos de uma execução para outra; o que importa é achar o MESMO padrão
    # nas MESMAS classes centrais. Por isso comparamos por padrão e medimos a sobreposição das classes.
    todos_padroes = sorted(set(a) | set(b))
    iguais, sobrepostos = True, True
    for padrao in todos_padroes:
        normais, cegas = a.get(padrao, set()), b.get(padrao, set())
        comuns = normais & cegas
        iguais &= normais == cegas
        sobrepostos &= bool(comuns)
        print(f"  {padrao}: comuns {sorted(comuns) or '-'} | só normal {sorted(normais - cegas) or '-'} | só cego {sorted(cegas - normais) or '-'}")
    if iguais:
        veredito = "IDÊNTICO (a detecção não depende dos nomes)"
    elif sobrepostos:
        veredito = "EQUIVALENTE (mesmos padrões nas mesmas classes centrais; só mudou a lista de classes de apoio)"
    else:
        veredito = "DIFERENTE (veja as linhas acima)"
    print("\n  RESULTADO:", veredito)
    return 0


if __name__ == "__main__":
    sys.exit(main())
