import os
import re
from collections import defaultdict

# Acesso ao repositório analisado. Nada aqui chama o LLM: é tudo determinístico e de graça.

# ==== [Filtros do scanner] ====
IGNORE_DIRS = {".git", "node_modules", "__pycache__", "target", "dist", "build",
               ".venv", "venv", ".idea", ".vscode", "coverage", ".next", ".doc_cache",
               "test", "tests", "__tests__", "e2e", "migrations"}
CODE_EXTENSIONS = (".java", ".py", ".js", ".ts", ".tsx", ".jsx", ".xml", ".yml", ".yaml",
                   ".json", ".md", ".prisma", ".sql", ".gradle", ".toml", ".cfg")
IGNORE_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock"}
# testes não revelam a arquitetura e chegam a ser metade do repositório: cortá-los aqui economiza tokens
TEST_FILE = re.compile(r"\.(spec|test)\.\w+$|^test_.*\.py$|_test\.py$")

# ==== [Compactação do código] ====
LINE_COMMENT = {".py": "#", ".yml": "#", ".yaml": "#", ".toml": "#", ".cfg": "#",
                ".java": "//", ".js": "//", ".ts": "//", ".tsx": "//", ".jsx": "//",
                ".gradle": "//", ".prisma": "//", ".sql": "--"}
BLOCK_COMMENT_EXT = {".java", ".js", ".ts", ".tsx", ".jsx", ".gradle", ".sql"}

IMPORT_PATTERNS = [
    re.compile(r"""^\s*import\s+.*?from\s+['"]([^'"]+)['"]"""),   # TS/JS: import x from 'y'
    re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)"""),          # JS: require('y')
    re.compile(r"""^\s*from\s+([\w.]+)\s+import\s"""),              # Python: from a.b import c
    re.compile(r"""^\s*import\s+([\w.]+)\s*;?\s*$"""),              # Python/Java: import a.b
]

# ==== [Heurística de patterns] ====
# Sinais estruturais dos patterns procurados, achados por regex. Geram falso positivo de propósito:
# só apontam candidatos para o planner, quem confirma é o analyzer lendo o código.
PATTERN_SIGNALS = {
    "State": re.compile(r"\b(?:class|interface|enum)\s+\w*State\b|\bsetState\s*\(|\bthis\.state\s*=|"
                        r"\bstate\s*=\s*new\b"),
    "Chain of Responsibility": re.compile(r"\b(?:next|successor|nextHandler)\s*[.;=)]|\bsetNext\s*\(|"
                                          r"\b(?:class|interface)\s+\w*(?:Handler|Chain|Filter|Interceptor|Middleware)\b"),
    "Facade": re.compile(r"\b(?:class|interface)\s+\w*Facade\b"),
    "Composite": re.compile(r"\b(?:class|interface)\s+\w*(?:Composite|Component)\b|\bgetChild(?:ren)?\s*\(|"
                            r"\b(?:add|remove)Child\s*\("),
    "Observer": re.compile(r"\b(?:add|remove|register|attach|detach|subscribe)\w*(?:Observer|Listener)\s*\(|"
                           r"\bnotify(?:All)?Observers?\s*\(|\bextends\s+Observable\b|"
                           r"\b(?:class|interface)\s+\w*(?:Observer|Listener|Subject)\b"),
    "Decorator": re.compile(r"\b(?:class|interface)\s+\w*(?:Decorator|Wrapper)\b|"
                            r"\bextends\s+Filter(?:Input|Output)Stream\b"),
}
FACADE_MIN_PACKAGES = 5    # classe que coordena muitos pacotes diferentes também é candidata a Facade
# supertipos declarados (Java/TS: extends/implements; Python: class X(Base):), sem os genéricos
SUPERTYPES = re.compile(r"\b(?:extends|implements)\s+([\w\s,.]+?)\s*(?:<|\{|$)|^class\s+\w+\s*\(([^)]*)\)\s*:", re.M)
HINT_EXTENSIONS = {".py", ".java", ".js", ".ts", ".tsx", ".jsx", ".gradle", ".prisma"}   # só código


class Repository:

    def __init__(self, root_dir: str):
        self.root_dir = root_dir

    # caminho relativo -> tamanho de todos os arquivos relevantes
    def scan(self) -> dict[str, int]:
        files = {}
        for dirpath, dirnames, filenames in os.walk(self.root_dir):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")]
            for fname in filenames:
                if (fname in IGNORE_FILES or not fname.endswith(CODE_EXTENSIONS)
                        or ".min." in fname or TEST_FILE.search(fname)):
                    continue
                full = os.path.join(dirpath, fname)
                rel = os.path.relpath(full, self.root_dir).replace(os.sep, "/")
                files[rel] = os.path.getsize(full)
        return dict(sorted(files.items()))

    # lê o arquivo já compactado: sem comentários, sem linhas em branco e truncado
    def read_file(self, path: str, max_chars: int = 6000) -> str:
        full_path = os.path.join(self.root_dir, path)
        if not os.path.exists(full_path):
            return ""
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        return truncate(strip_noise(content, os.path.splitext(path)[1]), max_chars)

    # caminho -> patterns cujos sinais aparecem no arquivo
    def pattern_hints(self, files: dict[str, int]) -> dict[str, list[str]]:
        hints = {}
        for path in files:
            if os.path.splitext(path)[1] not in HINT_EXTENSIONS:
                continue
            content = self.read_file(path, max_chars=10**6)
            found = [name for name, regex in PATTERN_SIGNALS.items() if regex.search(content)]
            if "Facade" not in found and len(_packages(self.extract_imports(content, limit=100))) >= FACADE_MIN_PACKAGES:
                found.append("Facade")
            found += [name for name in sorted(_wraps_own_type(content)) if name not in found]
            if found:
                hints[path] = found
        return hints

    # imports extraídos por regex: o LLM não precisa gastar tokens de saída com isso
    @staticmethod
    def extract_imports(content: str, limit: int = 15) -> list[str]:
        found = []
        for line in content.splitlines():
            for pattern in IMPORT_PATTERNS:
                match = pattern.search(line)
                if match and match.group(1) not in found:
                    found.append(match.group(1))
                    break
        return found[:limit]

    # árvore compacta: agrupa por diretório para não repetir o prefixo em cada linha.
    # Se passar de max_chars, mostra menos arquivos por pasta ("+N") em vez de cortar pastas inteiras.
    @staticmethod
    def compact_tree(files: dict[str, int], max_chars: int) -> str:
        by_dir = defaultdict(list)
        for path, size in files.items():
            folder, _, name = path.rpartition("/")
            by_dir[folder or "."].append(f"{name}({_kb(size)})")

        for per_dir in (None, 10, 6, 3, 1):
            lines = []
            for d, names in by_dir.items():
                shown = names[:per_dir] if per_dir else names
                extra = f" +{len(names) - len(shown)}" if len(shown) < len(names) else ""
                lines.append(f"{d}/: {' '.join(shown)}{extra}")
            tree = "\n".join(lines)
            if len(tree) <= max_chars:
                return tree
        return truncate(tree, max_chars)


# ==== [Funções auxiliares] ====

def strip_noise(content: str, ext: str) -> str:
    marker = LINE_COMMENT.get(ext)
    lines, in_block = [], False
    for line in content.splitlines():
        stripped = line.strip()
        if ext in BLOCK_COMMENT_EXT:
            if in_block:
                in_block = "*/" not in stripped
                continue
            if stripped.startswith("/*"):
                in_block = "*/" not in stripped
                continue
        if not stripped or (marker and stripped.startswith(marker) and not stripped.startswith("#!")):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines)


# mantém o começo (imports, assinaturas) e o fim do arquivo, cortando o meio
def truncate(content: str, max_chars: int) -> str:
    if len(content) <= max_chars:
        return content
    head, tail = int(max_chars * 0.7), int(max_chars * 0.3)
    omitted = len(content) - head - tail
    return f"{content[:head]}\n[... {omitted} caracteres omitidos ...]\n{content[-tail:]}"


# pacotes distintos de uma lista de imports, ignorando a biblioteca padrão do Java
def _packages(imports: list[str]) -> set[str]:
    packages = set()
    for imp in imports:
        if imp.startswith(("java.", "javax.")):
            continue
        sep = "/" if "/" in imp else "."
        packages.add(imp.rpartition(sep)[0] or imp)
    return packages


# Classe que guarda o próprio supertipo: uma coleção dele sugere Composite, uma referência única sugere Decorator
# (ex.: Menu extends MenuComponent com ArrayList<MenuComponent>; CondimentDecorator extends Beverage com Beverage beverage)
def _wraps_own_type(content: str) -> set[str]:
    found = set()
    for groups in SUPERTYPES.findall(content):
        for base in re.findall(r"\b[A-Z]\w*", " ".join(groups)):
            b = re.escape(base)
            # o Composite também recebe o supertipo como parâmetro (add(Component c)): coleção tem precedência
            if re.search(rf"<\s*{b}\s*>|\b{b}\s*\[\]|\[\s*{b}\s*\]", content):
                found.add("Composite")
            elif re.search(rf"\(\s*(?:final\s+)?{b}\s+\w+\s*\)|^\s*(?:(?:private|protected|public|final|readonly)\s+)*"
                           rf"(?:{b}\s+\w+|\w+\s*:\s*{b})\s*;", content, re.M):
                found.add("Decorator")
    return found


# pasta de um caminho relativo: cada pasta é tratada como uma instância separada de um pattern
def folder(path: str) -> str:
    return path.rpartition("/")[0] or "."


def _kb(size: int) -> str:
    return f"{size / 1024:.1f}k" if size >= 1024 else f"{size}b"
