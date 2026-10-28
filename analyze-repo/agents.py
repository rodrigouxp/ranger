import os
import re
from collections import defaultdict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send

import llm
import uml
from cache import CardCache
from prompts import (ANALYZER_PROMPT, PLANNER_PROMPT, PROMPT_VERSION, REVIEWER_PROMPT, VERIFIER_PROMPT,
                     WRITER_PROMPT)
from repository import Repository, folder, truncate
from state import PATTERN_NAMES, AnalyzerInput, BatchAnalysis, DocState, Plan, Review, Verification

# ==== [Orçamento por chamada] ====
# No plano gratuito da Groq cada modelo aceita ~8000 tokens/min somando entrada e saída (com o
# raciocínio do gpt-oss). Um pedido maior que isso falha com 413 e repetir não adianta, então toda
# entrada variável é limitada aqui. Medido em caracteres: código e caminhos dão ~2 a 3 caracteres por token.
TREE_CHARS = 5000          # árvore enviada ao planner
HINTS_CHARS = 2000         # candidatos da heurística enviados ao planner e ao reviewer; fichas de contexto do verifier
NOT_ANALYZED_CHARS = 2000  # árvore de não analisados enviada ao reviewer
FILE_CHARS = 5000          # cada arquivo lido pelo analyzer
BATCH_CHARS = 9000         # soma dos arquivos num lote do analyzer ou do verifier
BATCH_FILES = 6            # arquivos por lote: saídas longas fazem o modelo quebrar o JSON

# caminhos de código citados no relatório, para a conferência do reviewer
CODE_PATH = re.compile(r"[\w./-]+\.(?:java|py|ts|tsx|js|jsx)\b")


# Fluxo: scanner -> planner -> analyzer (lotes em paralelo) -> verifier -> writer -> reviewer -> diagrammer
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

    # ==== [4. Verifier] ====
    # O analyzer vê cada arquivo com o modelo rápido e tende a ver patterns onde não há. Aqui o modelo forte relê
    # o código das fichas novas que citam um pattern e confirma, rebaixa ou descarta cada citação.
    def verifier(self, state: DocState) -> dict:
        pending = [c for c in state["cards"] if not c.get("verified")]
        verdicts, usages = {}, []
        for name in PATTERN_NAMES:
            claimed = [c["path"] for c in pending if any(p["name"] == name for p in c["patterns"])]
            # o analyzer também deixa passar patterns: confere os arquivos que a heurística apontou e ele não citou
            suspects = [c["path"] for c in pending
                        if c["path"] not in claimed and name in state["hints"].get(c["path"], [])]
            # ordena por pasta para cada lote cobrir poucas instâncias
            for batch in self._batches(sorted(claimed + suspects, key=folder), state["files"]):
                body = "\n\n".join(f"=== {p} ===\n{self.repo.read_file(p, FILE_CHARS)}" for p in batch)
                batch_suspects = ", ".join(p for p in batch if p in suspects) or "(nenhum)"
                # só fichas das mesmas pastas: uma cópia da classe em outra pasta não completa esta instância
                context = format_claims(state["cards"], name, {folder(p) for p in batch})
                try:
                    result, usage = llm.invoke_structured(self.models["verifier"], Verification, [
                        SystemMessage(VERIFIER_PROMPT),
                        HumanMessage(f"Pattern: {name}\n\nFichas que citam o pattern:\n{context}\n\n"
                                     f"Suspeitos: {batch_suspects}\n\nCódigo:\n{body}"),
                    ], "verifier")
                except llm.InvalidOutput as e:
                    print(f"[verifier] sem veredito para {batch}: {e}")
                    continue
                usages.append(usage)
                verdicts.update({(v.path, name): v for v in result.verdicts if v.path in batch})

        cards = [apply_verdicts(c, verdicts) for c in pending]
        print(f"[verifier] {len(verdicts)} citações verificadas, {sum(len(c['rejected']) for c in cards)} descartadas")
        return {"cards": cards, "usage": usages}

    # ==== [5. Writer] ====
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

    # ==== [6. Reviewer] ====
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

        # Conferência sem LLM: o reviewer pode deixar passar caminho inventado ou linha de tabela sem ficha
        problems = check_paths(state["draft"], state["cards"], state["files"])
        approved = review.approved and not problems
        feedback = "\n".join(f"- {item}" for item in review.feedback + problems)
        missing = without_copies(review.missing_files, not_analyzed, analyzed)
        revision = state.get("revision", 0) + 1
        print(f"\n========================\n[reviewer] revisão {revision}\n - Aprovado: {approved}"
              f"\n - Feedback:\n{feedback}\n - Arquivos pedidos: {missing}\n========================\n")
        return {"approved": approved, "feedback": feedback, "missing": missing,
                "revision": revision, "usage": [usage]}

    # Rota após o reviewer (loop de revisão do notebook). Pedir arquivos não depende de aprovação:
    # a aprovação diz se o texto é fiel às fichas, os arquivos pedidos ampliam a amostra.
    def route_after_review(self, state: DocState):
        if state["revision"] >= self.max_revisions:
            if not state["approved"]:
                print("[reviewer] limite de revisões atingido, encerrando com a última versão")
            return "diagrammer"
        if state.get("missing"):
            return self._send_batches(state["missing"], state)
        return "diagrammer" if state["approved"] else "writer"

    # ==== [7. Diagrammer] ====
    # Não usa LLM: um diagrama de classes por instância de pattern, montado a partir do código
    def diagrammer(self, state: DocState) -> dict:
        diagrams = uml.build(state["cards"], state["files"], self.repo)
        print(f"[diagrammer] {diagrams.count('```mermaid')} diagramas UML")
        return {"diagrams": diagrams}

    # Map-reduce: agrupa arquivos em lotes e cria um analyzer para cada lote (Send)
    def _send_batches(self, paths: list[str], state: DocState) -> list[Send]:
        hint = state.get("project_hint", "")
        return [Send("analyzer", {"batch": b, "project_hint": hint}) for b in self._batches(paths, state["files"])]

    # Lotes que cabem no orçamento de uma chamada
    @staticmethod
    def _batches(paths: list[str], files: dict[str, int]) -> list[list[str]]:
        batches, current, size = [], [], 0
        for path in paths:
            cost = min(files.get(path, 0), FILE_CHARS)
            if current and (size + cost > BATCH_CHARS or len(current) >= BATCH_FILES):
                batches.append(current)
                current, size = [], 0
            current.append(path)
            size += cost
        if current:
            batches.append(current)
        return batches


# ==== [Aplicação dos vereditos] ====
# Um veredito por pattern e arquivo: substitui as citações do analyzer (ou cria a de um suspeito).
# Citação sem veredito fica no máximo "possivel"; citação descartada vira nota em "rejected".
# Só recebe fichas ainda não verificadas, que vêm do analyzer sem "rejected".
def apply_verdicts(card: dict, verdicts: dict) -> dict:
    claims = defaultdict(list)   # pattern -> citações do analyzer
    for p in card["patterns"]:
        claims[p["name"]].append(p)
    suspects = [n for path, n in verdicts if path == card["path"] and n not in claims]

    kept, rejected = [], []
    for name in list(claims) + suspects:
        v = verdicts.get((card["path"], name))
        if v is None:
            kept += [{**p, "confidence": "possivel"} for p in claims[name]]
        elif v.verdict != "rejeitado":
            role = v.role or (claims[name][0]["role"] if claims[name] else "")
            kept.append({"evidence": v.analysis, "name": name, "role": role, "confidence": v.verdict})
        elif claims[name]:   # suspeito rejeitado não vira nota: o analyzer nunca o citou
            lookalike = f" (lembra {v.lookalike})" if v.lookalike != "nenhum" else ""
            rejected.append(f"{name}{lookalike}: {v.analysis}")
    return {**card, "patterns": kept, "rejected": rejected, "verified": True}


# Arquivos pedidos pelo reviewer, sem cópias: projetos de exemplo repetem a mesma classe em várias pastas
# (versões evoluídas), e analisar cada cópia só duplica linhas no relatório. Máximo de 5.
def without_copies(requested: list[str], not_analyzed: dict, analyzed: set[str]) -> list[str]:
    seen = {os.path.basename(p) for p in analyzed}
    missing = []
    for path in requested:
        name = os.path.basename(path)
        if path in not_analyzed and name not in seen:
            seen.add(name)
            missing.append(path)
    return missing[:5]


# Caminho que não existe no projeto, ou arquivo em linha de tabela cuja ficha não cita pattern nenhum.
# Aceita caminho abreviado desde que seja o final de um caminho real. Fora das tabelas só confere o que tem "/",
# para não confundir texto como "Node.js" com arquivo.
def check_paths(draft: str, cards: list[dict], files: dict[str, int]) -> list[str]:
    with_pattern = {c["path"] for c in cards if c["patterns"]}
    problems = []
    for line in draft.splitlines():
        in_table = line.lstrip().startswith("|")
        for path in CODE_PATH.findall(line):
            if not in_table and "/" not in path:
                continue
            matches = [f for f in files if f == path or f.endswith("/" + path)]
            if not matches:
                problems.append(f"o arquivo {path} não existe no projeto: use o caminho exato da ficha")
            elif in_table and not with_pattern.intersection(matches):
                problems.append(f"{path} está numa tabela, mas a ficha dele não cita nenhum pattern: remova a linha")
    return list(dict.fromkeys(problems))


# ==== [Formatação das entradas dos prompts] ====
# Texto compacto: bem menos tokens que JSON indentado.

# Só as fichas com pattern (ou com pattern descartado) vão completas; as demais viram uma lista de caminhos
def format_cards(cards: list[dict]) -> str:
    lines, without = [], []
    for c in cards:
        rejected = c.get("rejected", [])
        if not c["patterns"] and not rejected:
            without.append(c["path"])
            continue
        line = f"[{c['path']}] {c['purpose']} | comp: {', '.join(c['components'])}"
        if c["patterns"]:
            line += f" | patterns: {'; '.join(format_pattern(p) for p in c['patterns'])}"
        if rejected:
            line += f" | descartados: {'; '.join(rejected)}"
        if c.get("imports"):
            line += f" | imports: {', '.join(c['imports'])}"
        lines.append(line)
    if without:
        lines.append(f"Analisados sem nenhum dos patterns: {', '.join(without)}")
    return "\n".join(lines)


def format_pattern(p: dict) -> str:
    return f"{p['name']}/{p['role']}({p['confidence']}: {p['evidence']})"


# Citações de um pattern nas pastas dadas, para o verifier ver os outros papéis da mesma instância
def format_claims(cards: list[dict], name: str, folders: set[str]) -> str:
    text = "\n".join(f"[{c['path']}] {format_pattern(p)}" for c in cards if folder(c["path"]) in folders
                     for p in c["patterns"] if p["name"] == name)
    return truncate(text, HINTS_CHARS) if text else "(nenhuma)"


def format_hints(hints: dict[str, list[str]]) -> str:
    text = "\n".join(f"{p}: {', '.join(names)}" for p, names in hints.items())
    return truncate(text, HINTS_CHARS) if text else "(nenhum)"
