import os

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END
from langgraph.types import Send

import llm
from cache import CardCache
from prompts import ANALYZER_PROMPT, PLANNER_PROMPT, PROMPT_VERSION, REVIEWER_PROMPT, WRITER_PROMPT
from repository import Repository, truncate
from state import AnalyzerInput, BatchAnalysis, DocState, Plan, Review

# ==== [Orçamento por chamada] ====
# No plano gratuito da Groq cada modelo aceita ~8000 tokens/min somando entrada e saída (com o
# raciocínio do gpt-oss). Um pedido maior que isso falha com 413 e repetir não adianta, então toda
# entrada variável é limitada aqui. Medido em caracteres: código e caminhos dão ~2 a 3 caracteres por token.
TREE_CHARS = 5000          # árvore enviada ao planner
HINTS_CHARS = 2000         # candidatos da heurística enviados ao planner e ao reviewer
NOT_ANALYZED_CHARS = 2000  # árvore de não analisados enviada ao reviewer
FILE_CHARS = 5000          # cada arquivo lido pelo analyzer
BATCH_CHARS = 9000         # soma dos arquivos num lote do analyzer
BATCH_FILES = 6            # arquivos por lote: saídas longas fazem o modelo quebrar o JSON


# Fluxo: scanner -> planner -> analyzer (lotes em paralelo) -> writer -> reviewer
#        e o reviewer aprova, pede mais arquivos (volta ao analyzer) ou pede reescrita (volta ao writer)
class DocAgents:

    def __init__(self, repository: Repository, models: dict, max_files: int = 20,
                 max_revisions: int = 2, cache_dir: str = ".doc_cache"):
        self.repo = repository
        self.models = models
        self.max_files = max_files
        self.max_revisions = max_revisions
        self.cache = CardCache(cache_dir, PROMPT_VERSION)

    # ==== [1. Scanner] ====
    # Não usa LLM: lista os arquivos e marca candidatos a pattern por regex
    def scanner(self, state: DocState) -> dict:
        files = self.repo.scan()
        if not files:
            raise ValueError(f"Nenhum arquivo de código encontrado em {os.path.abspath(self.repo.root_dir)}")
        hints = self.repo.pattern_hints(files)
        print(f"[scanner] {len(files)} arquivos relevantes, {len(hints)} candidatos a pattern")
        return {"files": files, "hints": hints}

    # ==== [2. Planner] ====
    # Escolhe quais arquivos ler, a partir da árvore e dos candidatos
    def planner(self, state: DocState) -> dict:
        files = state["files"]
        plan, usage = llm.invoke_structured(self.models["planner"], Plan, [
            SystemMessage(PLANNER_PROMPT.format(max_files=self.max_files)),
            HumanMessage(f"Árvore:\n{Repository.compact_tree(files, TREE_CHARS)}\n\n"
                         f"Candidatos:\n{format_hints(state['hints'])}"),
        ], "planner")

        # o LLM pode alucinar caminhos: só aceita os que existem
        selected = list(dict.fromkeys(p for p in plan.files if p in files))[: self.max_files]
        print(f"[planner] {plan.project_hint}\n[planner] {len(selected)} arquivos selecionados")
        return {"project_hint": plan.project_hint, "selected": selected, "usage": [usage]}

    # Rota após o planner: um analyzer por lote (ou direto ao writer se nada foi selecionado)
    def dispatch_selected(self, state: DocState):
        return self._send_batches(state["selected"], state) or "writer"

    # ==== [3. Analyzer] ====
    # Gera uma ficha por arquivo do lote; arquivos que não mudaram vêm do cache
    def analyzer(self, state: AnalyzerInput) -> dict:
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

    # Saídas longas às vezes vêm com JSON quebrado: divide o lote ao meio e tenta de novo, até 1 arquivo
    def _analyze_with_split(self, contents: dict[str, str], hint: str) -> tuple[list, list]:
        body = "\n\n".join(f"=== {p} ===\n{c}" for p, c in contents.items())
        try:
            result, usage = llm.invoke_structured(self.models["analyzer"], BatchAnalysis, [
                SystemMessage(ANALYZER_PROMPT),
                HumanMessage(f"Contexto: {hint}\n\n{body}"),
            ], "analyzer")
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
    # Escreve o relatório a partir das fichas, ou reescreve aplicando o feedback do reviewer
    def writer(self, state: DocState) -> dict:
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

        draft, usage = llm.invoke_text(self.models["writer"], [
            SystemMessage(WRITER_PROMPT),
            HumanMessage("\n\n".join(parts)),
        ], "writer")
        print(f"[writer] documentação gerada ({len(draft)} caracteres)")
        return {"draft": draft, "written_cards": len(cards), "usage": [usage]}

    # ==== [5. Reviewer] ====
    # Confere o relatório contra as fichas e decide: aprovar, pedir arquivos ou pedir reescrita
    def reviewer(self, state: DocState) -> dict:
        analyzed = {c["path"] for c in state["cards"]}
        not_analyzed = {p: s for p, s in state["files"].items() if p not in analyzed}
        candidates = {p: h for p, h in state["hints"].items() if p not in analyzed}
        review, usage = llm.invoke_structured(self.models["reviewer"], Review, [
            SystemMessage(REVIEWER_PROMPT),
            HumanMessage(f"Fichas:\n{format_cards(state['cards'])}\n\n"
                         f"Candidatos não analisados:\n{format_hints(candidates)}\n\n"
                         f"Outros não analisados:\n{Repository.compact_tree(not_analyzed, NOT_ANALYZED_CHARS)}\n\n"
                         f"Documentação:\n{state['draft']}"),
        ], "reviewer")

        feedback = "\n".join(f"- {item}" for item in review.feedback)
        missing = [p for p in review.missing_files if p in not_analyzed][:5]
        revision = state.get("revision", 0) + 1
        print(f"\n========================\n[reviewer] revisão {revision}\n - Aprovado: {review.approved}"
              f"\n - Feedback:\n{feedback}\n - Arquivos pedidos: {missing}\n========================\n")
        return {"approved": review.approved, "feedback": feedback, "missing": missing,
                "revision": revision, "usage": [usage]}

    # Rota após o reviewer (loop de revisão do notebook)
    def route_after_review(self, state: DocState):
        if state["approved"]:
            return END
        if state["revision"] >= self.max_revisions:
            print("[reviewer] limite de revisões atingido, encerrando com a última versão")
            return END
        if state.get("missing"):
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


# ==== [Formatação das entradas dos prompts] ====
# Texto compacto: bem menos tokens que JSON indentado.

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
