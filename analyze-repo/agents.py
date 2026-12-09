import os
import re
from collections import Counter, defaultdict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send

import llm
import uml
from patterns import PatternSpec
from prompts import build_prompts
from repository import Repository, folder, truncate
from state import AnalyzerInput, BatchAnalysis, DocState, Plan, Review, Verification

# A Groq gratuita aceita ~8000 tokens/min por modelo; pedido maior falha com 413
TREE_CHARS = 5000        
HINTS_CHARS = 3500        
NOT_ANALYZED_CHARS = 2000  
FILE_CHARS = 5000         
BATCH_CHARS = 9000        
BATCH_FILES = 6           

MAX_FILES = 30             
MAX_REVISIONS = 2          

CODE_PATH = re.compile(r"[\w./-]+\.(?:java|py|ts|tsx|js|jsx)\b")

# scanner -> planner -> analyzer (lotes em paralelo) -> verifier -> writer -> reviewer -> diagrammer;
# o reviewer pode voltar ao analyzer (mais arquivos) ou ao writer (reescrita)
class DocAgents:

    # patterns: os escolhidos para esta análise
    def __init__(self, repository: Repository, models: dict, patterns: list[PatternSpec]):
        self.repo = repository
        self.models = models
        self.names = [p.name for p in patterns]
        self.prompts = build_prompts(patterns, MAX_FILES)

    # ==== [1. Scanner] ====
    # Sem LLM: lista os arquivos e marca candidatos a pattern
    def scanner(self, state: DocState) -> dict:
        files = self.repo.scan()
        if not files:
            raise ValueError(f"Nenhum arquivo de código encontrado em {os.path.abspath(self.repo.root_dir)}")
        hints = self.repo.pattern_hints(files, self.names)
        print(f"[scanner] {len(files)} arquivos relevantes, {len(hints)} candidatos a pattern")
        return {"files": files, "hints": hints}

    # ==== [2. Planner] ====
    # Escolhe os arquivos a ler
    def planner(self, state: DocState) -> dict:
        files = state["files"]
        plan, usage = llm.invoke_structured(self.models["planner"], Plan, [
            SystemMessage(self.prompts["planner"]),
            HumanMessage(f"Árvore:\n{Repository.compact_tree(files, TREE_CHARS)}\n\n"
                         f"Candidatos:\n{format_hints(state['hints'])}"),
        ], "planner")

        # descarta caminhos inventados
        selected = list(dict.fromkeys(p for p in plan.files if p in files))[:MAX_FILES]
        print(f"[planner] {plan.project_hint}\n[planner] {len(selected)} arquivos selecionados")
        return {"project_hint": plan.project_hint, "selected": selected, "usage": [usage]}

    # um analyzer por lote; sem arquivos, direto ao writer
    def dispatch_selected(self, state: DocState):
        return self._send_batches(state["selected"], state) or "writer"

    # ==== [3. Analyzer] ====
    # Uma ficha por arquivo do lote
    def analyzer(self, state: AnalyzerInput) -> dict:
        batch = state["batch"]
        body = "\n\n".join(f"=== {p} ===\n{self.repo.read_file(p, FILE_CHARS)}" for p in batch)
        try:
            result, usage = llm.invoke_structured(self.models["analyzer"], BatchAnalysis, [
                SystemMessage(self.prompts["analyzer"]),
                HumanMessage(f"Contexto: {state['project_hint']}\n\n{body}"),
            ], "analyzer")
        except llm.InvalidOutput as e:
            print(f"[analyzer] lote ignorado {batch}: {e}")
            return {"cards": []}

        cards = [c.model_dump() for c in result.cards if c.path in batch]
        for c in cards:   # o schema aceita o catálogo inteiro: fica só o que foi escolhido
            c["patterns"] = [p for p in c["patterns"] if p["name"] in self.names]
        print(f"[analyzer] lote de {len(batch)} arquivos, {len(cards)} fichas")
        return {"cards": cards, "usage": [usage]}

    # ==== [4. Verifier] ====
    # O analyzer (modelo rápido) vê pattern onde não há: o modelo forte relê o código e confirma, rebaixa ou
    # descarta cada citação das fichas novas.
    def verifier(self, state: DocState) -> dict:
        pending = [c for c in state["cards"] if not c.get("verified")]
        verdicts, usages = {}, []
        for name in self.names:
            claimed = [c["path"] for c in pending if any(p["name"] == name for p in c["patterns"])]
            # suspeitos: apontados pela regex ou parentes por herança de quem cita o pattern (ex.: Beverage)
            members = [c["path"] for c in state["cards"] if any(p["name"] == name for p in c["patterns"])]
            relatives = set(self._relatives(members, state["files"]))
            suspects = [c["path"] for c in pending if c["path"] not in claimed
                        and (name in state["hints"].get(c["path"], []) or c["path"] in relatives)]
            # por pasta, para cada lote cobrir poucas instâncias
            for batch in self._batches(sorted(claimed + suspects, key=folder), state["files"]):
                body = "\n\n".join(f"=== {p} ===\n{self.repo.read_file(p, FILE_CHARS)}" for p in batch)
                batch_suspects = ", ".join(p for p in batch if p in suspects) or "(nenhum)"
                context = format_claims(state["cards"], name, {folder(p) for p in batch})
                try:
                    result, usage = llm.invoke_structured(self.models["verifier"], Verification, [
                        SystemMessage(self.prompts["verifier"]),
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
    # Escreve o relatório, ou reescreve com o feedback do reviewer
    def writer(self, state: DocState) -> dict:
        cards = state["cards"]
        parts = [f"Projeto: {state.get('project_hint', '')}"]
        if not state.get("feedback"):
            parts.append(f"Fichas:\n{format_cards(cards)}")
        else:
            # na reescrita vão só a versão anterior, o feedback e as fichas novas: todas estouraria o limite
            parts.append(f"Versão anterior:\n{state['draft']}")
            parts.append(f"Feedback do revisor:\n{state['feedback']}")
            new_cards = cards[state.get("written_cards", 0):]
            if new_cards:
                parts.append(f"Fichas novas (incorpore-as):\n{format_cards(new_cards)}")
            parts.append("Reescreva corrigindo os pontos do feedback e mantendo o restante.")

        draft, usage = llm.invoke_text(self.models["writer"], [
            SystemMessage(self.prompts["writer"]),
            HumanMessage("\n\n".join(parts)),
        ], "writer")
        print(f"[writer] documentação gerada ({len(draft)} caracteres)")
        return {"draft": draft, "written_cards": len(cards), "usage": [usage]}

    # ==== [6. Reviewer] ====
    # O LLM sugere correções e arquivos; quem aprova é o check_paths, sem LLM (o LLM chegou a reprovar
    # relatório correto por um pattern que o projeto não tem).
    def reviewer(self, state: DocState) -> dict:
        analyzed = {c["path"] for c in state["cards"]}
        not_analyzed = {p: s for p, s in state["files"].items() if p not in analyzed}
        candidates = {p: h for p, h in state["hints"].items() if p not in analyzed}
        review, usage = llm.invoke_structured(self.models["reviewer"], Review, [
            SystemMessage(self.prompts["reviewer"]),
            HumanMessage(f"Fichas:\n{format_cards(state['cards'])}\n\n"
                         f"Candidatos não analisados:\n{format_hints(candidates)}\n\n"
                         f"Outros não analisados:\n{Repository.compact_tree(not_analyzed, NOT_ANALYZED_CHARS)}\n\n"
                         f"Documentação:\n{state['draft']}"),
        ], "reviewer")

        problems = check_paths(state["draft"], state["cards"], state["files"], self.names)
        approved = not problems
        feedback = "\n".join(f"- {item}" for item in review.feedback + problems)
        # papéis que faltam nas instâncias achadas (Leaf, ConcreteDecorator) vêm antes dos pedidos do LLM
        members = [c["path"] for c in state["cards"] if c["patterns"]]
        incomplete = self._relatives(members, state["files"], max_subtypes=2)
        missing = without_copies(incomplete + review.missing_files, not_analyzed, analyzed)
        revision = state.get("revision", 0) + 1
        print(f"\n========================\n[reviewer] revisão {revision}\n - Aprovado: {approved}"
              f"\n - Feedback:\n{feedback}\n - Arquivos pedidos: {missing}\n========================\n")
        return {"approved": approved, "feedback": feedback, "missing": missing,
                "revision": revision, "usage": [usage]}

    # Pedir arquivos não depende de aprovação: aprovar diz que o texto é fiel, os arquivos ampliam a amostra.
    def route_after_review(self, state: DocState):
        if state["revision"] >= MAX_REVISIONS:
            if not state["approved"]:
                print("[reviewer] limite de revisões atingido, encerrando com a última versão")
            return "diagrammer"
        if state.get("missing"):
            return self._send_batches(state["missing"], state)
        return "diagrammer" if state["approved"] else "writer"

    # ==== [7. Diagrammer] ====
    # Sem LLM: um diagrama de classes por instância de pattern
    def diagrammer(self, state: DocState) -> dict:
        diagrams = uml.build(state["cards"], state["files"], self.repo)
        print(f"[diagrammer] {diagrams.count('```mermaid')} diagramas UML")
        return {"diagrams": diagrams}

    # Supertipos e subtipos diretos, na mesma pasta, das classes dadas: os papéis que completam uma instância
    # (CondimentDecorator -> Beverage, Mocha). max_subtypes conta os já analisados.
    def _relatives(self, paths: list[str], files: dict[str, int], max_subtypes: int | None = None) -> list[str]:
        outlines = {}   # caminho -> esboço
        folders = {folder(p) for p in paths}
        for p in files:
            if folder(p) in folders and os.path.splitext(p)[1] in uml.LANGUAGES:
                info = uml.outline(self.repo.read_file(p, max_chars=10**6), p)
                if info:
                    outlines[p] = info

        found = []
        for path in paths:
            info = outlines.get(path)
            if info is None:
                continue
            siblings = {p: o for p, o in outlines.items() if folder(p) == folder(path)}
            parents = {t for t, _ in info["parents"]}
            found += [p for p, o in siblings.items() if o["name"] in parents]
            subtypes = [p for p, o in siblings.items() if info["name"] in {t for t, _ in o["parents"]}]
            found += subtypes[:max_subtypes]
        return [p for p in dict.fromkeys(found) if p not in paths]

    # map-reduce: um Send por lote
    def _send_batches(self, paths: list[str], state: DocState) -> list[Send]:
        hint = state.get("project_hint", "")
        return [Send("analyzer", {"batch": b, "project_hint": hint}) for b in self._batches(paths, state["files"])]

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
# O veredito substitui a citação do analyzer (ou cria a de um suspeito). Sem veredito, fica "possivel";
# descartada, vira nota em "rejected".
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
        elif claims[name]:   # suspeito rejeitado não vira nota
            lookalike = f" (lembra {v.lookalike})" if v.lookalike != "nenhum" else ""
            rejected.append(f"{name}{lookalike}: {v.analysis}")
    # sem papel = só usa o pattern (ex.: main de demonstração)
    kept = [p for p in kept if p["role"].strip()]
    return {**card, "patterns": kept, "rejected": rejected, "verified": True}


# Sem cópias: projetos de exemplo repetem a mesma classe em várias pastas.
def without_copies(requested: list[str], not_analyzed: dict, analyzed: set[str], limit: int = 8) -> list[str]:
    seen = {os.path.basename(p) for p in analyzed}
    missing = []
    for path in requested:
        name = os.path.basename(path)
        if path in not_analyzed and name not in seen:
            seen.add(name)
            missing.append(path)
    return missing[:limit]


# Problemas no relatório: caminho inexistente, ou linha de tabela na seção de um pattern sem citação desse
# pattern na ficha do arquivo (cada citação vale uma linha). Fora das tabelas só confere caminhos com "/".
def check_paths(draft: str, cards: list[dict], files: dict[str, int], names: list[str]) -> list[str]:
    claims = {c["path"]: Counter(p["name"] for p in c["patterns"]) for c in cards}
    used = Counter()   # (pattern, arquivo) -> linhas
    problems, section, in_table = [], None, False
    for line in draft.splitlines():
        if line.startswith("## "):
            section = line[3:].strip() if line[3:].strip() in names else None
        is_row = line.lstrip().startswith("|")
        header, in_table = is_row and not in_table, is_row   # 1ª linha da tabela = cabeçalho
        cited = None
        for path in CODE_PATH.findall(line):
            if not is_row and "/" not in path:
                continue
            matches = [f for f in files if f == path or f.endswith("/" + path)]
            if not matches:
                problems.append(f"o arquivo {path} não existe no projeto: use o caminho exato da ficha")
            cited = cited or next((m for m in matches if claims.get(m, {}).get(section)), None)
        if is_row and section and not header and not set(line.strip()) <= set("|:- "):
            used[(section, cited)] += 1
            if cited is None or used[(section, cited)] > claims[cited][section]:
                problems.append(f"linha da tabela de {section} sem ficha que cite {section} (uma linha por citação, "
                                f"classes só mencionadas não entram): remova {line.strip()[:90]}")
    return list(dict.fromkeys(problems))


# ==== [Formatação das entradas dos prompts] ====
# Texto compacto: bem menos tokens que JSON.

# só fichas com pattern vão completas; as outras viram uma lista de caminhos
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
        lines.append(line)
    if without:
        lines.append(f"Analisados sem nenhum dos patterns: {', '.join(without)}")
    return "\n".join(lines)


def format_pattern(p: dict) -> str:
    return f"{p['name']}/{p['role']}({p['confidence']}: {p['evidence']})"


# citações do pattern nas mesmas pastas: os outros papéis da instância
def format_claims(cards: list[dict], name: str, folders: set[str]) -> str:
    text = "\n".join(f"[{c['path']}] {format_pattern(p)}" for c in cards if folder(c["path"]) in folders
                     for p in c["patterns"] if p["name"] == name)
    return truncate(text, HINTS_CHARS) if text else "(nenhuma)"


# agrupados por pasta: com o caminho completo em cada linha, o truncate cortava pastas inteiras
def format_hints(hints: dict[str, list[str]]) -> str:
    groups = defaultdict(lambda: defaultdict(list))   # pasta -> pattern -> arquivos
    for path, names in hints.items():
        for name in names:
            groups[folder(path)][name].append(path.rpartition("/")[2])
    text = "\n".join(f"{d}/: " + "; ".join(f"{name}: {' '.join(fs)}" for name, fs in by_name.items())
                     for d, by_name in groups.items())
    return truncate(text, HINTS_CHARS) if text else "(nenhum)"
