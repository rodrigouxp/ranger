"""Orchestrator e linha de comando.

Fluxo: ler o repositório -> indexar (sem LLM) -> rodar os detectors escolhidos -> verificar -> gerar o relatório.

Exemplos:
  python main.py --repo https://github.com/qos-ch/slf4j --subdir slf4j-api/src/main/java --padroes composite
  python main.py --repo ./minha_pasta --dry_run
"""
import argparse
import os
import sys

from class_index import ClassIndex
from detectors import DETECTORS
from llm import ErroLLM, LLMClient, PASTA_CACHE_PADRAO
from relatorio import formatar_texto, montar_relatorio, salvar_json
from repository import RepositoryError, abrir_repositorio
from verificador import Verificador


class Orchestrator:
    """Coordena os agentes. Não imprime nada: avisa o andamento pelo callback e devolve o relatório."""

    def __init__(self, repo, subdirs=None, padroes=None, usar_verificador=True, max_tokens_total=None,
                 dry_run=False, limite_arquivos=500, max_candidatos=15, cache_dir=None, callback=None, llm=None):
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
        self.cache_dir = cache_dir or os.environ.get("CACHE_DIR") or PASTA_CACHE_PADRAO
        self.callback = callback
        self.llm = llm or LLMClient(cache_dir=self.cache_dir, max_tokens_total=max_tokens_total)
        self.avisos = []

    def emitir(self, agente: str, etapa: str, contagem: int = 0):
        """Evento de progresso. Um front (websocket) pode se ligar aqui passando um callback(agente, etapa, contagem)."""
        if self.callback:
            self.callback(agente, etapa, contagem)

    def executar(self) -> dict:
        if not self.dry_run:
            self.llm.exigir_chave()  # falha cedo, antes de gastar tempo clonando e indexando

        with abrir_repositorio(self.repo, self.subdirs, self.limite_arquivos) as repositorio:
            # Lister: descobre quais arquivos fazem parte do escopo
            arquivos = repositorio.list_files(".").get("entries", [])
            self.emitir("lister", "arquivos_listados", len(arquivos))

            # Reader + indexador: lê cada arquivo e extrai o outline de tipos (estático, sem LLM)
            self.emitir("reader", "lendo", len(arquivos))
            indice = ClassIndex.construir(repositorio, self.cache_dir, emitir=self.emitir)
            self.emitir("indexador", "tipos_indexados", len(indice.tipos))
            self.avisos += indice.avisos
            if not indice.tipos:
                self.avisos.append("Nenhum tipo (classe/interface/enum) foi encontrado no escopo informado.")

            detectors = [DETECTORS[n](max_candidatos=self.max_candidatos) for n in self.nomes_padroes]
            if self.dry_run:
                extra = self._dry_run(detectors, indice)
                resultados = {d.nome: [] for d in detectors}
            else:
                extra = {}
                resultados = self._rodar_detectors(detectors, indice)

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
            "verificador": self.usar_verificador,
            "max_tokens_total": self.max_tokens_total,
            "dry_run": self.dry_run,
            "max_candidatos": self.max_candidatos,
            "limite_arquivos": self.limite_arquivos,
        }
        self.avisos += self.llm.avisos
        for d in detectors:
            self.avisos += d.avisos
        relatorio = montar_relatorio(parametros, escopo, resultados, self.llm.uso, self.avisos, self.llm.limite_atingido)
        relatorio.update(extra)
        self.emitir("relatorio", "pronto", len(relatorio["padroes_confirmados"]))
        return relatorio

    def _rodar_detectors(self, detectors, indice) -> dict:
        verificador = Verificador(self.llm) if self.usar_verificador else None
        resultados = {}
        for detector in detectors:
            agente = f"detector:{detector.nome}"
            if self.llm.limite_atingido:
                self.emitir(agente, "pulado_por_limite", 0)
                self.avisos.append(f"{detector.nome}: não executado, limite de tokens já atingido.")
                resultados[detector.nome] = []
                continue
            self.emitir(agente, "iniciado", 0)
            lista = detector.detect(indice, self.llm, self.emitir)
            if verificador:
                encontrados = [r for r in lista if r.encontrado]
                for i, r in enumerate(encontrados, 1):
                    verificador.verificar(r)
                    self.emitir("verificador", f"verificados:{detector.nome}", i)
            resultados[detector.nome] = lista
            self.emitir(agente, "concluido", sum(1 for r in lista if r.encontrado))
        if verificador:
            self.avisos += verificador.avisos
        return resultados

    def _dry_run(self, detectors, indice) -> dict:
        """Lista os candidatos e estima tokens, sem chamar a LLM."""
        resumo, verificador_max = {}, 0
        for detector in detectors:
            self.emitir(f"detector:{detector.nome}", "iniciado", 0)
            candidatos = detector.selecionar(indice)
            estimativa = detector.estimar_tokens(candidatos)
            resumo[detector.nome] = {
                "candidatos": len(candidatos),
                "pre_decididos": sum(1 for c in candidatos if c.pre_resultado is not None),
                "lista": [{"id": c.id, "tipos": c.tipos, "pontuacao": c.pontuacao} for c in candidatos],
                "tokens_entrada_estimados": estimativa["entrada"],
                "tokens_saida_maximos": estimativa["chamadas"] * self.llm.max_tokens_saida,
            }
            if self.usar_verificador:
                # pior caso: todo candidato analisado é confirmado pelo detector e vai ao verificador
                verificador_max += sum(len(c.evidencia_bruta()) // 4 + 250 for c in candidatos if c.pre_resultado is None)
            self.emitir(f"detector:{detector.nome}", "concluido", len(candidatos))
        return {"dry_run": resumo, "dry_run_verificador_max": verificador_max}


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
    p.add_argument("--saida_json", default="relatorio.json", help="onde salvar o relatório em JSON (padrão relatorio.json)")
    p.add_argument("--cache_dir", default=None, help="pasta dos caches (padrão: variável CACHE_DIR ou .cache)")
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
        )
        relatorio = orquestrador.executar()
    except (RepositoryError, ErroLLM, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    salvar_json(relatorio, args.saida_json)
    print(formatar_texto(relatorio))
    print(f"\nRelatório JSON salvo em {args.saida_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
