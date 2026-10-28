import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Carrega o .env ao lado deste arquivo antes de importar o llm, que lê as variáveis na importação.
# A chave vem do .env (ex.: GROQ_API_KEY ou GOOGLE_API_KEY), veja o .env.example
load_dotenv(Path(__file__).parent / ".env")

from agents import DocAgents
from detectors import DETECTORS
from fonte_repositorio import RepositoryError, abrir_repositorio
from graph import build_graph
from llm import build_models, model_names
from llm_client import ErroLLM, LLMClient, PASTA_CACHE_PADRAO
from relatorio import formatar_markdown, formatar_texto, salvar_json, tabela_de_tokens
from repository import Repository

# Repositório usado quando nenhum caminho é passado (relativo a esta pasta)
DEFAULT_REPO = Path(__file__).parent / "../../junit4"


def print_usage_report(relatorio: dict):
    """Tokens por nó (planner, analyzer, verificador, writer, reviewer) e no total: UM contador para o pipeline inteiro."""
    print("\n".join(tabela_de_tokens(relatorio["tokens"]["por_no"], relatorio["tokens"]["total"])))


# ==== [Execução do pipeline] ====
# Função (e não script solto) para o avaliar.py e o teste_cego.py poderem rodar o pipeline em código.
def executar_pipeline(repo: str, subdirs=(), padroes=None, *, analyzer: str = "detectores", usar_verificador: bool = True,
                      usar_planner: bool = True, max_tokens_total: int | None = None, dry_run: bool = False,
                      max_candidatos: int = 15, concorrencia: int = 1, limite_arquivos: int = 500,
                      cache_dir: str | None = None, max_files: int = 20, max_revisions: int = 2,
                      forcar_revisao: int = 0, callback=None, so_deteccao: bool = False) -> dict:
    """Roda scanner -> planner -> analyzer -> writer -> reviewer. Devolve {relatorio, document, cards, ...}."""
    padroes = list(padroes) if padroes else list(DETECTORS)
    desconhecidos = [p for p in padroes if p not in DETECTORS]
    if desconhecidos:
        raise ValueError(f"Padrão(ões) desconhecido(s): {', '.join(desconhecidos)}. Disponíveis: {', '.join(DETECTORS)}")
    if (dry_run or so_deteccao) and analyzer != "detectores":
        raise ValueError("--dry_run e --so_deteccao só existem no modo --analyzer detectores.")

    cache = cache_dir or os.environ.get("CACHE_DIR") or PASTA_CACHE_PADRAO
    client = LLMClient(cache_dir=cache, max_tokens_total=max_tokens_total)
    if not dry_run:
        client.exigir_chave()   # falha cedo, antes de gastar tempo clonando e indexando

    # O repositório precisa ficar aberto durante todo o grafo: os detectores leem trechos de métodos dos arquivos.
    with abrir_repositorio(repo, list(subdirs), limite_arquivos) as fonte:
        agents = DocAgents(
            repository=Repository(root_dir=fonte.root_dir, subdirs=fonte.subdirs),
            models={} if dry_run else build_models(),   # sem chave o dry_run não monta modelo nenhum
            max_files=max_files, max_revisions=max_revisions, cache_dir=os.path.join(cache, "fichas"),
            fonte=fonte, client=client, analyzer_mode=analyzer, padroes=padroes, usar_verificador=usar_verificador,
            usar_planner=usar_planner, max_candidatos=max_candidatos, force_review=forcar_revisao, callback=callback,
        )
        modelos = model_names()
        parametros = {
            "repo": repo, "padroes": padroes, "analyzer": analyzer, "verificador": usar_verificador, "planner": usar_planner,
            "modelo": client.modelo, "modelo_detector": client.modelo_detector,
            "modelo_planner": modelos["planner"], "modelo_writer": modelos["writer"],
            "max_tokens_total": max_tokens_total, "dry_run": dry_run, "max_candidatos": max_candidatos,
            "limite_arquivos": limite_arquivos, "max_revisions": max_revisions,
        }

        if dry_run:
            estimativa = agents.dry_run()
            relatorio = agents.build_report(parametros)
            relatorio["dry_run"] = {"candidatos": estimativa["candidatos"], "tokens_estimados": estimativa["tokens_estimados"]}
            relatorio["plano"] = estimativa["plano"]
            return {"relatorio": relatorio, "document": None, "cards": [], "approved": None, "revision": 0}

        if so_deteccao:    # avaliação: pula writer e reviewer (os mesmos nós scanner, planner e analyzer)
            result = agents.detect_only()
        else:
            result = build_graph(agents).invoke(
                {"cards": [], "usage": [], "revision": 0, "feedback": "", "analyzed": []},
                config={"max_concurrency": concorrencia, "recursion_limit": 50})
        relatorio = agents.build_report(parametros)
        relatorio["pipeline"] = {"aprovado": result.get("approved"), "revisoes": result.get("revision", 0),
                                 "plano": {"patterns": result.get("patterns", []), "candidate_ids": result.get("candidate_ids", [])}}
        if analyzer == "fichas":
            relatorio["avisos"].append("modo fichas: os patterns encontrados estão em analise.json (cards por arquivo), não em padroes_confirmados.")
    return {"relatorio": relatorio, "document": result.get("document") or result.get("draft", ""),
            "cards": result["cards"], "approved": result.get("approved"), "revision": result.get("revision", 0)}


# ==== [Argumentos] ====
# Cada flag aceita as duas grafias (--max-files e --max_files), a do Guilherme e a do motor de detecção.
def ler_argumentos(argv=None):
    parser = argparse.ArgumentParser(description="Gera um relatório de design patterns de um repositório com múltiplos agentes")
    parser.add_argument("repo_posicional", nargs="?", metavar="repo", help="caminho da pasta ou URL do GitHub a analisar")
    parser.add_argument("--repo", dest="repo_opcao", help="o mesmo que o argumento posicional")
    parser.add_argument("--subdir", action="append", default=[], help="subpasta a analisar (pode repetir)")
    parser.add_argument("--padroes", default=",".join(DETECTORS), help=f"padrões separados por vírgula. Disponíveis: {', '.join(DETECTORS)}")
    parser.add_argument("--analyzer", choices=["detectores", "fichas"], default="detectores",
                        help="detectores: um detector por pattern e verificador (padrão). fichas: uma ficha por arquivo (versão original)")
    parser.add_argument("--sem_verificador", "--sem-verificador", action="store_true", help="não roda o verificador (critic)")
    parser.add_argument("--sem_planner", "--sem-planner", action="store_true", help="plano determinístico, sem LLM no planner")
    parser.add_argument("--max_tokens_total", "--max-tokens-total", type=int, default=None, help="limite global de tokens (entrada + saída)")
    parser.add_argument("--dry_run", "--dry-run", action="store_true",
                        help="scanner + plano determinístico + estimativa de tokens por nó, sem chamar a LLM")
    parser.add_argument("--max_candidatos", "--max-candidatos", type=int, default=15, help="máximo de candidatos por pattern (padrão 15)")
    parser.add_argument("--limite_arquivos", "--limite-arquivos", type=int, default=500, help="máximo de arquivos lidos (padrão 500)")
    parser.add_argument("--concurrency", "--concorrencia", dest="concurrency", type=int, default=1,
                        help="analyzers em paralelo (cuidado com rate limit)")
    parser.add_argument("--cache_dir", "--cache-dir", default=None, help="pasta dos caches (padrão: variável CACHE_DIR ou .cache)")
    parser.add_argument("--out", default="DOCUMENTACAO.md", help="onde salvar a documentação (narrativa + tabelas)")
    parser.add_argument("--saida_json", "--saida-json", default="relatorio.json", help="relatório estruturado do motor (padrão relatorio.json)")
    parser.add_argument("--saida_md", "--saida-md", default=None, help="se informado, salva também o relatório do motor em Markdown")
    parser.add_argument("--max-files", "--max_files", dest="max_files", type=int, default=20, help="arquivos que o planner escolhe (modo fichas)")
    parser.add_argument("--max-revisions", "--max_revisions", dest="max_revisions", type=int, default=2, help="revisões do reviewer")
    parser.add_argument("--forcar_revisao", "--forcar-revisao", type=int, default=0, metavar="N",
                        help="demonstração do laço: o reviewer recusa as N primeiras versões")
    parser.add_argument("--graph", action="store_true", help="só imprime o grafo em mermaid")
    return parser, parser.parse_args(argv)


def main(argv=None) -> int:
    # Garante acentos corretos no terminal do Windows.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    parser, args = ler_argumentos(argv)

    if args.graph:
        # o desenho do grafo não precisa de repositório, chave nem modelo
        agents = DocAgents(repository=Repository(root_dir="."), models={}, cache_dir=os.path.join(PASTA_CACHE_PADRAO, "fichas"))
        print(build_graph(agents).get_graph().draw_mermaid())
        return 0

    repo = args.repo_opcao or args.repo_posicional
    if not repo:
        if not DEFAULT_REPO.is_dir():
            parser.error("informe o repositório (URL ou pasta), com --repo ou como primeiro argumento")
        repo = str(DEFAULT_REPO.resolve())
    padroes = [p.strip() for p in args.padroes.split(",") if p.strip()]

    try:
        resultado = executar_pipeline(
            repo, args.subdir, padroes, analyzer=args.analyzer, usar_verificador=not args.sem_verificador,
            usar_planner=not args.sem_planner, max_tokens_total=args.max_tokens_total, dry_run=args.dry_run,
            max_candidatos=args.max_candidatos, concorrencia=args.concurrency, limite_arquivos=args.limite_arquivos,
            cache_dir=args.cache_dir, max_files=args.max_files, max_revisions=args.max_revisions,
            forcar_revisao=args.forcar_revisao,
        )
    except (RepositoryError, ErroLLM, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2

    relatorio = resultado["relatorio"]
    salvar_json(relatorio, args.saida_json)
    if args.saida_md:
        Path(args.saida_md).write_text(formatar_markdown(relatorio), encoding="utf-8")
    if args.dry_run:
        print(formatar_texto(relatorio))
        print(f"\nRelatório JSON salvo em {args.saida_json}")
        return 0

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(resultado["document"])
    # Fichas estruturadas (pattern, papel, arquivo, evidência, confiança) para um futuro painel de evidências
    with open("analise.json", "w", encoding="utf-8") as f:
        json.dump(resultado["cards"], f, ensure_ascii=False, indent=2)

    print(f"\nDocumentação salva em {args.out} (aprovada: {resultado['approved']}, revisões: {resultado['revision']})")
    print(f"Relatório JSON salvo em {args.saida_json}" + (f" e Markdown em {args.saida_md}" if args.saida_md else ""))
    for aviso in relatorio["avisos"]:
        print(f"Aviso: {aviso}")
    print()
    print_usage_report(relatorio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
