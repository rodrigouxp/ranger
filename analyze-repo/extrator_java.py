"""Extrator de outline para Java.

Escolha: tree-sitter-java, porque lê qualquer sintaxe Java moderna (records, switch, var), ao contrário do
javalang, que para no Java 8, e porque devolve posições de linha exatas para recortar o corpo de um método.
"""
import re

import tree_sitter_java
from tree_sitter import Language, Parser

from class_index import CampoOutline, LanguageExtractor, MetodoOutline, TipoOutline

DECLARACOES = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "class",
    "annotation_type_declaration": "interface",
}
LACOS = {"for_statement", "enhanced_for_statement", "while_statement", "do_statement"}
METODOS_DE_ITERACAO = {"forEach", "stream", "parallelStream", "iterator", "removeIf"}
MAX_ITENS = 30  # limite de itens guardados por lista (chama, itera...), para o cache não crescer demais


class JavaExtractor(LanguageExtractor):
    nome = "java"
    extensoes = (".java",)
    versao = "1"
    confianca = "alta"

    def __init__(self):
        # O parser é criado uma vez e reaproveitado em todos os arquivos.
        self._parser = Parser(Language(tree_sitter_java.language()))

    def extrair(self, texto: str, caminho: str = "") -> list:
        arvore = self._parser.parse(texto.encode("utf-8"))
        pacote = ""
        saida = []
        for no in arvore.root_node.named_children:
            if no.type == "package_declaration":
                # o nome do pacote é o último filho nomeado (os anteriores seriam anotações)
                pacote = self._texto(no.named_children[-1])
            elif no.type in DECLARACOES:
                self._tipo(no, pacote, None, saida)
        return saida

    # ---------- tipos ----------

    def _tipo(self, no, pacote, externo, saida):
        nome_no = no.child_by_field_name("name")
        if nome_no is None:
            return
        tipo = TipoOutline(
            pacote=pacote,
            nome=self._texto(nome_no),
            tipo=DECLARACOES[no.type],
            modificadores=self._modificadores(no),
            parametros_tipo=self._parametros_de_tipo(no.child_by_field_name("type_parameters")),
            externo=externo,
        )

        if no.type == "class_declaration":
            superclasse = no.child_by_field_name("superclass")
            if superclasse is not None and superclasse.named_children:
                tipo.extends = [self._tipo_texto(superclasse.named_children[0])]
            tipo.implements = self._lista_de_tipos(no.child_by_field_name("interfaces"))
        elif no.type == "interface_declaration":
            for filho in no.named_children:
                if filho.type == "extends_interfaces":
                    tipo.extends = self._lista_de_tipos(filho)
        else:
            tipo.implements = self._lista_de_tipos(no.child_by_field_name("interfaces"))

        eh_interface = tipo.tipo == "interface"
        if no.type == "record_declaration":
            # componentes do record viram campos privados e finais
            for p in self._parametros(no.child_by_field_name("parameters")):
                tipo.campos.append(CampoOutline(tipo=p["tipo"], nome=p["nome"], modificadores=["private", "final"]))

        corpo = no.child_by_field_name("body")
        saida.append(tipo)
        if corpo is None:
            return
        membros = []
        for filho in corpo.named_children:
            if filho.type == "enum_constant":
                tipo.constantes_enum.append(self._texto(filho.child_by_field_name("name")))
            elif filho.type == "enum_body_declarations":
                membros.extend(filho.named_children)
            else:
                membros.append(filho)

        for m in membros:
            if m.type == "field_declaration":
                tipo.campos.extend(self._campos(m, eh_interface))
            elif m.type in ("method_declaration", "constructor_declaration"):
                tipo.metodos.append(self._metodo(m, eh_interface))
            elif m.type in DECLARACOES:
                self._tipo(m, pacote, tipo.nome if not externo else f"{externo}.{tipo.nome}", saida)

    # ---------- membros ----------

    def _campos(self, no, eh_interface):
        mods = self._modificadores(no)
        tipo = self._tipo_texto(no.child_by_field_name("type"))
        constante = eh_interface or ("static" in mods and "final" in mods)
        campos = []
        for decl in no.children_by_field_name("declarator"):
            valor_no = decl.child_by_field_name("value")
            valor = None
            if valor_no is not None:
                bruto = self._texto(valor_no)
                if len(bruto) <= 24 and "\n" not in bruto:
                    valor = bruto
            campos.append(CampoOutline(
                tipo=tipo, nome=self._texto(decl.child_by_field_name("name")),
                modificadores=mods, valor=valor, constante=constante,
            ))
        return campos

    def _metodo(self, no, eh_interface) -> MetodoOutline:
        construtor = no.type == "constructor_declaration"
        mods = self._modificadores(no)
        if eh_interface and "private" not in mods and "public" not in mods:
            mods.append("public")  # membros de interface são públicos por definição
        tipo_retorno = no.child_by_field_name("type")
        corpo = no.child_by_field_name("body")
        metodo = MetodoOutline(
            nome=self._texto(no.child_by_field_name("name")),
            retorno="" if construtor else self._tipo_texto(tipo_retorno),
            parametros=self._parametros(no.child_by_field_name("parameters")),
            modificadores=mods,
            construtor=construtor,
            linha_inicio=no.start_point[0] + 1,
            linha_fim=no.end_point[0] + 1,
            tem_corpo=corpo is not None,
        )
        if corpo is not None:
            self._analisar_corpo(corpo, metodo)
        return metodo

    # ---------- análise do corpo (fatos estruturais, sem guardar o código) ----------

    def _analisar_corpo(self, corpo, metodo: MetodoOutline):
        chama, itera, escreve, usados = [], [], [], []
        sai_do_laco = False

        def guardar(lista, valor):
            if valor and valor not in lista and len(lista) < MAX_ITENS:
                lista.append(valor)

        def visitar(no, dentro_de_laco):
            nonlocal sai_do_laco
            tipo = no.type
            if tipo == "method_invocation":
                objeto = no.child_by_field_name("object")
                nome = self._texto(no.child_by_field_name("name"))
                raiz = "this" if objeto is None else self._raiz(objeto)
                guardar(chama, f"{raiz}.{nome}" if raiz else nome)
                # chamada dentro de laço: o receptor está sendo percorrido (ex.: commands.get(i).execute())
                if dentro_de_laco and raiz:
                    guardar(itera, raiz)
                if nome in METODOS_DE_ITERACAO and raiz:
                    guardar(itera, raiz)
            elif tipo == "enhanced_for_statement":
                iteravel = no.child_by_field_name("value")
                if iteravel is not None:
                    guardar(itera, self._raiz(iteravel))
            elif tipo == "assignment_expression":
                guardar(escreve, self._nome_atribuido(no.child_by_field_name("left")))
            elif tipo == "update_expression":
                for filho in no.named_children:
                    guardar(escreve, self._nome_atribuido(filho))
            elif tipo == "type_identifier":
                guardar(usados, self._texto(no))
            elif dentro_de_laco and tipo in ("return_statement", "break_statement"):
                sai_do_laco = True

            for filho in no.children:
                visitar(filho, dentro_de_laco or tipo in LACOS)

        visitar(corpo, False)
        metodo.num_instrucoes = len([c for c in corpo.named_children if c.type not in ("line_comment", "block_comment")])
        metodo.chama, metodo.itera, metodo.escreve = chama, itera, escreve
        metodo.sai_do_laco = sai_do_laco
        metodo.tipos_usados = usados

    def _raiz(self, no) -> str:
        """Primeiro elemento de uma cadeia: 'this.a.b()' -> 'a'; 'x.get(i).run()' -> 'x'; 'f().g()' -> 'f()'."""
        while no is not None:
            t = no.type
            if t == "identifier":
                return self._texto(no)
            if t == "this":
                return "this"
            if t == "field_access":
                objeto = no.child_by_field_name("object")
                if objeto is not None and objeto.type == "this":
                    return self._texto(no.child_by_field_name("field"))
                no = objeto
            elif t == "method_invocation":
                objeto = no.child_by_field_name("object")
                if objeto is None:
                    return self._texto(no.child_by_field_name("name")) + "()"
                no = objeto
            elif t == "array_access":
                no = no.child_by_field_name("array")
            elif t in ("parenthesized_expression", "cast_expression"):
                filhos = no.named_children
                no = filhos[-1] if filhos else None
            else:
                return ""
        return ""

    def _nome_atribuido(self, no) -> str:
        if no is None:
            return ""
        if no.type == "identifier":
            return self._texto(no)
        if no.type == "field_access":
            objeto = no.child_by_field_name("object")
            if objeto is not None and objeto.type == "this":
                return self._texto(no.child_by_field_name("field"))
        return ""

    # ---------- utilidades ----------

    @staticmethod
    def _texto(no) -> str:
        return no.text.decode("utf-8", errors="replace") if no is not None else ""

    def _tipo_texto(self, no) -> str:
        return re.sub(r"\s+", " ", self._texto(no)).strip() if no is not None else "void"

    def _modificadores(self, no) -> list:
        for filho in no.children:
            if filho.type == "modifiers":
                # anotações (@Override) não são modificadores
                return [self._texto(m) for m in filho.children if m.type not in ("annotation", "marker_annotation")]
        return []

    def _parametros_de_tipo(self, no) -> list:
        if no is None:
            return []
        return [self._texto(p.named_children[0]) for p in no.named_children if p.type == "type_parameter" and p.named_children]

    def _lista_de_tipos(self, no) -> list:
        if no is None:
            return []
        if no.type != "type_list":
            lista = next((f for f in no.named_children if f.type == "type_list"), None)
            if lista is None:
                return []
            no = lista
        return [self._tipo_texto(t) for t in no.named_children]

    def _parametros(self, no) -> list:
        if no is None:
            return []
        params = []
        for p in no.named_children:
            if p.type == "formal_parameter":
                params.append({"tipo": self._tipo_texto(p.child_by_field_name("type")), "nome": self._texto(p.child_by_field_name("name"))})
            elif p.type == "spread_parameter":
                tipo = self._tipo_texto(p.named_children[0]) + "..." if p.named_children else "?"
                declarador = next((f for f in p.named_children if f.type == "variable_declarator"), None)
                params.append({"tipo": tipo, "nome": self._texto(declarador.child_by_field_name("name")) if declarador else ""})
        return params
