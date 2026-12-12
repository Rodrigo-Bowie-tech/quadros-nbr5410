"""Proteção contra sobrecarga — NBR 5410:2004, 5.3.4.1; Anexo A, A.9.

Condição 1: I_b ≤ I_n ≤ I_z.   Condição 2: I_2 ≤ 1,45 × I_z.   Ambas sempre, sem atalho.
Com regulagem I_r (unidade térmica ajustável), I_r substitui I_n nas duas condições.
"""

from __future__ import annotations

from typing import Any

from quadros.modelos import TipoDispositivo
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM = "NBR 5410:2004, 5.3.4.1"


def fator_i2(dispositivo: TipoDispositivo, corrente_nominal_a: float, tdisp: dict[str, Any]) -> tuple[float, str]:
    """I_2 / I_n conforme a norma do dispositivo (fusível gG por faixa de I_n)."""
    d = tdisp["dispositivos"][dispositivo.value]
    if "i2_sobre_in" in d:
        return d["i2_sobre_in"], d["descricao"]
    for faixa in d["i2_sobre_in_por_faixa"]:
        limite = faixa["in_ate_a"]
        if limite is None or corrente_nominal_a < limite or (faixa["inclusivo"] and corrente_nominal_a == limite):
            return faixa["i2_sobre_in"], f"{d['descricao']} ({faixa['nota']})"
    raise AssertionError("faixa de fusível não encontrada")  # pragma: no cover


def verificar_sobrecarga(*, corrente_projeto_a: float, corrente_nominal_a: float, capacidade_a: float,
                         dispositivo: TipoDispositivo, tdisp: dict[str, Any],
                         corrente_regulagem_a: float | None = None) -> ResultadoCriterio:
    """Valor do resultado: I_2 (A)."""
    i_ajuste = corrente_regulagem_a if corrente_regulagem_a is not None else corrente_nominal_a
    nome = "I_r" if corrente_regulagem_a is not None else "I_n"
    fator, fonte = fator_i2(dispositivo, corrente_nominal_a, tdisp)
    fator_iz = tdisp["condicao_sobrecarga"]["fator_iz"]
    i_2 = fator * i_ajuste
    avisos: list[Mensagem] = []
    if corrente_projeto_a > i_ajuste:
        avisos.append(Mensagem(Nivel.ERRO, f"I_b = {corrente_projeto_a:.2f} A > {nome} = {i_ajuste:g} A: proteção "
                                           "subdimensionada", ITEM,
                               sugestao=f"{nome} de pelo menos {corrente_projeto_a:.1f} A, com condutor compatível"))
    if i_ajuste > capacidade_a:
        avisos.append(Mensagem(Nivel.ERRO, f"{nome} = {i_ajuste:g} A > I_z = {capacidade_a:.1f} A: condutor "
                                           "subdimensionado", ITEM,
                               sugestao=f"seção com I_z ≥ {i_ajuste:g} A ou {nome} menor, se I_b permitir"))
    if i_2 > fator_iz * capacidade_a:
        avisos.append(Mensagem(Nivel.ERRO, f"I_2 = {fator:g} × {i_ajuste:g} = {i_2:.1f} A > {fator_iz:g} × I_z = "
                                           f"{fator_iz * capacidade_a:.1f} A (condição 2)", ITEM,
                               sugestao=f"seção com I_z ≥ {i_2 / fator_iz:.1f} A ou dispositivo com I_2 menor"))
    memoria = {"I_b_a": corrente_projeto_a, "I_n_a": corrente_nominal_a, "I_r_a": corrente_regulagem_a,
               "corrente_ajuste": nome, "I_z_a": capacidade_a, "fator_I2": fator, "fonte_I2": fonte, "I_2_a": i_2,
               "limite_I2_a": fator_iz * capacidade_a,
               "I_ajuste_maximo_a": min(capacidade_a, fator_iz * capacidade_a / fator),
               "formula": f"I_b ≤ {nome} ≤ I_z ; I_2 = k₂ × {nome} ≤ {fator_iz:g} × I_z"}
    return ResultadoCriterio(i_2, "sobrecarga", ITEM, None, memoria, not avisos, tuple(avisos))
