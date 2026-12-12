"""Resistência e reatância do condutor (Anexo A, A.3 e A.4). Unidades internas: Ω/km, mm, °C.

- R_cc,20 vem da tabela de classe 2 (IEC 60228), nunca de ρ/s (A.3.1).
- R_cc(θ) = R_cc,20 × [1 + α₂₀ (θ − 20)], com θ = temperatura máxima de serviço da isolação (Tabela 35),
  ou θ_real = θ_amb + (θ_op − θ_amb)(I_b/I_z)² como opção avançada, não conservadora (A.3.2).
- Efeito pelicular y_s (IEC 60287-1-1) aplicado a partir da seção indicada nos dados (240 mm²); até 185 mm²
  a diferença é menor que a dispersão de fabricação (A.3.5). O efeito de proximidade y_p exige o diâmetro do
  condutor, que os dados não têm: não é calculado e o relatório registra isso.
- X_L de catálogo (campo da linha) ou o padrão do arranjo (roteiro 5.6); por DMG como ferramenta (A.4.1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from quadros.modelos import ArranjoCabos, Isolacao, LinhaEletrica
from quadros.nucleo.resultado import ErroEntrada, Mensagem, Nivel

REATANCIA_POR_ARRANJO = {
    ArranjoCabos.TRIFOLIO: "trifolio_em_eletroduto",
    ArranjoCabos.MULTIPOLAR: "cabo_multipolar",
    ArranjoCabos.JUSTAPOSTOS_PLANO: "unipolares_justapostos_plano",
    ArranjoCabos.ESPACADOS_HORIZONTAL: "unipolares_espacados_1_diametro",
    ArranjoCabos.ESPACADOS_VERTICAL: "unipolares_espacados_1_diametro",
}


@dataclass(frozen=True)
class TabelasCondutor:
    resistencia_reatancia: dict[str, Any]
    temperaturas: dict[str, Any]   # Tabela 35


@dataclass(frozen=True)
class Impedancia:
    """R e X por condutor, já divididos pelo número de condutores em paralelo (Ω/km)."""
    resistencia_ohm_km: float
    reatancia_ohm_km: float
    memoria: dict[str, Any]
    avisos: tuple[Mensagem, ...] = field(default_factory=tuple)


def temperatura_operacao(isolacao: Isolacao, t35: dict[str, Any]) -> float:
    chave = "PVC_ate_300" if isolacao == Isolacao.PVC else "EPR"
    return float(t35["valores"][chave]["servico_continuo"])


def temperatura_real(theta_amb: float, theta_op: float, corrente_a: float, capacidade_a: float) -> float:
    """θ_real = θ_amb + (θ_op − θ_amb) × (I_b / I_z)²  (A.3.2)."""
    return theta_amb + (theta_op - theta_amb) * (corrente_a / capacidade_a) ** 2


def resistencia_cc(secao_mm2: float, theta_c: float, trr: dict[str, Any]) -> float:
    chave = format(float(secao_mm2), "g")
    if chave not in trr["r_cc_20_ohm_km"]:
        raise ErroEntrada(f"seção {secao_mm2:g} mm² sem R_cc,20 na tabela (fora das seções comerciais)")
    r20 = trr["r_cc_20_ohm_km"][chave]
    return r20 * (1 + trr["alfa_cobre_20c"] * (theta_c - trr["temperatura_referencia_c"]))


def efeito_pelicular(r_cc_theta_ohm_km: float, trr: dict[str, Any]) -> float:
    """y_s = x_s⁴ / (192 + 0,8 x_s⁴), x_s² = (8π f / R′) × 10⁻⁷ × k_s, R′ em Ω/m (A.3.3)."""
    ep = trr["efeito_pelicular_proximidade"]
    r_linha_ohm_m = r_cc_theta_ohm_km / 1000
    xs2 = 8 * math.pi * trr["frequencia_hz"] / r_linha_ohm_m * 1e-7 * ep["ks_redondo_encordoado"]
    if math.sqrt(xs2) > 2.8:
        raise ErroEntrada(f"x_s = {math.sqrt(xs2):.2f} > 2,8: fora da validade da fórmula de y_s (IEC 60287-1-1)")
    xs4 = xs2 ** 2
    return xs4 / (192 + 0.8 * xs4)


def resistencia_ca(secao_mm2: float, theta_c: float, trr: dict[str, Any]) -> tuple[float, dict[str, Any],
                                                                                  list[Mensagem]]:
    """R_ca = R_cc(θ) × (1 + y_s) — y_s só a partir da seção dos dados; y_p não calculado (sem d_c)."""
    r_cc = resistencia_cc(secao_mm2, theta_c, trr)
    a_partir = trr["efeito_pelicular_proximidade"]["secao_a_partir_da_qual_considerar_mm2"]
    avisos: list[Mensagem] = []
    if secao_mm2 >= a_partir:
        y_s = efeito_pelicular(r_cc, trr)
        avisos.append(Mensagem(Nivel.INFO, f"{secao_mm2:g} mm²: R_ca estimada com efeito pelicular (y_s = {y_s:.4f}); "
                                           "efeito de proximidade não calculado por falta do diâmetro do condutor — "
                                           "prefira o R_ca de catálogo (Anexo A, A.3.5)"))
    else:
        y_s = 0.0
    memoria = {"R_cc_20_ohm_km": trr["r_cc_20_ohm_km"][format(float(secao_mm2), "g")], "theta_c": theta_c,
               "R_cc_theta_ohm_km": r_cc, "y_s": y_s, "y_p": None, "R_ca_ohm_km": r_cc * (1 + y_s)}
    return r_cc * (1 + y_s), memoria, avisos


def reatancia_por_dmg(dmg_mm: float, raio_mm: float, trr: dict[str, Any]) -> float:
    """X_L = 2π f × [0,05 + 0,2 ln(DMG/r)] × 10⁻³  (A.4.1)."""
    ind = trr["indutancia"]
    l_mh_km = ind["interna_mh_km"] + ind["coeficiente_log_mh_km"] * math.log(dmg_mm / raio_mm)
    return 2 * math.pi * trr["frequencia_hz"] * l_mh_km * 1e-3


def reatancia(linha: LinhaEletrica, trr: dict[str, Any]) -> tuple[float, str, list[Mensagem]]:
    if linha.reatancia_ohm_km is not None:
        return linha.reatancia_ohm_km, "catálogo (informada na linha)", []
    chave = REATANCIA_POR_ARRANJO[linha.arranjo]
    avisos = []
    if linha.arranjo in (ArranjoCabos.ESPACADOS_HORIZONTAL, ArranjoCabos.ESPACADOS_VERTICAL):
        avisos.append(Mensagem(Nivel.INFO, "X_L padrão de cabos espaçados assume espaçamento de 1 diâmetro; com "
                                           "espaçamento maior a reatância cresce (A.4.2) — informe a de catálogo"))
    return trr["reatancia_padrao_ohm_km"][chave], f"padrão do arranjo ({chave})", avisos


def impedancia(linha: LinhaEletrica, secao_mm2: float, theta_c: float, tab: TabelasCondutor) -> Impedancia:
    trr = tab.resistencia_reatancia
    r, mem_r, avisos = resistencia_ca(secao_mm2, theta_c, trr)
    x, origem_x, av_x = reatancia(linha, trr)
    n = linha.condutores_paralelo
    memoria = dict(mem_r, X_L_ohm_km=x, origem_X_L=origem_x, condutores_paralelo=n,
                   R_equivalente_ohm_km=r / n, X_equivalente_ohm_km=x / n)
    return Impedancia(r / n, x / n, memoria, tuple(avisos + av_x))
