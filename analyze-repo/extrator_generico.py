"""Extrator genérico de reserva (regex) para linguagens sem extrator próprio.

É aproximado de propósito: reconhece declarações de tipos, campos e assinaturas em linguagens com chaves
(TypeScript, JavaScript, C#, Kotlin...) e em Python (por indentação). Todo resultado sai marcado como
"confianca_baixa". Para uma linguagem nova com boa precisão, crie outra classe que herda de LanguageExtractor.
"""
import re

from class_index import CampoOutline, LanguageExtractor, MetodoOutline, TipoOutline

REGEX_TIPO = re.compile(r"\b(class|interface|enum|struct|trait|object|record)\s+([A-Za-z_]\w*)")
# Em Python o comentário é "#"; nas linguagens com chaves "#" pode ser campo privado (JS), por isso são dois padrões.
_TEXTOS = r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
REGEX_LIMPAR_CHAVES = re.compile(r"/\*.*?\*/|//[^\n]*|" + _TEXTOS, re.S)
REGEX_LIMPAR_PYTHON = re.compile(r"#[^\n]*|" + _TEXTOS, re.S)
PALAVRAS_DE_CONTROLE = {"if", "for", "while", "switch", "catch", "return", "else", "new", "throw", "function", "super", "this", "do", "try", "await", "sizeof", "typeof"}
MODIFICADORES = {
    "public", "private", "protected", "internal", "static", "final", "abstract", "readonly", "async", "override",
    "virtual", "sealed", "open", "const", "export", "default", "synchronized", "volatile", "suspend", "data",
    "fun", "function", "func", "def", "val", "var", "let", "get", "set", "declare", "partial", "extern",
}
REGEX_CADEIA = re.compile(r"([A-Za-z_]\w*)((?:\s*\.\s*\w+\s*(?:\((?:[^()]|\([^()]*\))*\))?)+)")
PALAVRAS_DE_LACO = re.compile(r"\b(for|while|foreach|forEach|each|map|filter)\b")
REGEX_FIM_DE_LACO = re.compile(r"\b(return|break)\b")
REGEX_ATRIBUICAO = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*(?:[-+*/|&^]|<<|>>)?=(?!=)")


def _limpar(texto: str, python: bool = False) -> str:
    """Remove comentários e conteúdo de textos, mantendo as quebras de linha (os números de linha continuam válidos)."""
    def trocar(m):
        s = m.group(0)
        if s.startswith(("/*", "//", "#")):
            return "\n" * s.count("\n")
        return s[0] + s[0] if s[0] in "\"'" else ""
    return (REGEX_LIMPAR_PYTHON if python else REGEX_LIMPAR_CHAVES).sub(trocar, texto)


def analisar_corpo(corpo: str, metodo: MetodoOutline, python: bool = False):
    """Preenche os fatos do corpo (chama, itera, escreve...) com regex. Aproximado, mas independente de linguagem."""
    corpo = re.sub(r"\b(?:this|self)\s*\.\s*", "", corpo)  # 'this.x.add()' vira 'x.add()'
    chama = []
    for raiz, resto in REGEX_CADEIA.findall(corpo):
        for nome in re.findall(r"\.\s*(\w+)\s*\(", resto):
            c = f"{raiz}.{nome}"
            if c not in chama:
                chama.append(c)
    primeiro_laco = PALAVRAS_DE_LACO.search(corpo)
    itera = []
    if primeiro_laco:
        depois = corpo[primeiro_laco.start():]
        itera = [r for r, _ in REGEX_CADEIA.findall(depois)]
        itera += re.findall(r"\bfor\b[^;{)\n]*?(?::|\bin\b|\bof\b)\s*([A-Za-z_]\w*)", corpo)
        metodo.sai_do_laco = bool(REGEX_FIM_DE_LACO.search(depois))
    metodo.chama = chama[:30]
    metodo.itera = list(dict.fromkeys(itera))[:30]
    metodo.escreve = list(dict.fromkeys(REGEX_ATRIBUICAO.findall(corpo)))[:30]
    metodo.tipos_usados = list(dict.fromkeys(re.findall(r"\b[A-Z][A-Za-z0-9_]*\b", corpo)))[:30]
    if python:
        metodo.num_instrucoes = len([l for l in corpo.splitlines() if l.strip()])
    else:
        metodo.num_instrucoes = corpo.count(";")


class GenericExtractor(LanguageExtractor):
    nome = "generico"
    extensoes = ()          # vazio: é escolhido quando nenhum outro extrator reconhece a extensão
    versao = "1"
    confianca = "confianca_baixa"

    def extrair(self, texto: str, caminho: str = "") -> list:
        if caminho.endswith(".py"):
            return self._extrair_python(texto)
        return self._extrair_chaves(_limpar(texto))

    # ---------- linguagens com chaves ----------

    def _extrair_chaves(self, texto: str) -> list:
        tipos = []
        for m in REGEX_TIPO.finditer(texto):
            if m.start() > 0 and texto[m.start() - 1] == ".":
                continue  # 'Foo.class' não é declaração
            ini_corpo = self._achar_abertura(texto, m.end())
            if ini_corpo is None:
                continue
            cabecalho = texto[m.end(): ini_corpo]
            fim_corpo = self._achar_fechamento(texto, ini_corpo)
            tipo = TipoOutline(pacote=self._pacote(texto), nome=m.group(2), tipo=self._natureza(m.group(1)))
            tipo.extends, tipo.implements = self._supertipos(cabecalho)
            prefixo = texto[max(0, m.start() - 60): m.start()].split("\n")[-1]
            tipo.modificadores = [p for p in prefixo.split() if p in ("abstract", "sealed", "open")]
            self._membros(texto, ini_corpo, fim_corpo, tipo)
            tipos.append(tipo)
        return tipos

    @staticmethod
    def _natureza(palavra: str) -> str:
        return {"interface": "interface", "trait": "interface", "enum": "enum"}.get(palavra, "class")

    @staticmethod
    def _pacote(texto: str) -> str:
        m = re.search(r"^\s*(?:package|namespace)\s+([\w.]+)", texto, re.M)
        return m.group(1) if m else ""

    @staticmethod
    def _achar_abertura(texto, inicio):
        for i in range(inicio, min(len(texto), inicio + 400)):
            if texto[i] == "{":
                return i
            if texto[i] == ";":
                return None
        return None

    @staticmethod
    def _achar_fechamento(texto, abertura):
        profundidade = 0
        for i in range(abertura, len(texto)):
            if texto[i] == "{":
                profundidade += 1
            elif texto[i] == "}":
                profundidade -= 1
                if profundidade == 0:
                    return i
        return len(texto)

    @staticmethod
    def _supertipos(cabecalho: str):
        def lista(s):
            sem_genericos = re.sub(r"<[^<>]*(?:<[^<>]*>[^<>]*)*>", "", s)
            return [p.strip().split("(")[0].strip() for p in sem_genericos.split(",") if p.strip()]
        extends = re.search(r"\bextends\s+(.+?)(?=\bimplements\b|$)", cabecalho, re.S)
        implements = re.search(r"\bimplements\s+(.+)$", cabecalho, re.S)
        if extends or implements:
            return (lista(extends.group(1)) if extends else []), (lista(implements.group(1)) if implements else [])
        dois_pontos = re.search(r":\s*(.+)$", cabecalho, re.S)  # C# e Kotlin: class A : B, IC
        return (lista(dois_pontos.group(1)), []) if dois_pontos else ([], [])

    def _membros(self, texto, ini_corpo, fim_corpo, tipo: TipoOutline):
        """Percorre o nível 1 do corpo do tipo: cada trecho termina em ';' (campo/abstrato) ou em um bloco {...}."""
        corpo = texto[ini_corpo + 1: fim_corpo]
        base_linha = texto.count("\n", 0, ini_corpo + 1) + 1
        i, inicio_membro, profundidade = 0, 0, 0
        bloco_ini = 0
        while i < len(corpo):
            c = corpo[i]
            if c == "{":
                if profundidade == 0:
                    bloco_ini = i
                profundidade += 1
            elif c == "}":
                profundidade -= 1
                if profundidade == 0:
                    cabecalho = corpo[inicio_membro:bloco_ini]
                    bloco = corpo[bloco_ini + 1: i]
                    self._registrar(tipo, cabecalho, bloco, base_linha + corpo.count("\n", 0, inicio_membro),
                                    base_linha + corpo.count("\n", 0, i))
                    inicio_membro = i + 1
            elif c == ";" and profundidade == 0:
                self._registrar(tipo, corpo[inicio_membro:i], None, base_linha + corpo.count("\n", 0, inicio_membro),
                                base_linha + corpo.count("\n", 0, i))
                inicio_membro = i + 1
            i += 1

    def _registrar(self, tipo, cabecalho, bloco, linha_ini, linha_fim):
        # a linha de início é a primeira linha não vazia do cabeçalho (descarta as quebras de linha à frente)
        linha_ini += cabecalho[: len(cabecalho) - len(cabecalho.lstrip())].count("\n")
        cabecalho = cabecalho.strip()
        if not cabecalho or REGEX_TIPO.search(cabecalho):
            return  # vazio ou tipo aninhado (já tratado à parte)
        if "(" in cabecalho:
            self._metodo(tipo, cabecalho, bloco, linha_ini, linha_fim)
        elif bloco is None:
            self._campo(tipo, cabecalho)

    def _metodo(self, tipo, cabecalho, bloco, linha_ini, linha_fim):
        m = re.search(r"(\w+)\s*\(([^)]*)\)\s*(?::\s*([\w<>\[\],.? ]+?))?\s*(?:throws\s+[\w., ]+)?$", cabecalho, re.S)
        if not m or m.group(1) in PALAVRAS_DE_CONTROLE:
            return
        nome = m.group(1)
        antes = [p for p in re.split(r"\s+", cabecalho[: m.start()].strip()) if p]
        mods = [p for p in antes if p in MODIFICADORES]
        retorno = m.group(3) or " ".join(p for p in antes if p not in MODIFICADORES)
        metodo = MetodoOutline(
            nome=nome, retorno=retorno.strip() or "void",
            parametros=self._parametros(m.group(2)), modificadores=mods,
            construtor=(nome == tipo.nome or nome == "constructor"),
            linha_inicio=linha_ini, linha_fim=linha_fim, tem_corpo=bloco is not None,
        )
        if metodo.construtor:
            metodo.retorno = ""
        if tipo.tipo == "interface" and "private" not in mods:
            metodo.modificadores.append("public")
        if bloco is not None:
            analisar_corpo(bloco, metodo)
        tipo.metodos.append(metodo)

    @staticmethod
    def _parametros(texto: str) -> list:
        params = []
        for p in [p.strip() for p in texto.split(",") if p.strip()]:
            p = p.split("=")[0].strip()
            if ":" in p:                       # TypeScript/Kotlin: nome: Tipo
                nome, _, tipo = p.partition(":")
                params.append({"tipo": tipo.strip(), "nome": re.sub(r"[?]|\b(?:public|private|readonly)\b", "", nome).strip()})
            else:                              # C#/Java: Tipo nome
                partes = p.split()
                params.append({"tipo": " ".join(partes[:-1]), "nome": partes[-1]} if len(partes) > 1 else {"tipo": "", "nome": p})
        return params

    @staticmethod
    def _campo(tipo, cabecalho):
        esquerda = cabecalho.split("=")[0].strip()
        valor = cabecalho.split("=", 1)[1].strip() if "=" in cabecalho else None
        if ":" in esquerda:                    # TypeScript/Kotlin: nome: Tipo
            nome, _, tipo_campo = esquerda.partition(":")
            nome = nome.split()[-1].rstrip("?") if nome.split() else ""
            mods = [p for p in cabecalho.split() if p in MODIFICADORES]
        else:                                  # C#/Java: [mods] Tipo nome
            partes = esquerda.split()
            if len(partes) < 2:
                return
            nome = partes[-1]
            mods = [p for p in partes[:-1] if p in MODIFICADORES]
            tipo_campo = " ".join(p for p in partes[:-1] if p not in MODIFICADORES)
        if not re.fullmatch(r"[A-Za-z_]\w*", nome or ""):
            return
        constante = ("static" in mods and ("final" in mods or "readonly" in mods)) or "const" in mods
        if valor is not None and (len(valor) > 24 or "\n" in valor):
            valor = None
        tipo.campos.append(CampoOutline(tipo=tipo_campo.strip(), nome=nome, modificadores=mods, valor=valor, constante=constante))

    # ---------- Python (por indentação) ----------

    def _extrair_python(self, texto: str) -> list:
        linhas = _limpar(texto, python=True).splitlines()
        tipos = []
        for idx, linha in enumerate(linhas):
            m = re.match(r"^(\s*)class\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:", linha)
            if not m:
                continue
            indent_classe = len(m.group(1))
            fim = idx + 1
            while fim < len(linhas) and (not linhas[fim].strip() or len(linhas[fim]) - len(linhas[fim].lstrip()) > indent_classe):
                fim += 1
            bases = [b.strip() for b in (m.group(3) or "").split(",") if b.strip() and "=" not in b]
            tipo = TipoOutline(pacote="", nome=m.group(2), tipo="class", extends=bases)
            if any(b.split(".")[-1] in ("ABC", "Protocol") for b in bases):
                tipo.modificadores.append("abstract")
            self._membros_python(linhas, idx + 1, fim, indent_classe, tipo)
            tipos.append(tipo)
        return tipos

    def _membros_python(self, linhas, ini, fim, indent_classe, tipo):
        i = ini
        indent_membro = None
        while i < fim:
            linha = linhas[i]
            if not linha.strip():
                i += 1
                continue
            indent = len(linha) - len(linha.lstrip())
            if indent_membro is None:
                indent_membro = indent
            if indent != indent_membro:
                i += 1
                continue
            m = re.match(r"\s*(?:async\s+)?def\s+(\w+)\s*\(([^)]*)\)\s*(?:->\s*([^:]+))?:", linha)
            if m:
                j = i + 1
                while j < fim and (not linhas[j].strip() or len(linhas[j]) - len(linhas[j].lstrip()) > indent):
                    j += 1
                nome = m.group(1)
                params = [p for p in self._parametros(m.group(2)) if p["nome"] not in ("self", "cls")]
                for p in params:
                    p["nome"] = p["nome"].lstrip("*")
                metodo = MetodoOutline(
                    nome=nome, retorno=(m.group(3) or "").strip(), parametros=params,
                    modificadores=["public"] if not nome.startswith("_") or nome == "__init__" else ["private"],
                    construtor=(nome == "__init__"), linha_inicio=i + 1, linha_fim=j, tem_corpo=True,
                )
                corpo = "\n".join(linhas[i + 1:j])
                analisar_corpo(corpo, metodo, python=True)
                tipo.metodos.append(metodo)
                if nome == "__init__":
                    for nome_campo, tipo_campo in re.findall(r"self\.(\w+)\s*(?::\s*([^=\n]+))?=", corpo):
                        if not any(c.nome == nome_campo for c in tipo.campos):
                            tipo.campos.append(CampoOutline(tipo=(tipo_campo or "").strip(), nome=nome_campo, modificadores=["private"]))
                i = j
                continue
            campo = re.match(r"\s*(\w+)\s*(?::\s*([^=]+?))?\s*(?:=\s*(.+))?$", linha)
            if campo and not linha.strip().startswith(("@", "def ", "class ", "pass", "\"\"\"")):
                valor = (campo.group(3) or "").strip() or None
                constante = campo.group(1).isupper()
                tipo.campos.append(CampoOutline(
                    tipo=(campo.group(2) or "").strip(), nome=campo.group(1), modificadores=["static"] if constante else [],
                    valor=valor if valor and len(valor) <= 24 else None, constante=constante,
                ))
            i += 1
