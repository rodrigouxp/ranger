"""Indexador estático (sem LLM): transforma arquivos de código em "outlines" de tipos.

Um outline guarda só a estrutura de cada tipo (pacote, nome, extends, implements, campos e
assinaturas de métodos, sem corpo). É isso que os detectors analisam e enviam à LLM.

Para suportar uma linguagem nova basta criar uma classe que herda de LanguageExtractor
e registrá-la em extratores_padrao().
"""
import hashlib
import json
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field

from estrutura import base_nome

VERSAO_INDICE = "1"  # mude ao alterar o formato do outline, para invalidar o cache antigo


@dataclass
class CampoOutline:
    tipo: str
    nome: str
    modificadores: list = field(default_factory=list)
    valor: str | None = None      # só para valores literais curtos (ex.: "0" em "int X = 0")
    constante: bool = False       # static final (ou campo de interface)


@dataclass
class MetodoOutline:
    nome: str
    retorno: str = ""
    parametros: list = field(default_factory=list)    # [{"tipo": ..., "nome": ...}]
    modificadores: list = field(default_factory=list)
    construtor: bool = False
    linha_inicio: int = 0
    linha_fim: int = 0
    tem_corpo: bool = False
    # Fatos extraídos do corpo (o corpo em si não é guardado):
    num_instrucoes: int = 0
    chama: list = field(default_factory=list)        # "raiz.metodo" de cada chamada (ex.: "commands.get")
    itera: list = field(default_factory=list)        # nomes percorridos em laços (ex.: campos-lista)
    sai_do_laco: bool = False                        # há return/break dentro de um laço
    escreve: list = field(default_factory=list)      # nomes que recebem atribuição
    tipos_usados: list = field(default_factory=list) # tipos citados dentro do corpo


@dataclass
class TipoOutline:
    pacote: str
    nome: str
    tipo: str                                        # "class", "interface" ou "enum"
    extends: list = field(default_factory=list)
    implements: list = field(default_factory=list)
    campos: list = field(default_factory=list)
    metodos: list = field(default_factory=list)
    constantes_enum: list = field(default_factory=list)
    modificadores: list = field(default_factory=list)
    parametros_tipo: list = field(default_factory=list)  # genéricos declarados (ex.: ["C"] em Chain<C>)
    externo: str | None = None                       # nome do tipo que contém este (tipo aninhado)
    arquivo: str = ""
    confianca: str = "alta"                          # "alta" ou "confianca_baixa" (extrator genérico)

    @property
    def nome_qualificado(self) -> str:
        partes = [p for p in (self.pacote, self.externo, self.nome) if p]
        return ".".join(partes)

    @property
    def abstrato(self) -> bool:
        return self.tipo == "interface" or "abstract" in self.modificadores

    @classmethod
    def de_dict(cls, d: dict) -> "TipoOutline":
        d = dict(d)
        d["campos"] = [CampoOutline(**c) for c in d.get("campos", [])]
        d["metodos"] = [MetodoOutline(**m) for m in d.get("metodos", [])]
        return cls(**d)


def recortar_metodo(texto: str, metodo: MetodoOutline, max_linhas: int = 15) -> str:
    """Trecho do método (assinatura + corpo), limitado a max_linhas, usando as linhas guardadas no outline."""
    if not metodo.linha_inicio:
        return ""
    linhas = texto.splitlines()
    fim = min(metodo.linha_fim or metodo.linha_inicio, metodo.linha_inicio - 1 + max_linhas)
    trecho = linhas[metodo.linha_inicio - 1: fim]
    if (metodo.linha_fim or 0) > fim:
        trecho.append("    // ... (truncado)")
    return "\n".join(trecho)


class LanguageExtractor(ABC):
    """Interface de um extrator de outline. Uma classe por linguagem."""

    nome = ""
    extensoes = ()          # extensões que o extrator sabe ler, ex.: (".java",)
    versao = "1"            # mude ao alterar o extrator, para invalidar o cache
    confianca = "alta"

    @abstractmethod
    def extrair(self, texto: str, caminho: str = "") -> list:
        """Recebe o texto de UM arquivo e devolve a lista de TipoOutline declarados nele."""

    def corpo_do_metodo(self, texto: str, metodo: MetodoOutline, max_linhas: int = 15) -> str:
        """Corpo de um método específico, limitado a N linhas (opcional: o padrão serve a qualquer linguagem)."""
        return recortar_metodo(texto, metodo, max_linhas)


def extratores_padrao() -> list:
    """Extratores disponíveis. O genérico fica por último: é a reserva para qualquer extensão."""
    from extrator_generico import GenericExtractor
    extratores = []
    try:
        from extrator_java import JavaExtractor
        extratores.append(JavaExtractor())
    except ImportError:
        pass  # tree-sitter não instalado: o ClassIndex avisa e usa o genérico para Java também
    extratores.append(GenericExtractor())
    return extratores


class ClassIndex:

    def __init__(self):
        self.tipos = {}          # nome qualificado -> TipoOutline
        self.por_nome = {}       # nome simples -> [TipoOutline]
        self.repository = None
        self.arquivos_lidos = 0
        self.linguagens = {}     # nome do extrator -> quantidade de arquivos
        self.avisos = []
        self._subtipos = None    # cache do mapa nome -> subtipos diretos

    # ---------- construção ----------

    @classmethod
    def construir(cls, repository, cache_dir: str, extratores=None, emitir=None, usar_cache: bool = True):
        indice = cls()
        indice.repository = repository
        extratores = extratores or extratores_padrao()
        if not any(e.nome == "java" for e in extratores):
            indice.avisos.append("tree-sitter-java não instalado: arquivos Java usarão o extrator genérico (confianca_baixa).")
        pasta_cache = os.path.join(cache_dir, "indice")

        arquivos = repository.list_files(".").get("entries", [])
        indice.avisos.extend(a for a in repository.avisos if a not in indice.avisos)
        for i, caminho in enumerate(arquivos, 1):
            leitura = repository.read_file(caminho)
            if "content" not in leitura:
                continue
            texto = leitura["content"]
            extrator = indice._escolher_extrator(extratores, caminho)
            tipos = indice._extrair_com_cache(extrator, texto, caminho, pasta_cache, usar_cache)
            for t in tipos:
                indice.adicionar(t)
            indice.arquivos_lidos += 1
            indice.linguagens[extrator.nome] = indice.linguagens.get(extrator.nome, 0) + 1
            if emitir and (i % 10 == 0 or i == len(arquivos)):
                emitir("reader", "arquivos_lidos", i)
        indice.avisos.extend(a for a in repository.avisos if a not in indice.avisos)
        return indice

    @staticmethod
    def _escolher_extrator(extratores, caminho):
        for e in extratores:
            if caminho.endswith(tuple(e.extensoes)):
                return e
        return extratores[-1]  # o genérico

    @staticmethod
    def _extrair_com_cache(extrator, texto, caminho, pasta_cache, usar_cache):
        chave = hashlib.sha256(f"{VERSAO_INDICE}:{extrator.nome}:{extrator.versao}:{texto}".encode("utf-8")).hexdigest()
        arquivo_cache = os.path.join(pasta_cache, chave + ".json")
        if usar_cache and os.path.isfile(arquivo_cache):
            try:
                with open(arquivo_cache, encoding="utf-8") as f:
                    tipos = [TipoOutline.de_dict(d) for d in json.load(f)]
                for t in tipos:
                    t.arquivo = caminho  # o mesmo conteúdo pode estar em outro caminho
                return tipos
            except (OSError, ValueError, TypeError):
                pass  # cache corrompido: reprocessa
        try:
            tipos = extrator.extrair(texto, caminho)
        except Exception:
            return []  # um arquivo com sintaxe estranha não pode derrubar a análise
        for t in tipos:
            t.arquivo = caminho
            t.confianca = extrator.confianca
        if usar_cache:
            os.makedirs(pasta_cache, exist_ok=True)
            with open(arquivo_cache, "w", encoding="utf-8") as f:
                json.dump([asdict(t) for t in tipos], f, ensure_ascii=False)
        return tipos

    def adicionar(self, tipo: TipoOutline):
        self.tipos[tipo.nome_qualificado] = tipo
        self.por_nome.setdefault(tipo.nome, []).append(tipo)
        self._subtipos = None

    # ---------- consultas ----------

    def todos(self) -> list:
        return sorted(self.tipos.values(), key=lambda t: t.nome_qualificado)

    def buscar(self, nome: str, pacote_preferido: str | None = None):
        """Acha um tipo indexado pelo nome simples. Se houver homônimos, prefere o do mesmo pacote."""
        candidatos = self.por_nome.get(base_nome(nome), [])
        if not candidatos:
            return None
        for c in candidatos:
            if c.pacote == pacote_preferido:
                return c
        return candidatos[0]

    def supertipos_diretos(self, tipo: TipoOutline) -> list:
        return [base_nome(n) for n in tipo.extends + tipo.implements]

    def nomes_supertipos(self, tipo: TipoOutline) -> set:
        """Nomes de TODOS os supertipos (diretos e indiretos). Inclui os externos ao repositório, como Serializable."""
        vistos = set()
        pendentes = list(self.supertipos_diretos(tipo))
        while pendentes:
            nome = pendentes.pop()
            if nome in vistos:
                continue
            vistos.add(nome)
            achado = self.buscar(nome, tipo.pacote)
            if achado is not None and achado is not tipo:
                pendentes.extend(self.supertipos_diretos(achado))
        return vistos

    def supertipos_indexados(self, tipo: TipoOutline) -> list:
        achados = [self.buscar(n, tipo.pacote) for n in sorted(self.nomes_supertipos(tipo))]
        return [t for t in achados if t is not None and t is not tipo]

    def subtipos(self, nome: str) -> list:
        """Tipos indexados que estendem/implementam 'nome' diretamente."""
        if self._subtipos is None:
            self._subtipos = {}
            for t in self.tipos.values():
                for s in self.supertipos_diretos(t):
                    self._subtipos.setdefault(s, []).append(t)
        return sorted(self._subtipos.get(nome, []), key=lambda t: t.nome_qualificado)

    def corpo_do_metodo(self, tipo: TipoOutline, metodo: MetodoOutline, max_linhas: int = 15) -> str:
        """Corpo de UM método, limitado a max_linhas (nunca o arquivo inteiro)."""
        if self.repository is None:
            return ""
        leitura = self.repository.read_file(tipo.arquivo)
        texto = leitura.get("content", "")
        return recortar_metodo(texto, metodo, max_linhas)

    # ---------- agrupamento e texto ----------

    def agrupar(self, central: TipoOutline, prioritarios=(), max_tipos: int = 6, max_chars: int = 6000) -> list:
        """Central + tipos relacionados (os 'prioritarios' primeiro, depois supertipos e subtipos).

        Para quando atinge max_tipos ou o texto passa de max_chars, para o prompt ficar curto.
        """
        ordem = [central]
        extras = [self.buscar(n, central.pacote) if isinstance(n, str) else n for n in prioritarios]
        extras += self.supertipos_indexados(central)
        extras += self.subtipos(central.nome)
        total = len(self.renderizar(central))
        for t in extras:
            if t is None or any(t is o for o in ordem):
                continue
            tamanho = len(self.renderizar(t))
            if len(ordem) >= max_tipos or total + tamanho > max_chars:
                continue
            ordem.append(t)
            total += tamanho
        return ordem

    def renderizar(self, tipo: TipoOutline, max_metodos: int = 25) -> str:
        """Outline em texto compacto: é exatamente isto que a LLM enxerga de cada tipo."""
        nomes_campos = {c.nome for c in tipo.campos}
        abstrato = "abstract " if "abstract" in tipo.modificadores and tipo.tipo == "class" else ""
        cabecalho = f"{abstrato}{tipo.tipo} {tipo.nome}"
        if tipo.parametros_tipo:
            cabecalho += "<" + ",".join(tipo.parametros_tipo) + ">"
        if tipo.extends:
            cabecalho += " extends " + ", ".join(tipo.extends)
        if tipo.implements:
            cabecalho += " implements " + ", ".join(tipo.implements)
        linhas = [f"{cabecalho}  (pacote {tipo.pacote or '-'})"]

        if tipo.constantes_enum:
            linhas.append("  constantes: " + ", ".join(tipo.constantes_enum[:12]) + (" ..." if len(tipo.constantes_enum) > 12 else ""))

        constantes = [c for c in tipo.campos if c.constante]
        if constantes:
            texto = ", ".join(f"{c.tipo} {c.nome}" + (f"={c.valor}" if c.valor else "") for c in constantes[:10])
            linhas.append("  constantes: " + texto + (" ..." if len(constantes) > 10 else ""))
        campos = [c for c in tipo.campos if not c.constante]
        if campos:
            def mostrar(c):
                mods = [m for m in c.modificadores if m in ("static", "final", "volatile")]
                return " ".join(mods + [c.tipo, c.nome])
            linhas.append("  campos: " + "; ".join(mostrar(c) for c in campos[:25]) + (" ..." if len(campos) > 25 else ""))

        # Sobrecargas (mesmo nome) viram uma linha só, para economizar tokens.
        grupos = {}
        for m in tipo.metodos:
            grupos.setdefault((m.construtor, m.nome), []).append(m)
        ordenados = sorted(grupos.values(), key=lambda g: "private" in g[0].modificadores)
        for grupo in ordenados[:max_metodos]:
            linhas.append("  " + self._linha_metodo(grupo, nomes_campos))
        if len(ordenados) > max_metodos:
            linhas.append(f"  ... (+{len(ordenados) - max_metodos} métodos)")
        return "\n".join(linhas)

    @staticmethod
    def _linha_metodo(grupo, nomes_campos) -> str:
        m = grupo[0]
        visibilidade = "+" if "public" in m.modificadores else "-" if "private" in m.modificadores else "#" if "protected" in m.modificadores else "~"
        estatico = "static " if "static" in m.modificadores else ""
        params = ", ".join(f"{p['tipo']} {p['nome']}" for p in m.parametros)
        retorno = f": {m.retorno}" if m.retorno and not m.construtor else ""
        sobrecargas = f" (+{len(grupo) - 1} sobrecargas)" if len(grupo) > 1 else ""
        linha = f"{visibilidade}{estatico}{'new ' if m.construtor else ''}{m.nome}({params}){retorno}{sobrecargas}"

        com_corpo = next((g for g in grupo if g.tem_corpo), None)
        if com_corpo is not None:
            fatos = [f"instr={com_corpo.num_instrucoes}"]
            itera = [n for n in com_corpo.itera if n in nomes_campos]
            if itera:
                fatos.append("itera=" + ",".join(itera[:3]))
            chama = []
            for c in com_corpo.chama:
                raiz = c.split(".", 1)[0]
                # chamadas a métodos do próprio tipo ("this.x") só poluem o prompt; mantemos campos, tipos e "f()."
                if raiz in nomes_campos or raiz.endswith("()") or raiz[:1].isupper():
                    if c not in chama:
                        chama.append(c)
            if chama:
                fatos.append("chama=" + ",".join(chama[:4]))
            escreve = [n for n in com_corpo.escreve if n in nomes_campos]
            if escreve:
                fatos.append("escreve=" + ",".join(escreve[:3]))
            if com_corpo.sai_do_laco:
                fatos.append("sai_do_laco")
            linha += "  {" + " ".join(fatos) + "}"
        return linha

    def renderizar_grupo(self, tipos) -> str:
        return "\n".join(self.renderizar(t) for t in tipos)
