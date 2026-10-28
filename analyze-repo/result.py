"""Estruturas de dados trocadas entre pré-filtro, detector, verificador e relatório."""
from dataclasses import dataclass, field


@dataclass
class Candidato:
    """Grupo de classes relacionadas que o pré-filtro estático considera suspeito de ser um padrão."""
    id: str
    tipos: list                      # nomes simples dos tipos do grupo (o primeiro é o central)
    outline: str                     # texto enviado à LLM: nunca um arquivo inteiro
    arquivos: dict = field(default_factory=dict)  # classe -> arquivo onde ela está declarada
    trechos: list = field(default_factory=list)   # corpos de métodos, curtos (opcional)
    pontuacao: float = 0.0           # força do indício estático; ordena os candidatos
    pre_resultado: "Result | None" = None         # se preenchido, o candidato já foi decidido sem LLM

    def evidencia_bruta(self) -> str:
        """O que a LLM e o verificador enxergam: outline + trechos."""
        texto = self.outline
        if self.trechos:
            texto += "\n\nTrechos:\n" + "\n---\n".join(self.trechos)
        return texto


@dataclass
class Result:
    """Resposta de um detector para um candidato."""
    padrao: str
    encontrado: bool
    variante: str | None = None
    papeis: dict = field(default_factory=dict)   # classe -> papel
    evidencia: str = ""
    confianca: float = 0.0
    candidato_id: str = ""
    classes: list = field(default_factory=list)  # classes participantes (as chaves de papeis)
    motivo_descarte: str | None = None           # por que não virou padrão (JSON inválido, flag de estado...)
    verificado: bool | None = None               # None = não verificado; True/False = decisão do verificador
    motivo_verificacao: str | None = None
    candidato: Candidato | None = field(default=None, repr=False)  # evidência bruta, para o verificador

    def to_dict(self) -> dict:
        return {
            "padrao": self.padrao,
            "candidato_id": self.candidato_id,
            "variante": self.variante,
            "classes": self.classes,
            "papeis": self.papeis,
            "arquivos": {c: self.candidato.arquivos.get(c, "") for c in self.classes} if self.candidato else {},
            "evidencia": self.evidencia,
            "confianca": self.confianca,
            "verificado": self.verificado,
            "motivo_verificacao": self.motivo_verificacao,
            "motivo_descarte": self.motivo_descarte,
        }
