"""Consultas estruturais sobre o outline, usadas pelos pré-filtros dos detectors.

Tudo aqui trabalha com tipos, campos e métodos (nunca com texto de arquivo), então
vale para qualquer linguagem que tenha um extrator.
"""
import re

# Nomes de contêineres da biblioteca padrão. Um campo "List<X>" é uma coleção de X; "Command<C>" não é.
COLECOES = {
    "List", "ArrayList", "LinkedList", "Set", "HashSet", "LinkedHashSet", "TreeSet", "SortedSet",
    "Collection", "Iterable", "Queue", "Deque", "ArrayDeque", "Vector", "Stack", "Map", "HashMap",
    "LinkedHashMap", "TreeMap", "ConcurrentHashMap", "EnumMap", "CopyOnWriteArrayList",
    "CopyOnWriteArraySet", "Array", "ReadonlyArray", "Sequence", "Iterator",
    "list", "set", "dict", "tuple", "frozenset", "deque", "Dict", "Tuple", "Set",
}

# Operações padrão de coleções: adicionar e remover elementos.
VERBOS_ADICIONAR = {"add", "addall", "append", "push", "put", "insert", "offer", "extend", "add_all", "push_back", "addfirst", "addlast"}
VERBOS_REMOVER = {"remove", "removeall", "removeif", "delete", "pop", "discard", "clear", "remove_all", "erase", "removefirst", "removelast"}

PRIMITIVOS = {"int", "long", "short", "byte", "boolean", "bool", "char", "float", "double", "string", "integer", "number", "str"}


def base_nome(tipo: str) -> str:
    """'java.util.List<Marker>' -> 'List'; 'Marker[]' -> 'Marker'."""
    t = re.split(r"[<\[]", tipo.strip(), maxsplit=1)[0]
    t = t.replace("...", "").replace("?", "").strip()
    return t.split(".")[-1].strip()


def tipos_mencionados(tipo: str) -> list:
    """Todos os nomes de tipo citados numa declaração, sem repetir: 'Map<String, List<Marker>>' -> Map, String, List, Marker."""
    sem_pacote = re.sub(r"\b(?:[a-z_]\w*\.)+(?=[A-Za-z_])", "", tipo)
    vistos = []
    for token in re.findall(r"[A-Za-z_]\w*", sem_pacote):
        if token in ("extends", "super") or token in vistos:
            continue
        vistos.append(token)
    return vistos


def eh_colecao(tipo: str) -> bool:
    return base_nome(tipo) in COLECOES or "[" in tipo or "..." in tipo


def elementos(tipo: str) -> list:
    """Tipos guardados dentro de uma coleção (os mencionados, menos o contêiner em si)."""
    base = base_nome(tipo)
    return [t for t in tipos_mencionados(tipo) if t != base and t not in COLECOES]


def eh_primitivo(tipo: str) -> bool:
    return base_nome(tipo).lower() in PRIMITIVOS


def raiz_da_chamada(chamada: str) -> str:
    """'commands.execute' -> 'commands'; 'delegate().info' -> 'delegate()'."""
    return chamada.split(".", 1)[0]


def campos_de_tipo(tipo, nomes) -> list:
    """Campos de instância (não static), não coleção, cujo tipo é um dos 'nomes'."""
    return [c for c in tipo.campos if not c.constante and "static" not in c.modificadores
            and not eh_colecao(c.tipo) and base_nome(c.tipo) in nomes]


def campos_colecao_de(tipo, nomes) -> list:
    """Campos que são coleções de elementos cujo tipo está em 'nomes'."""
    return [c for c in tipo.campos if not c.constante and eh_colecao(c.tipo) and set(elementos(c.tipo)) & set(nomes)]


def metodos_que_mutam(tipo, campo_nome: str, verbos) -> list:
    """Métodos que chamam campo.add/remove/... (conforme 'verbos') sobre o campo."""
    achados = []
    for m in tipo.metodos:
        if m.construtor:
            continue
        for chamada in m.chama:
            raiz, _, metodo = chamada.partition(".")
            if raiz == campo_nome and metodo.lower() in verbos:
                achados.append(m)
                break
    return achados


def metodos_que_percorrem(tipo, campo_nome: str) -> list:
    return [m for m in tipo.metodos if not m.construtor and campo_nome in m.itera]


def metodos_que_escrevem(tipo, campo_nome: str) -> list:
    """Métodos (fora do construtor) que atribuem um novo valor ao campo."""
    return [m for m in tipo.metodos if not m.construtor and campo_nome in m.escreve]


def metodos_que_delegam(tipo, campo_nome: str) -> list:
    return [m for m in tipo.metodos if not m.construtor and any(raiz_da_chamada(c) == campo_nome for c in m.chama)]


def metodos_publicos(tipo) -> list:
    return [m for m in tipo.metodos if not m.construtor and "public" in m.modificadores]
