"""Orchestrator e linha de comando.

Fluxo (um grafo LangGraph, veja grafo.py):
  ler o repositório -> indexar (sem LLM) -> detectors escolhidos -> verificar cada achado -> relatório

Exemplos:
  python main.py --repo https://github.com/qos-ch/slf4j --subdir slf4j-api/src/main/java --padroes composite
  python main.py --repo ./minha_pasta --dry_run
  python main.py --repo ./minha_pasta --graph
"""
import argparse
import os
import sys
from pathlib import Path

try:  # opcional: lê GROQ_API_KEY, LLM_MODEL etc. de um arquivo .env ao lado deste (veja .env.example)
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

from class_index import ClassIndex
from detectors import DETECTORS
from grafo import despachar, montar_grafo
from llm_client import ErroLLM, LLMClient, PASTA_CACHE_PADRAO
from relatorio import formatar_markdown, formatar_texto, montar_relatorio, salvar_json
from fonte_repositorio import RepositoryError, abrir_repositorio
from verificador import Verificador


class Orchestrator:
    """Coordena os agentes. Não imprime nada: avisa o andamento pelo callback e devolve o relatório."""

    def __init__(self, repo, subdirs=None, padroes=None, usar_verificador=True, max_tokens_total=None,
                 dry_run=False, limite_arquivos=500, max_candidatos=15, cache_dir=None, callback=None, llm=None,
                 concorrencia=1):
        self.repo = repo
        self.subdirs = list(subdirs or [])
        self.nomes_padroes = list(padroes) if padroes else list(DETECTORS)
        desconhecidos = [p for p in self.nomes_padroes if p not in DETECTORS]
        if desconhecidos:
            raise ValueError(f"Padrão(ões) desconhecido(s): {', '.join(desconhecidos)}. Disponíveis: {', '.join(DETECTORS)}")
        self.usar_verificador = usar_verificador
        self.max_tokens_total = max_tokens_total
        self.dry_run = dry_run
        self.limite_arquivos = limite_arquivos
        self.max_candidatos = max_candidatos
        self.concorrencia = concorrencia
        self.cache_dir = cache_dir or os.environ.get("CACHE_DIR") or PASTA_CACHE_PADRAO
        self.callback = callback
        self.llm = llm or LLMClient(cache_dir=self.cache_dir, max_tokens_total=max_tokens_total)
        self.verificador = Verificador(self.llm) if usar_verificador and not dry_run else None
        self.avisos = []
        # preenchidos durante a execução e lidos pelos nós do grafo
        self._repositorio = None
        self._indice = None

    def emitir(self, agente: str, etapa: str, contagem: int = 0):
        """Evento de progresso. Um front (websocket) pode se ligar aqui passando um callback(agente, etapa, contagem)."""
        if self.callback:
            self.callback(agente, etapa, contagem)

    def grafo_mermaid(self) -> str:
        return montar_grafo(self).get_graph().draw_mermaid()

    def executar(self) -> dict:
        if not self.dry_run:
            self.llm.exigir_chave()  # falha cedo, antes de gastar tempo clonando e indexando

        # O repositório precisa ficar aberto durante todo o grafo: os detectors leem trechos de métodos dos arquivos.
        with abrir_repositorio(self.repo, self.subdirs, self.limite_arquivos) as repositorio:
            self._repositorio = repositorio
            aplicacao = montar_grafo(self)
            estado = aplicacao.invoke(
                {"padroes": self.nomes_padroes, "analises": []},
                config={"max_concurrency": self.concorrencia, "recursion_limit": 50},
            )
        return estado["relatorio"]

    # ---------- nós do grafo ----------

    def no_ler_e_indexar(self, estado) -> dict:
        """Lister + Reader + indexador: descobre os arquivos do escopo e extrai o outline de tipos (estático, sem LLM)."""
        arquivos = self._repositorio.list_files(".").get("entries", [])
        self.emitir("lister", "arquivos_listados", len(arquivos))
        self.emitir("reader", "lendo", len(arquivos))
        self._indice = ClassIndex.construir(self._repositorio, self.cache_dir, emitir=self.emitir)
        self.emitir("indexador", "tipos_indexados", len(self._indice.tipos))
        self.avisos += self._indice.avisos
        if not self._indice.tipos:
            self.avisos.append("Nenhum tipo (classe/interface/enum) foi encontrado no escopo informado.")
        return {"arquivos_listados": len(arquivos)}

    def despachar_padroes(self, estado) -> list:
        return despachar(estado["padroes"])

    def no_analisar_padrao(self, entrada) -> dict:
        """Roda UM detector e, se for o caso, o verificador sobre os achados dele."""
        detector = DETECTORS[entrada["padrao"]](max_candidatos=self.max_candidatos)
        agente = f"detector:{detector.nome}"
        self.emitir(agente, "iniciado", 0)

        if self.dry_run:
            analise = {"padrao": detector.nome, "resultados": [], "avisos": [], "dry_run": self._resumo_dry_run(detector)}
            self.emitir(agente, "concluido", analise["dry_run"]["candidatos"])
            return {"analises": [analise]}

        if self.llm.limite_atingido:
            self.emitir(agente, "pulado_por_limite", 0)
            return {"analises": [{"padrao": detector.nome, "resultados": [],
                                  "avisos": [f"{detector.nome}: não executado, limite de tokens já atingido."]}]}

        resultados = detector.detect(self._indice, self.llm, self.emitir)
        if self.verificador:
            encontrados = [r for r in resultados if r.encontrado]
            for i, r in enumerate(encontrados, 1):
                self.verificador.verificar(r)
                self.emitir("verificador", f"verificados:{detector.nome}", i)
        self.emitir(agente, "concluido", sum(1 for r in resultados if r.encontrado))
        return {"analises": [{"padrao": detector.nome, "resultados": resultados, "avisos": list(detector.avisos)}]}

    def _resumo_dry_run(self, detector) -> dict:
        """Lista os candidatos do detector e estima tokens, sem chamar a LLM."""
        candidatos = detector.selecionar(self._indice)
        estimativa = detector.estimar_tokens(candidatos)
        return {
            "candidatos": len(candidatos),
            "pre_decididos": sum(1 for c in candidatos if c.pre_resultado is not None),
            "lista": [{"id": c.id, "tipos": c.tipos, "pontuacao": c.pontuacao} for c in candidatos],
            "tokens_entrada_estimados": estimativa["entrada"],
            "tokens_saida_maximos": estimativa["chamadas"] * self.llm.max_tokens_saida,
            # pior caso do verificador: todo candidato analisado é confirmado pelo detector
            "verificador_max": sum(len(c.evidencia_bruta()) // 4 + 250 for c in candidatos if c.pre_resultado is None),
        }

    def no_relatorio(self, estado) -> dict:
        # os nós paralelos terminam em ordem imprevisível: reordena pela ordem pedida pelo usuário
        por_padrao = {a["padrao"]: a for a in estado["analises"]}
        analises = [por_padrao[p] for p in self.nomes_padroes if p in por_padrao]
        resultados = {a["padrao"]: a["resultados"] for a in analises}
        for a in analises:
            self.avisos += a["avisos"]
        if self.verificador:
            self.avisos += self.verificador.avisos
        self.avisos += self.llm.avisos

        indice = self._indice
        escopo = {
            "subdirs": self.subdirs,
            "arquivos_lidos": indice.arquivos_lidos,
            "tipos_indexados": len(indice.tipos),
            "linguagens": indice.linguagens,
        }
        parametros = {
            "repo": self.repo,
            "padroes": self.nomes_padroes,
            "modelo": self.llm.modelo,
            "modelo_detector": self.llm.modelo_detector,
            "verificador": self.usar_verificador,
            "max_tokens_total": self.max_tokens_total,
            "dry_run": self.dry_run,
            "max_candidatos": self.max_candidatos,
            "limite_arquivos": self.limite_arquivos,
        }
        relatorio = montar_relatorio(parametros, escopo, resultados, self.llm.uso, self.avisos, self.llm.limite_atingido)
        if self.dry_run:
            relatorio["dry_run"] = {a["padrao"]: a["dry_run"] for a in analises}
            relatorio["dry_run_verificador_max"] = (
                sum(a["dry_run"]["verificador_max"] for a in analises) if self.usar_verificador else 0
            )
        self.emitir("relatorio", "pronto", len(relatorio["padroes_confirmados"]))
        return {"relatorio": relatorio}


def ler_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Detecta padrões de projeto em qualquer repositório, lendo-o em tempo de execução.")
    p.add_argument("--repo", required=True, help="URL do GitHub ou caminho de uma pasta local")
    p.add_argument("--subdir", action="append", default=[], help="subpasta a analisar (pode repetir)")
    p.add_argument("--padroes", default=",".join(DETECTORS), help=f"padrões separados por vírgula. Disponíveis: {', '.join(DETECTORS)}")
    p.add_argument("--sem_verificador", action="store_true", help="não roda o verificador (critic)")
    p.add_argument("--max_tokens_total", type=int, default=None, help="limite global de tokens (entrada + saída)")
    p.add_argument("--dry_run", action="store_true", help="lista candidatos e estima tokens, sem chamar a LLM")
    p.add_argument("--limite_arquivos", type=int, default=500, help="máximo de arquivos lidos (padrão 500)")
    p.add_argument("--max_candidatos", type=int, default=15, help="máximo de candidatos por detector (padrão 15)")
    p.add_argument("--concorrencia", type=int, default=1, help="detectors em paralelo (cuidado com o limite de tokens/min da Groq)")
    p.add_argument("--saida_json", default="relatorio.json", help="onde salvar o relatório em JSON (padrão relatorio.json)")
    p.add_argument("--saida_md", default=None, help="se informado, salva também um relatório em Markdown (tabelas por padrão)")
    p.add_argument("--cache_dir", default=None, help="pasta dos caches (padrão: variável CACHE_DIR ou .cache)")
    p.add_argument("--graph", action="store_true", help="só imprime o grafo de agentes em Mermaid e sai")
    return p.parse_args(argv)


def imprimir_progresso(agente, etapa, contagem):
    print(f"[{agente}] {etapa} ({contagem})", file=sys.stderr)


def main(argv=None) -> int:
    # Garante acentos corretos no terminal do Windows.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    args = ler_argumentos(argv)
    padroes = [p.strip() for p in args.padroes.split(",") if p.strip()]
    try:
        orquestrador = Orchestrator(
            repo=args.repo, subdirs=args.subdir, padroes=padroes, usar_verificador=not args.sem_verificador,
            max_tokens_total=args.max_tokens_total, dry_run=args.dry_run, limite_arquivos=args.limite_arquivos,
            max_candidatos=args.max_candidatos, cache_dir=args.cache_dir, callback=imprimir_progresso,
            concorrencia=args.concorrencia,
        )
        if args.graph:
            print(orquestrador.grafo_mermaid())
            return 0
        relatorio = orquestrador.executar()
    except (RepositoryError, ErroLLM, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    salvar_json(relatorio, args.saida_json)
    if args.saida_md:
        Path(args.saida_md).write_text(formatar_markdown(relatorio), encoding="utf-8")
    print(formatar_texto(relatorio))
    print(f"\nRelatório JSON salvo em {args.saida_json}" + (f" e Markdown em {args.saida_md}" if args.saida_md else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
