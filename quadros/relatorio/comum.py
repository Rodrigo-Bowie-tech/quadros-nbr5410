"""Peças comuns às saídas: veredito de cada verificação, formatação pt-BR e a lista de linhas do projeto."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from quadros.modelos import Circuito, LinhaEletrica, Projeto, Quadro
from quadros.nucleo.dimensionamento import ResultadoLinha
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.nucleo.resultado import Nivel, ResultadoCriterio

OK, AVISO, ERRO, NAO_VERIFICADO = "OK", "AVISO", "ERRO", "NÃO VERIFICADO"

VERIFICACOES = [
    ("protecao", "Proteção (I_b ≤ I_n)"),
    ("secao_minima", "Seção mínima"),
    ("capacidade_de_conducao", "Capacidade de condução"),
    ("sobrecarga", "Sobrecarga"),
    ("queda_de_tensao", "Queda de tensão"),
    ("queda_acumulada", "Queda acumulada"),
    ("curto_circuito_fase", "Curto-circuito (fase)"),
    ("curto_circuito_pe", "Curto-circuito (PE)"),
    ("protecao_choque", "Choque elétrico"),
    ("neutro", "Neutro"),
    ("condutor_de_protecao", "Condutor de proteção"),
    ("ocupacao_eletroduto", "Ocupação do eletroduto"),
    ("trecho_eletroduto", "Trechos e curvas"),
    ("raio_curvatura", "Raio de curvatura"),
]


NOMES_CRITERIO = {"secao_minima": "seção mínima", "capacidade_de_conducao": "capacidade de condução",
                  "queda_de_tensao": "queda de tensão", "curto_circuito": "curto-circuito",
                  "protecao_choque": "proteção contra choques"}


def nome_criterio(chave: str | None) -> str:
    return NOMES_CRITERIO.get(chave, "—") if chave else "—"


def texto_premissa(valor: Any) -> str:
    """Valor de configuração legível: sim/não, — para ausente, dicionários como 'chave: valor ; …'."""
    if valor is None:
        return "—"
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, dict):
        return " ; ".join(f"{texto_premissa(k)}: {texto_premissa(v)}" for k, v in valor.items())
    if isinstance(valor, float):
        return num(valor, 2).rstrip("0").rstrip(",")
    return str(valor).replace("_", " ")


def polegada(valor: float) -> str:
    """0.5 → 1/2 ; 1.25 → 1 1/4 ; 3 → 3."""
    inteiro, frac = int(valor), Fraction(valor - int(valor)).limit_denominator(16)
    if frac == 0:
        return str(inteiro)
    return f"{inteiro} {frac}" if inteiro else str(frac)


def veredito(r: ResultadoCriterio | None) -> str:
    if r is None:
        return NAO_VERIFICADO
    niveis = {m.nivel for m in r.avisos}
    if Nivel.ERRO in niveis or not r.aprovado:
        return ERRO
    if not r.verificado:
        return NAO_VERIFICADO
    return AVISO if Nivel.AVISO in niveis else OK


def criterio(res: ResultadoLinha, chave: str) -> ResultadoCriterio | None:
    return res.protecao if chave == "protecao" else res.criterios.get(chave)


def num(valor: float | None, casas: int = 2, unidade: str = "") -> str:
    """Número em pt-BR (vírgula decimal, ponto de milhar). Arredonda só aqui, na apresentação."""
    if valor is None:
        return "—"
    texto = f"{valor:,.{casas}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return f"{texto} {unidade}".strip()


def secao(s: float | None) -> str:
    return "—" if s is None else format(s, "g").replace(".", ",")


@dataclass(frozen=True)
class LinhaDoProjeto:
    """Uma linha física do projeto (alimentador ou circuito terminal), contada uma só vez."""
    quadro: Quadro
    rotulo: str
    entrada: LinhaEletrica
    resultado: ResultadoLinha
    alimentador: bool


def linhas_do_projeto(projeto: Projeto, resultado: ResultadoProjeto) -> Iterator[LinhaDoProjeto]:
    """Alimentador de cada quadro e os circuitos terminais; o circuito que alimenta um quadro é o alimentador
    dele e aparece uma vez só."""
    for ident in resultado.ordem:
        q, rq = projeto.quadro(ident), resultado.quadros[ident]
        yield LinhaDoProjeto(q, f"{ident} — alimentador", q.alimentador, rq.alimentador, True)
        for c in q.circuitos:
            if not c.quadro_alimentado:
                yield LinhaDoProjeto(q, f"{ident} — circuito {c.numero}", c, rq.circuitos[c.numero], False)


def entrada_efetiva(projeto: Projeto, c: Circuito) -> Circuito:
    """Circuito que alimenta um quadro: cargas e fases dele, dados de linha (cabo, dispositivo, curva, comprimento)
    do alimentador do quadro a jusante, que é a mesma linha e foi o que o cálculo usou."""
    if not c.quadro_alimentado:
        return c
    alim = projeto.quadro(c.quadro_alimentado).alimentador
    return c.model_copy(update={campo: getattr(alim, campo) for campo in LinhaEletrica.model_fields})


def circuito_que_alimenta(projeto: Projeto, ident: str) -> tuple[Quadro, Circuito] | None:
    for q in projeto.quadros:
        for c in q.circuitos:
            if c.quadro_alimentado == ident:
                return q, c
    return None
