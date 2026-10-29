import os
import re
from collections import defaultdict

from repository import folder

# Diagramas de classes (Mermaid) das instâncias de pattern. Não usa LLM: classes, herança e associações
# vêm do código por regex, então o diagrama só mostra o que existe; os papéis vêm das fichas já verificadas.

MAX_CLASSES = 15    # classes por diagrama
MAX_METHODS = 6     # métodos listados por classe que participa do pattern

# ==== [Extração por linguagem] ====
DECL = re.compile(r"(abstract\s+)?\b(class|interface|enum)\s+(\w+)(?:<[^>{]*>)?\s*"
                  r"(?:extends\s+([^{]*?))?\s*(?:implements\s+([^{]*?))?\s*\{")
PY_DECL = re.compile(r"^class\s+(\w+)\s*(?:\(([^)]*)\))?\s*:", re.M)

# referências a outros tipos: campos (Java/TS) e anotações ou construções (Python)
JAVA_FIELD = re.compile(r"^\s*(?:(?:private|protected|public|static|final|transient|volatile)\s+)*"
                        r"([A-Z][\w.]*(?:<[^;=()]*>)?(?:\[\])*)\s+\w+\s*(?:=[^;]*)?;", re.M)
TS_FIELD = re.compile(r"^\s*(?:(?:private|protected|public|readonly|static)\s+)*\w+\??\s*:\s*([A-Z][^;=]*?)\s*[;=]", re.M)
PY_REF = re.compile(r"(?::\s*|=\s*)([A-Z]\w*)")

JAVA_METHOD = re.compile(r"^\s*(public|protected)?\s*(?:(?:abstract|static|final|synchronized|default)\s+)*"
                         r"([\w<>\[\],.?]+)\s+(\w+)\s*\([^)]*\)\s*(?:throws[^{;]*)?[{;]", re.M)
TS_METHOD = re.compile(r"^\s*(?:(?:public|protected|async|static|abstract)\s+)*(\w+)\s*\([^)]*\)\s*(?::[^{;]+)?[{;]", re.M)
PY_METHOD = re.compile(r"^\s+def\s+([a-z]\w*)\s*\(", re.M)

# palavras que as regex de método capturam por engano (ex.: "if (x) {", "return foo();") e o construtor do TS
KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "new", "else", "throw", "super", "this", "function",
            "constructor"}
STEREOTYPES = {"interface": "interface", "enum": "enumeration"}
LANGUAGES = {".java": "java", ".ts": "ts", ".tsx": "ts", ".js": "ts", ".jsx": "ts", ".py": "py"}


# Esboço da classe principal do arquivo (a de mesmo nome do arquivo, ou a primeira)
def outline(content: str, path: str) -> dict | None:
    name, ext = os.path.splitext(os.path.basename(path))
    lang = LANGUAGES.get(ext)
    if lang is None:
        return None

    if lang == "py":
        decls = [(None, "class", n, bases, None) for n, bases in PY_DECL.findall(content)]
    else:
        decls = DECL.findall(content)
    if not decls:
        return None
    abstract, kind, cls, extends, implements = next((d for d in decls if d[2] == name), decls[0])

    parents = [(t, "extends") for t in _type_names(extends or "")]
    parents += [(t, "implements") for t in _type_names(implements or "")]
    many = set()   # tipos guardados em coleção (List<Observer>, Component[]): Composite e Observer dependem disso
    if lang == "java":
        fields = JAVA_FIELD.findall(content)
        refs = [t for f in fields for t in _type_names(f)]
        many = {t for f in fields for t in _collection_types(f)}
        methods = [m for vis, typ, m in JAVA_METHOD.findall(content)
                   if (vis or kind == "interface") and typ not in KEYWORDS]
    elif lang == "ts":
        fields = TS_FIELD.findall(content)
        refs = [t for f in fields for t in _type_names(f)]
        many = {t for f in fields for t in _collection_types(f)}
        methods = TS_METHOD.findall(content)
    else:
        refs = PY_REF.findall(content)
        methods = PY_METHOD.findall(content)

    methods = [m for m in dict.fromkeys(methods) if m != cls and m not in KEYWORDS]
    stereotype = STEREOTYPES.get(kind) or ("abstract" if abstract else "")
    return {"name": cls, "stereotype": stereotype, "parents": parents, "refs": refs, "many": many,
            "methods": methods}


def _type_names(text: str) -> list[str]:
    return re.findall(r"\b[A-Z]\w*", text)


# tipos de um campo que são elementos de coleção: os argumentos genéricos (ArrayList<X>) ou o tipo de um array (X[])
def _collection_types(field: str) -> list[str]:
    if "<" in field:
        return _type_names(field[field.index("<"):])
    return _type_names(field) if field.rstrip().endswith("[]") else []


# ==== [Montagem dos diagramas] ====
# Uma instância = um pattern numa pasta (ex.: State em state/gumballstate). Entram as classes das fichas e os
# tipos do projeto que elas herdam ou referenciam (ex.: a interface State, os subsistemas de uma Facade).
def build(cards: list[dict], files: dict[str, int], repo) -> str:
    index = defaultdict(list)   # nome da classe -> caminhos no projeto
    for path in files:
        name, ext = os.path.splitext(os.path.basename(path))
        if ext in LANGUAGES:
            index[name].append(path)

    instances = defaultdict(dict)   # (pattern, pasta) -> caminho -> papéis
    for c in cards:
        for p in c["patterns"]:
            role = p["role"] + ("?" if p["confidence"] == "possivel" else "")
            instances[(p["name"], folder(c["path"]))].setdefault(c["path"], []).append(role)

    # cópias da mesma classe em pastas diferentes geram o mesmo diagrama: agrupa as pastas num título só
    diagrams = defaultdict(list)   # (pattern, diagrama) -> pastas
    for (pattern, instance_folder), members in sorted(instances.items()):
        diagram = _render(members, instance_folder, index, repo)
        if diagram:
            diagrams[(pattern, diagram)].append(instance_folder)
    if not diagrams:
        return ""
    sections = [f"### {pattern}: {', '.join(f'`{f}`' for f in folders)}\n\n```mermaid\n{diagram}\n```"
                for (pattern, diagram), folders in diagrams.items()]
    return ("## Diagramas UML\n\nGerados a partir do código, sem LLM: classes e relações extraídas dos arquivos, "
            "papéis vindos das fichas verificadas (`?` = possível).\n\n" + "\n\n".join(sections))


def _render(members: dict[str, list[str]], instance_folder: str, index: dict, repo) -> str:
    def resolve(type_name: str) -> str | None:
        paths = index.get(type_name, [])
        same_folder = [p for p in paths if folder(p) == instance_folder]
        return same_folder[0] if same_folder else paths[0] if len(paths) == 1 else None

    classes = {}   # caminho -> esboço
    for path in members:
        info = outline(repo.read_file(path, max_chars=10**6), path)
        if info:
            classes[path] = info
    # tipos referenciados pelas classes do pattern (sem expandir os deles)
    for info in list(classes.values()):
        for type_name in [t for t, _ in info["parents"]] + info["refs"]:
            path = resolve(type_name)
            if path and path not in classes and len(classes) < MAX_CLASSES:
                ref = outline(repo.read_file(path, max_chars=10**6), path)
                if ref:
                    classes[path] = ref
    if not classes:
        return ""

    names = {info["name"] for info in classes.values()}
    lines, edges = ["classDiagram"], []
    for path, info in classes.items():
        name = info["name"]
        label = ", ".join(dict.fromkeys(members[path])) if path in members else info["stereotype"]
        body = [f"<<{_clean(label)}>>"] if label else []
        if path in members:
            body += [f"+{m}()" for m in info["methods"][:MAX_METHODS]]
        if body:
            lines += [f"  class {name} {{", *(f"    {b}" for b in body), "  }"]
        else:
            lines.append(f"  class {name}")

        # relações entre tipos só referenciados (ex.: subsistema -> subsistema) não ajudam a ler o pattern
        if path not in members:
            continue
        edges += [f"  {parent} {'<|..' if how == 'implements' else '<|--'} {name}"
                  for parent, how in info["parents"] if parent in names]
        edges += [f"  {name} o-- \"*\" {ref}" if ref in info["many"] else f"  {name} --> {ref}"
                  for ref in info["refs"] if ref in names and ref != name]
    return "\n".join(lines + list(dict.fromkeys(edges)))


def _clean(label: str) -> str:
    return re.sub(r"[^\w ,?]", " ", label).strip()
