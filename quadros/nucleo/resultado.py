"""Tipos de retorno do núcleo de cálculo (roteiro, seção 3, e níveis de mensagem da seção 9)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ErroEntrada(ValueError):
    """Dado de entrada fora do que as tabelas cobrem: o programa não presume um valor (roteiro 13, regra 4)."""


class Nivel(str, Enum):
    ERRO = "ERRO"    # não-conformidade normativa: impede o relatório final
    AVISO = "AVISO"  # conforme a norma, mas fora do critério de projeto (ou premissa sensível)
    INFO = "INFO"    # verificação não realizada por falta de dado, ou premissa registrada


@dataclass(frozen=True)
class Mensagem:
    nivel: Nivel
    texto: str
    item_norma: str | None = None
    sugestao: str | None = None         # roteiro 9: todo ERRO sugere uma correção

    def __str__(self) -> str:
        ref = f" [{self.item_norma}]" if self.item_norma else ""
        sug = f" → sugestão: {self.sugestao}" if self.sugestao else ""
        return f"{self.nivel.value}: {self.texto}{ref}{sug}"


@dataclass(frozen=True)
class ResultadoCriterio:
    valor: float | int | str | None
    criterio: str                       # ex.: "corrente_de_projeto"
    item_norma: str                     # ex.: "NBR 5410:2004, 6.2.5"
    tabela: str | None                  # ex.: "Tabela 37, coluna D-3"
    memoria: dict[str, Any]             # todos os intermediários, sem arredondamento
    aprovado: bool
    avisos: tuple[Mensagem, ...] = field(default_factory=tuple)
    verificado: bool = True             # False = "não verificado" por falta de dado (nunca presumido)

    @property
    def erros(self) -> tuple[Mensagem, ...]:
        return tuple(m for m in self.avisos if m.nivel == Nivel.ERRO)
