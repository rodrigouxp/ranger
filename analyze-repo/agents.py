import os
import re
import threading

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END
from langgraph.types import Send

import llm
from cache import CardCache
from class_index import ClassIndex
from detectors import DETECTORS
from fonte_repositorio import Repository as FonteRepositorio
from llm_client import ErroLLM, LIMITADOR, LimiteDeTokensAtingido, LLMClient, MENSAGEM_SEM_CONEXAO
from prompts import (ANALYZER_PROMPT, PLANNER_DETECTORES_PROMPT, PLANNER_PROMPT, PROMPT_VERSION, REVIEWER_DETECTORES_PROMPT,
                     REVIEWER_PROMPT, WRITER_NARRATIVA_PROMPT, WRITER_PROMPT)
from relatorio import (_agrupar, cards_dos_resultados, classes_fora_dos_resultados, montar_documento, montar_relatorio,
                       narrativa_deterministica, texto_dos_achados)
from repository import Repository, truncate
from state import AnalyzerInput, BatchAnalysis, DetectorInput, DocState, PADROES, Plan, Review
from verificador import SYSTEM_PROMPT as PROMPT_VERIFICADOR, Verificador

# ==== [Orçamento por chamada] ====
# No plano gratuito da Groq cada modelo aceita ~8000 tokens/min somando entrada e saída (com o
# raciocínio do gpt-oss). Um pedido maior que isso falha com 413 e repetir não adianta, então toda
# entrada variável é limitada aqui. Medido em caracteres: código e caminhos dão ~2 a 3 caracteres por token.
# Além do corte por chamada, o LIMITADOR (llm_client.py) espera quando a soma do último minuto passaria do teto.
TREE_CHARS = 5000          # árvore enviada ao planner
HINTS_CHARS = 2000         # candidatos da heurística enviados ao planner e ao reviewer
NOT_ANALYZED_CHARS = 2000  # árvore de não analisados enviada ao reviewer
FILE_CHARS = 5000          # cada arquivo lido pelo analyzer
BATCH_CHARS = 9000         # soma dos arquivos num lote do analyzer
BATCH_FILES = 6            # arquivos por lote: saídas longas fazem o modelo quebrar o JSON
# modo detectores: o planner recebe a árvore mais curta e a lista de candidatos do pré-filtro estático
TREE_CHARS_DETECTORES = 3000
CANDIDATES_CHARS = 4000    # candidatos enviados ao planner
PENDING_CHARS = 1500       # candidatos não analisados enviados ao reviewer

MODOS = ("detectores", "fichas")


# Fluxo: scanner -> planner -> analyzer (em paralelo) -> writer -> reviewer
#        e o reviewer aprova, pede mais evidência (volta ao analyzer) ou pede reescrita (volta ao writer)
# Modo "detectores" (padrão): o analyzer roda um PatternDetector + o verificador por candidato do plano.
# Modo "fichas" (versão original do Guilherme): o analyzer gera uma ficha por arquivo com a LLM.
class DocAgents:

    def __init__(self, repository: Repository, models: dict, max_files: int = 20,
                 max_revisions: int = 2, cache_dir: str = ".doc_cache", *,
                 fonte: FonteRepositorio | None = None, client: LLMClient | None = None,
                 model_names: dict | None = None, analyzer_mode: str = "detectores", padroes: list | None = None,
                 usar_verificador: bool = True, usar_planner: bool = True, max_candidatos: int = 15,
                 force_review: int = 0, callback=None):
        if analyzer_mode not in MODOS:
            raise ValueError(f"Modo do analyzer desconhecido: {analyzer_mode}. Use: {', '.join(MODOS)}")
        self.repo = repository
        self.models = models
        self.model_names = model_names or llm.model_names()
        self.max_files = max_files
        self.max_revisions = max_revisions
        self.cache = CardCache(cache_dir, PROMPT_VERSION)
        self.mode = analyzer_mode
        self.patterns = list(padroes) if padroes else list(DETECTORS)
        self.use_planner = usar_planner
        self.max_candidatos = max_candidatos
        self.force_review = force_review          # demonstra o laço: os N primeiros pareceres são recusas forçadas
        self.callback = callback
        # Motor de detecção. O índice e os candidatos ficam AQUI, na instância, e não no state do grafo:
        # são grandes e não precisam ser copiados a cada nó. No state vai só o resumo (id, tipos, pontuação).
        self.fonte = fonte or FonteRepositorio(repository.root_dir, repository.subdirs)
        self.client = client or LLMClient(cache_dir=cache_dir)
        self.detectors = {nome: DETECTORS[nome](max_candidatos=max_candidatos) for nome in self.patterns}
        self.verificador = Verificador(self.client) if usar_verificador else None
        self.index: ClassIndex | None = None
        self.candidates: dict = {}                # id -> Candidato
        self.results: dict = {}                   # id -> Result (já passou por detector e verificador)
        self.avisos: list = []
        self._lock = threading.Lock()

    # Evento de progresso: um front (websocket) pode se ligar passando callback(agente, etapa, contagem)
    def emit(self, agente: str, etapa: str, contagem: int = 0):
        if self.callback:
            self.callback(agente, etapa, contagem)

    # ==== [1. Scanner] ====
    # Não usa LLM: lista os arquivos, marca candidatos a pattern por regex e, no modo detectores,
    # monta o índice de tipos (AST) e roda o pré-filtro estático de cada detector
    def scanner(self, state: DocState) -> dict:
        files = self.repo.scan()
        if self.mode == "detectores":
            # só o que o motor indexa (sem testes nem código gerado, respeitando o limite de arquivos)
            indexaveis = set(self.fonte.list_files(".").get("entries", []))
            files = {p: s for p, s in files.items() if p in indexaveis}
        if not files:
            raise ValueError(f"Nenhum arquivo de código encontrado em {os.path.abspath(self.repo.root_dir)}")
        hints = self.repo.pattern_hints(files)
        update = {"files": files, "hints": hints}
        print(f"[scanner] {len(files)} arquivos relevantes, {len(hints)} candidatos a pattern (regex)")
        self.emit("scanner", "arquivos_listados", len(files))

        if self.mode == "detectores":
            self.index = ClassIndex.construir(self.fonte, self.client.cache_dir_base, emitir=self.emit)
            self.avisos += [a for a in self.index.avisos if a not in self.avisos]
            if not self.index.tipos:
                self.avisos.append("Nenhum tipo (classe/interface/enum) foi encontrado no escopo informado.")
            resumo = {}
            for nome in self.patterns:
                lista = self.detectors[nome].unicos(self.index)       # pré-filtro estático, sem LLM
                for c in lista:
                    self.candidates[c.id] = c
                resumo[nome] = [{"id": c.id, "tipos": c.tipos, "pontuacao": c.pontuacao, "pre": c.pre_resultado is not None}
                                for c in lista]
            update["candidates"] = resumo
            print(f"[scanner] {len(self.index.tipos)} tipos indexados; candidatos por pattern: "
                  + ", ".join(f"{n}={len(v)}" for n, v in resumo.items()))
            self.emit("scanner", "candidatos", sum(len(v) for v in resumo.values()))
        return update

    # ==== [2. Planner] ====
    # Escolhe o que investigar. Modo fichas: quais arquivos ler. Modo detectores: quais candidatos analisar.
    def planner(self, state: DocState) -> dict:
        if self.mode == "detectores":
            return self._planner_detectores(state)
        files = state["files"]
        plan, usages = self._structured("planner", Plan, [
            SystemMessage(PLANNER_PROMPT.format(max_files=self.max_files)),
            HumanMessage(f"Árvore:\n{Repository.compact_tree(files, TREE_CHARS)}\n\n"
                         f"Candidatos:\n{format_hints(state['hints'])}"),
        ], 400)

        # o LLM pode alucinar caminhos: só aceita os que existem
        selected = list(dict.fromkeys(p for p in plan.files if p in files))[: self.max_files]
        print(f"[planner] {plan.project_hint}\n[planner] {len(selected)} arquivos selecionados")
        return {"project_hint": plan.project_hint, "selected": selected, "usage": usages}

    def _planner_detectores(self, state: DocState) -> dict:
        deterministico = self.deterministic_plan(state["candidates"])
        plano, hint, usages = deterministico, "(plano determinístico)", []
        if self.use_planner and not self.client.limite_atingido and any(not c["pre"] for v in state["candidates"].values() for c in v):
            try:
                plan, usages = self._structured("planner", Plan, [
                    SystemMessage(PLANNER_DETECTORES_PROMPT.format(max_candidatos=self.max_candidatos)),
                    HumanMessage(f"Árvore:\n{Repository.compact_tree(state['files'], TREE_CHARS_DETECTORES)}\n\n"
                                 f"Dicas:\n{format_hints(state['hints'])}\n\n"
                                 f"Candidatos:\n{format_candidates(state['candidates'])}"),
                ], 400)
                plano = self._validar_plano(plan, state["candidates"])
                hint = plan.project_hint
                if not plano["candidate_ids"]:
                    raise ValueError("o planner não devolveu nenhum id de candidato válido")
            except LimiteDeTokensAtingido:
                self.avisos.append("planner: limite de tokens atingido; usando o plano determinístico.")
                plano = deterministico
            except Exception as erro:
                self._repassar_erro_de_chave(erro)
                self.avisos.append(f"planner: falhou ({type(erro).__name__}: {str(erro)[:100]}); usando o plano determinístico.")
                plano, hint = deterministico, "(plano determinístico)"
        fora = sum(len(v) for v in state["candidates"].values()) - len(plano["candidate_ids"])
        if fora > 0:
            self.avisos.append(f"{fora} candidato(s) ficaram fora do plano (limite de {self.max_candidatos} por pattern).")
        selected = sorted({a for cid in plano["candidate_ids"] for a in self.candidates[cid].arquivos.values()})
        print(f"[planner] {hint}\n[planner] {len(plano['candidate_ids'])} candidatos no plano, patterns: {', '.join(plano['patterns']) or '-'}")
        self.emit("planner", "plano", len(plano["candidate_ids"]))
        return {"project_hint": hint, "selected": selected, "patterns": plano["patterns"],
                "candidate_ids": plano["candidate_ids"], "usage": usages}

    # Plano sem LLM: por pattern, os candidatos de maior pontuação até max_candidatos, mais os já decididos pelo pré-filtro
    def deterministic_plan(self, candidates: dict) -> dict:
        ids = []
        for nome in self.patterns:
            lista = candidates.get(nome, [])
            ids += [c["id"] for c in lista if not c["pre"]][: self.max_candidatos] + [c["id"] for c in lista if c["pre"]]
        return {"patterns": [n for n in self.patterns if candidates.get(n)], "candidate_ids": ids}

    # O LLM pode inventar ids e passar do orçamento: aceita só ids que existem, dentro do limite por pattern
    def _validar_plano(self, plan: Plan, candidates: dict) -> dict:
        escolhidos = set(plan.candidate_ids)
        ids = []
        for nome in self.patterns:
            lista = candidates.get(nome, [])
            ids += [c["id"] for c in lista if not c["pre"] and c["id"] in escolhidos][: self.max_candidatos]
            ids += [c["id"] for c in lista if c["pre"]]      # decididos sem LLM: não custam nada
        padroes = [n for n in self.patterns if any(i.startswith(n + ":") for i in ids)]
        return {"patterns": padroes, "candidate_ids": ids}

    # Rota após o planner: um analyzer por candidato (ou por lote de arquivos, no modo fichas);
    # direto ao writer se nada foi selecionado
    def dispatch_selected(self, state: DocState):
        if self.mode == "detectores":
            return self._send_candidates(state.get("candidate_ids", [])) or "writer"
        return self._send_batches(state["selected"], state) or "writer"

    # ==== [3. Analyzer] ====
    # Modo detectores: roda o detector do pattern no candidato e passa o achado pelo verificador.
    # Modo fichas: gera uma ficha por arquivo do lote; arquivos que não mudaram vêm do cache
    def analyzer(self, state: AnalyzerInput) -> dict:
        if "candidate_id" in state:
            return self._analisar_candidato(state["candidate_id"])
        cards, to_analyze, usages = [], {}, []
        for path in state["batch"]:
            content = self.repo.read_file(path, FILE_CHARS)
            cached = self.cache.get(path, content)
            if cached:
                cards.append(cached)
            else:
                to_analyze[path] = content

        if to_analyze:
            found, usages = self._analyze_with_split(to_analyze, state["project_hint"])
            by_path = {c.path: c for c in found}
            for path, content in to_analyze.items():
                card = by_path.get(path)
                if card is None:
                    print(f"[analyzer] ficha ausente para {path}")
                    continue
                data = card.model_dump()
                data["imports"] = Repository.extract_imports(content)
                self.cache.set(path, content, data)
                cards.append(data)

        print(f"[analyzer] lote de {len(state['batch'])} arquivos ({len(to_analyze)} via LLM, "
              f"{len(state['batch']) - len(to_analyze)} do cache)")
        return {"cards": cards, "usage": usages}

    def _analisar_candidato(self, cid: str) -> dict:
        cand = self.candidates[cid]
        padrao = cid.split(":")[0]
        if cid in self.results:                      # o reviewer pediu de novo algo que já foi analisado
            return {"analyzed": []}
        try:
            resultado = self.detectors[padrao].analisar(cand, self.client)
            # o verificador só vê a evidência bruta do candidato, nunca a conclusão do detector
            if resultado.encontrado and self.verificador and cand.pre_resultado is None:
                self.verificador.verificar(resultado)
        except LimiteDeTokensAtingido:
            self.avisos.append(f"{padrao}: limite de tokens atingido; candidato {cid} ficou sem análise.")
            self.emit(f"detector:{padrao}", "pulado_por_limite", 0)
            return {"analyzed": [cid]}
        with self._lock:
            self.results[cid] = resultado
        confirmados = _agrupar([resultado])["confirmados"]
        print(f"[analyzer] {cid}: {'encontrado' if resultado.encontrado else 'não encontrado'}"
              + (f", verificador: {'ok' if resultado.verificado else 'recusou'}" if resultado.verificado is not None else ""))
        self.emit(f"detector:{padrao}", "analisado", int(resultado.encontrado))
        return {"cards": cards_dos_resultados(confirmados, PADROES), "analyzed": [cid]}

    # Saídas longas às vezes vêm com JSON quebrado: divide o lote ao meio e tenta de novo, até 1 arquivo
    def _analyze_with_split(self, contents: dict[str, str], hint: str) -> tuple[list, list]:
        body = "\n\n".join(f"=== {p} ===\n{c}" for p, c in contents.items())
        mensagens = [SystemMessage(ANALYZER_PROMPT), HumanMessage(f"Contexto: {hint}\n\n{body}")]
        try:
            result, usage = self._chamar("analyzer", lambda: llm.invoke_structured(
                self.models["analyzer"], BatchAnalysis, mensagens, "analyzer"), _chars(mensagens), 2000)
            return result.cards, [usage]
        except llm.InvalidOutput as e:
            if len(contents) == 1:
                print(f"[analyzer] desistindo de {next(iter(contents))}: {e}")
                return [], []
            items = list(contents.items())
            half = len(items) // 2
            print(f"[analyzer] saída inválida para {len(items)} arquivos, dividindo o lote")
            left, left_usage = self._analyze_with_split(dict(items[:half]), hint)
            right, right_usage = self._analyze_with_split(dict(items[half:]), hint)
            return left + right, left_usage + right_usage

    # ==== [4. Writer] ====
    # Escreve o relatório a partir das fichas, ou reescreve aplicando o feedback do reviewer.
    # Modo detectores: a LLM escreve só a narrativa; a tabela Papel | Classe | Arquivo vem do código.
    def writer(self, state: DocState) -> dict:
        if self.mode == "detectores":
            return self._writer_detectores(state)
        cards = state["cards"]
        parts = [f"Projeto: {state.get('project_hint', '')}"]
        if not state.get("feedback"):
            parts.append(f"Fichas:\n{format_cards(cards)}")
        else:
            # Na reescrita a versão anterior já resume as fichas: reenviar todas estoura o limite de
            # tokens por minuto do plano gratuito. Vão só o feedback e as fichas novas.
            parts.append(f"Versão anterior:\n{state['draft']}")
            parts.append(f"Feedback do revisor:\n{state['feedback']}")
            new_cards = cards[state.get("written_cards", 0):]
            if new_cards:
                parts.append(f"Fichas novas (incorpore-as):\n{format_cards(new_cards)}")
            parts.append("Reescreva corrigindo os pontos do feedback e mantendo o restante.")

        draft, usages = self._text("writer", [
            SystemMessage(WRITER_PROMPT),
            HumanMessage("\n\n".join(parts)),
        ], 1500)
        print(f"[writer] documentação gerada ({len(draft)} caracteres)")
        return {"draft": draft, "document": draft, "written_cards": len(cards), "usage": usages}

    def _writer_detectores(self, state: DocState) -> dict:
        confirmados = self.confirmed()
        feedback = state.get("feedback")
        draft, usages = None, []
        if confirmados and not self.client.limite_atingido:
            partes = [f"Projeto: {state.get('project_hint', '')}",
                      f"Achados confirmados:\n{texto_dos_achados(confirmados, PADROES)}"]
            if feedback:
                partes += [f"Versão anterior:\n{state['draft']}", f"Feedback do revisor:\n{feedback}",
                           "Reescreva corrigindo os pontos do feedback e mantendo o restante."]
            try:
                draft, usages = self._text("writer", [SystemMessage(WRITER_NARRATIVA_PROMPT), HumanMessage("\n\n".join(partes))], 700)
            except LimiteDeTokensAtingido:
                pass
            except Exception as erro:
                self._repassar_erro_de_chave(erro)
                self.avisos.append(f"writer: falhou ({type(erro).__name__}: {str(erro)[:100]}); usando narrativa determinística.")
        if draft is None:               # sem achados, sem tokens ou LLM falhou: o plano B não gasta nada
            draft = narrativa_deterministica(confirmados, PADROES, self._escopo())
        print(f"[writer] narrativa gerada ({len(draft)} caracteres), {len(confirmados)} instâncias nas tabelas")
        self.emit("writer", "narrativa", len(confirmados))
        return {"draft": draft, "document": self._documento(draft, confirmados),
                "written_cards": len(state["cards"]), "usage": usages}

    # ==== [5. Reviewer] ====
    # Confere o relatório contra as fichas e decide: aprovar, pedir mais evidência ou pedir reescrita
    def reviewer(self, state: DocState) -> dict:
        if self.mode == "detectores":
            return self._reviewer_detectores(state)
        analyzed = {c["path"] for c in state["cards"]}
        not_analyzed = {p: s for p, s in state["files"].items() if p not in analyzed}
        candidates = {p: h for p, h in state["hints"].items() if p not in analyzed}
        review, usages = self._structured("reviewer", Review, [
            SystemMessage(REVIEWER_PROMPT),
            HumanMessage(f"Fichas:\n{format_cards(state['cards'])}\n\n"
                         f"Candidatos não analisados:\n{format_hints(candidates)}\n\n"
                         f"Outros não analisados:\n{Repository.compact_tree(not_analyzed, NOT_ANALYZED_CHARS)}\n\n"
                         f"Documentação:\n{state['draft']}"),
        ], 500)

        feedback = "\n".join(f"- {item}" for item in review.feedback)
        missing = [p for p in review.missing_files if p in not_analyzed][:5]
        revision = state.get("revision", 0) + 1
        print(f"\n========================\n[reviewer] revisão {revision}\n - Aprovado: {review.approved}"
              f"\n - Feedback:\n{feedback}\n - Arquivos pedidos: {missing}\n========================\n")
        return {"approved": review.approved, "feedback": feedback, "missing": missing,
                "revision": revision, "usage": usages}

    def _reviewer_detectores(self, state: DocState) -> dict:
        confirmados = self.confirmed()
        revision = state.get("revision", 0) + 1
        draft, update = state["draft"], {}

        # 1. Conferência por código: o texto só pode citar classes que estão nos resultados confirmados
        invalidas = classes_fora_dos_resultados(
            draft, {c for r in confirmados for c in r.classes}, {t.nome for t in self.index.todos()}, self._vocabulario(confirmados))
        usages, missing = [], []
        if invalidas:
            approved, itens = False, [f"o texto cita classes que não estão nos resultados: {', '.join(invalidas)}; remova-as"]
        elif revision <= self.force_review:
            approved, itens = False, ["(laço de revisão forçado para demonstração) reescreva a narrativa de forma mais objetiva"]
        elif not confirmados or self.client.limite_atingido:
            approved, itens = True, []       # nada a conferir com a LLM
        else:
            # 2. Parecer da LLM sobre a narrativa, que também pode pedir para rodar detectores em candidatos pendentes
            pendentes = chr(10).join(f"{c.id} ({', '.join(c.tipos)})" for c in self.pending())
            rejeitados = self._texto_dos_rejeitados(confirmados) or "(nenhum)"
            try:
                review, usages = self._structured("reviewer", Review, [
                    SystemMessage(REVIEWER_DETECTORES_PROMPT),
                    HumanMessage(f"Achados confirmados:\n{texto_dos_achados(confirmados, PADROES)}\n\n"
                                 f"Rejeitados pelo verificador: {rejeitados}\n\n"
                                 f"Candidatos não analisados:\n{truncate(pendentes, PENDING_CHARS) or '(nenhum)'}\n\n"
                                 f"Narrativa:\n{draft}"),
                ], 500)
                approved, itens = review.approved, list(review.feedback)
                missing = self._ids_pedidos(review.missing_files)
            except LimiteDeTokensAtingido:
                approved, itens = True, []
            except Exception as erro:
                self._repassar_erro_de_chave(erro)
                self.avisos.append(f"reviewer: falhou ({type(erro).__name__}: {str(erro)[:100]}); narrativa aprovada sem parecer da LLM.")
                approved, itens = True, []

        # Última revisão e o texto ainda cita classe inventada: troca pela narrativa determinística (que só usa os resultados)
        if invalidas and revision >= self.max_revisions:
            draft = narrativa_deterministica(confirmados, PADROES, self._escopo())
            update = {"draft": draft, "document": self._documento(draft, confirmados)}
            self.avisos.append(f"reviewer: a narrativa continuava citando classes fora dos resultados ({', '.join(invalidas)}); "
                               "foi substituída pela versão determinística.")
        feedback = "\n".join(f"- {item}" for item in itens)
        print(f"\n========================\n[reviewer] revisão {revision}\n - Aprovado: {approved}"
              f"\n - Feedback:\n{feedback}\n - Candidatos pedidos: {missing}\n========================\n")
        self.emit("reviewer", "aprovado" if approved else "reprovado", revision)
        return {"approved": approved, "feedback": feedback, "missing": missing, "revision": revision, "usage": usages, **update}

    # Rota após o reviewer (loop de revisão do notebook)
    def route_after_review(self, state: DocState):
        if state["approved"]:
            return END
        if state["revision"] >= self.max_revisions:
            print("[reviewer] limite de revisões atingido, encerrando com a última versão")
            return END
        if state.get("missing"):
            if self.mode == "detectores":
                return self._send_candidates(state["missing"])     # "mais evidência" = rodar os detectores nestes candidatos
            return self._send_batches(state["missing"], state)
        return "writer"

    # Map-reduce: agrupa arquivos em lotes e cria um analyzer para cada lote (Send)
    def _send_batches(self, paths: list[str], state: DocState) -> list[Send]:
        batches, current, size = [], [], 0
        for path in paths:
            cost = min(state["files"].get(path, 0), FILE_CHARS)
            if current and (size + cost > BATCH_CHARS or len(current) >= BATCH_FILES):
                batches.append(current)
                current, size = [], 0
            current.append(path)
            size += cost
        if current:
            batches.append(current)
        hint = state.get("project_hint", "")
        return [Send("analyzer", {"batch": b, "project_hint": hint}) for b in batches]

    # Map-reduce do modo detectores: um analyzer para cada candidato (Send)
    def _send_candidates(self, ids: list[str]) -> list[Send]:
        entradas: list[DetectorInput] = [{"candidate_id": i} for i in dict.fromkeys(ids) if i in self.candidates]
        return [Send("analyzer", e) for e in entradas]

    # ==== [Resultados do motor de detecção] ====

    def confirmed(self) -> list:
        """Instâncias confirmadas (detector disse que sim e o verificador não recusou), em ordem estável."""
        return sorted(_agrupar(self.results.values())["confirmados"], key=lambda r: r.candidato_id)

    def rejected(self) -> list:
        return sorted(_agrupar(self.results.values())["rejeitados"], key=lambda r: r.candidato_id)

    def pending(self) -> list:
        """Candidatos do plano que ainda não passaram pelos detectores, por pontuação."""
        return sorted((c for i, c in self.candidates.items() if i not in self.results and c.pre_resultado is None),
                      key=lambda c: (-c.pontuacao, c.id))

    def _texto_dos_rejeitados(self, confirmados: list) -> str:
        """Rejeitados, sem as classes que o MESMO pattern já confirmou em outra instância (senão o reviewer se confunde)."""
        confirmadas = {(r.padrao, c) for r in confirmados for c in r.classes}
        partes = []
        for r in self.rejected():
            novas = [c for c in r.classes if (r.padrao, c) not in confirmadas]
            if novas:
                partes.append(f"como {PADROES[r.padrao]}: {', '.join(novas)}")
        return "; ".join(partes)

    def _ids_pedidos(self, pedidos: list[str]) -> list[str]:
        """O reviewer pode pedir um id, um tipo ou um arquivo: tudo vira ids de candidatos ainda não analisados."""
        pendentes = self.pending()
        ids = []
        for pedido in pedidos:
            pedido = pedido.strip()
            for c in pendentes:
                if pedido == c.id or pedido in c.tipos or pedido in c.arquivos.values():
                    if c.id not in ids:
                        ids.append(c.id)
        return ids[:5]

    def _escopo(self) -> dict:
        if self.index is None:      # modo fichas não monta o índice
            return {"subdirs": self.fonte.subdirs, "arquivos_lidos": len(self.fonte.list_files(".").get("entries", [])),
                    "tipos_indexados": 0, "linguagens": {}}
        return {"subdirs": self.fonte.subdirs, "arquivos_lidos": self.index.arquivos_lidos,
                "tipos_indexados": len(self.index.tipos), "linguagens": self.index.linguagens}

    def _documento(self, narrativa: str, confirmados: list) -> str:
        return montar_documento(narrativa, confirmados, PADROES, self.patterns, len(self.rejected()))

    def _vocabulario(self, confirmados: list) -> set:
        """Palavras CamelCase aceitas no texto mesmo que não sejam classes: nomes dos patterns e dos papéis."""
        palavras = {"JavaScript", "TypeScript", "GitHub", "List", "Map", "Set", "Collection", "Iterator", "Iterable", "Object",
                    "String", "Optional", "Deque", "Queue", "ArrayList", "HashMap", "LinkedList", "CopyOnWriteArrayList",
                    "Exception", "Throwable", "Runnable", "Comparable", "Class", "Void"}   # tipos comuns do JDK, não são do projeto
        for nome in PADROES.values():
            palavras |= {nome.replace(" ", ""), *nome.split()}
        for r in confirmados:
            for papel in r.papeis.values():
                palavras |= set(re.findall(r"[A-Za-z]+", papel))
        return palavras

    def build_report(self, parametros: dict) -> dict:
        """relatorio.json: as chaves fixas do motor (padroes_confirmados, rejeitados_pelo_verificador, ...)."""
        por_padrao = {nome: sorted((r for i, r in self.results.items() if i.startswith(nome + ":")), key=lambda r: r.candidato_id)
                      for nome in self.patterns}
        avisos = list(self.avisos)
        for fonte_de_avisos in (*self.detectors.values(), self.verificador, self.client):
            avisos += [a for a in (fonte_de_avisos.avisos if fonte_de_avisos else []) if a not in avisos]
        return montar_relatorio(parametros, self._escopo(), por_padrao, self.client.uso, avisos, self.client.limite_atingido)

    # ==== [Só detecção] ====
    # scanner + planner + analyzer em sequência, sem writer nem reviewer: usado por avaliar.py --so_deteccao
    def detect_only(self) -> dict:
        estado = self.scanner({})
        estado.update(self.planner(estado))
        for cid in estado["candidate_ids"]:
            self._analisar_candidato(cid)
        return {"cards": [], "patterns": estado["patterns"], "candidate_ids": estado["candidate_ids"]}

    # ==== [Modo --dry_run] ====
    # Scanner + plano determinístico + estimativa de tokens por nó. Nenhuma chamada de LLM.
    def dry_run(self) -> dict:
        estado = self.scanner({})
        plano = self.deterministic_plan(estado["candidates"])
        no_plano = set(plano["candidate_ids"])
        candidatos = {}
        for nome, lista in estado["candidates"].items():
            candidatos[nome] = {
                "total": len(lista), "no_plano": sum(1 for c in lista if c["id"] in no_plano),
                "pre_decididos": sum(1 for c in lista if c["pre"]),
                "lista": [{**c, "no_plano": c["id"] in no_plano} for c in lista],
            }
        # estimativas de pior caso (1 token ~ 4 caracteres de entrada; saída no máximo configurado)
        analyzer = verificador = 0
        for cid in plano["candidate_ids"]:
            cand = self.candidates[cid]
            if cand.pre_resultado is None:
                detector = self.detectors[cid.split(":")[0]]
                analyzer += detector.estimar_tokens([cand])["entrada"] + self.client.max_tokens_saida
                verificador += (len(PROMPT_VERIFICADOR) + len(cand.evidencia_bruta())) // 4 + 100
        n = len(plano["candidate_ids"])
        planner = 0
        if self.use_planner:
            planner = (len(PLANNER_DETECTORES_PROMPT) + len(Repository.compact_tree(estado["files"], TREE_CHARS_DETECTORES))
                       + len(format_hints(estado["hints"])) + len(format_candidates(estado["candidates"]))) // 4 + 400
        estimativas = {
            "planner": planner,
            "analyzer": analyzer,
            "verificador": verificador if self.verificador else 0,
            "writer": (len(WRITER_NARRATIVA_PROMPT) // 4 + 70 * n + 700) if n else 0,
            "reviewer": (len(REVIEWER_DETECTORES_PROMPT) // 4 + 70 * n + 400 + 500) if n else 0,
        }
        estimativas["total"] = sum(estimativas.values())
        return {"candidatos": candidatos, "plano": plano, "tokens_estimados": estimativas, "escopo": self._escopo()}

    # ==== [Chamadas de LLM do pipeline] ====
    # Todas passam pelo mesmo caminho: limite global, limitador de tokens/min, e o consumo vai para o
    # mesmo contador do motor (self.client), de modo que o relatório mostra tokens por nó e no total.

    def _chamar(self, no: str, chamada, chars_entrada: int, saida_estimada: int):
        if self.client.limite_atingido:
            raise LimiteDeTokensAtingido()
        reserva = LIMITADOR.reservar(self.model_names[no], chars_entrada // 3 + saida_estimada)
        resultado, usage = chamada()
        LIMITADOR.ajustar(reserva, usage["input"] + usage["output"])
        self.client.registrar_uso(no, usage["input"], usage["output"])
        return resultado, usage

    # Saída estruturada com cache em disco: repetir a mesma pergunta não gasta token nenhum
    def _structured(self, no: str, schema, messages: list, saida_estimada: int):
        modelo, chave = self.model_names[no], f"{schema.__name__}\n{_texto(messages)}"
        guardado = self.client.cache_obter(no, modelo, f"{PROMPT_VERSION}-{no}", chave)
        if guardado is not None:
            return schema.model_validate(guardado), []
        resultado, usage = self._chamar(no, lambda: llm.invoke_structured(self.models[no], schema, messages, no),
                                        _chars(messages), saida_estimada)
        self.client.cache_gravar(modelo, f"{PROMPT_VERSION}-{no}", chave, resultado.model_dump())
        return resultado, [usage]

    def _text(self, no: str, messages: list, saida_estimada: int):
        modelo, chave = self.model_names[no], _texto(messages)
        guardado = self.client.cache_obter(no, modelo, f"{PROMPT_VERSION}-{no}", chave)
        if guardado is not None:
            return guardado["texto"], []
        texto, usage = self._chamar(no, lambda: llm.invoke_text(self.models[no], messages, no), _chars(messages), saida_estimada)
        self.client.cache_gravar(modelo, f"{PROMPT_VERSION}-{no}", chave, {"texto": texto})
        return texto, [usage]

    @staticmethod
    def _repassar_erro_de_chave(erro: Exception):
        """Chave inválida não é motivo para cair no plano B em silêncio: avisa o usuário."""
        if type(erro).__name__ in ("AuthenticationError", "PermissionDeniedError"):
            raise ErroLLM("A Groq recusou a chave de API (GROQ_API_KEY inválida ou sem permissão).")
        if type(erro).__name__ == "APIConnectionError":
            raise ErroLLM(MENSAGEM_SEM_CONEXAO)


# ==== [Formatação das entradas dos prompts] ====
# Texto compacto: bem menos tokens que JSON indentado.

def _texto(messages: list) -> str:
    return "\n".join(f"{type(m).__name__}:{m.content}" for m in messages)


def _chars(messages: list) -> int:
    return sum(len(m.content) for m in messages)


# Só as fichas com pattern vão completas; as demais viram uma lista de caminhos
def format_cards(cards: list[dict]) -> str:
    lines, without = [], []
    for c in cards:
        if not c["patterns"]:
            without.append(c["path"])
            continue
        patterns = "; ".join(f"{p['name']}/{p['role']}({p['confidence']}: {p['evidence']})" for p in c["patterns"])
        line = f"[{c['path']}] {c['purpose']} | comp: {', '.join(c['components'])} | patterns: {patterns}"
        if c.get("imports"):
            line += f" | imports: {', '.join(c['imports'])}"
        lines.append(line)
    if without:
        lines.append(f"Analisados sem nenhum dos patterns: {', '.join(without)}")
    return "\n".join(lines)


def format_hints(hints: dict[str, list[str]]) -> str:
    text = "\n".join(f"{p}: {', '.join(names)}" for p, names in hints.items())
    return truncate(text, HINTS_CHARS) if text else "(nenhum)"


# candidatos do pré-filtro estático, um por linha: `padrão | id | tipos | pontos` (os já decididos sem LLM não entram)
def format_candidates(candidates: dict[str, list[dict]]) -> str:
    lines = [f"{PADROES[nome]} | {c['id']} | {', '.join(c['tipos'][:4])} | {c['pontuacao']:g}"
             for nome, lista in candidates.items() for c in lista if not c["pre"]]
    return truncate("\n".join(lines), CANDIDATES_CHARS) if lines else "(nenhum)"
