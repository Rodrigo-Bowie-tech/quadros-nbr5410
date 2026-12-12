"""Potência, fator de potência e corrente de projeto (Fase 2).

Formulação: Anexo A, A.2.
- Cada carga carrega o próprio FP e rendimento (roteiro 6.1; corrige o defeito 8.6).
- O FP resultante vem da composição vetorial: somam-se P e Q separadamente (A.2.2).
  A soma direta das potências aparentes fica só como comparação na memória.
  (O roteiro 6.1 escreve FP = ΣP / ΣS aritmético; vale o Anexo A, conforme a regra do próprio roteiro.)
- A corrente usa sempre a tensão do sistema do quadro (corrige o defeito 8.4).
- Nenhum arredondamento intermediário.

Funções puras: recebem modelos e números, devolvem `ResultadoCriterio`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from quadros.modelos import Carga, Circuito, SistemaTensao
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_CORRENTE = "NBR 5410:2004, 6.2.5 e Anexo A, A.2.1"
ITEM_POTENCIA = "Anexo A, A.2.2 a A.2.4"


@dataclass(frozen=True)
class Potencias:
    """Potência ativa P (W) e reativa Q (var) de um conjunto de cargas; S e FP derivados."""
    ativa_w: float
    reativa_var: float

    @property
    def aparente_va(self) -> float:
        return math.hypot(self.ativa_w, self.reativa_var)

    @property
    def fator_potencia(self) -> float | None:
        s = self.aparente_va
        return self.ativa_w / s if s > 0 else None

    def __add__(self, outra: "Potencias") -> "Potencias":
        return Potencias(self.ativa_w + outra.ativa_w, self.reativa_var + outra.reativa_var)

    def escalar(self, fator: float) -> "Potencias":
        return Potencias(self.ativa_w * fator, self.reativa_var * fator)

    @staticmethod
    def de_aparente(aparente_va: float, fator_potencia: float) -> "Potencias":
        return Potencias(aparente_va * fator_potencia,
                         aparente_va * math.sin(math.acos(fator_potencia)))


ZERO = Potencias(0.0, 0.0)


def potencia_carga(carga: Carga) -> Potencias:
    """P absorvida da rede = P × quantidade / η; Q = P_abs × tan(arccos FP)  (A.2.1–A.2.3).

    Para motor, `potencia_w` é a potência no eixo; o rendimento a converte em potência absorvida.
    """
    p_abs = carga.potencia_w * carga.quantidade / carga.rendimento
    return Potencias(p_abs, p_abs * math.tan(math.acos(carga.fator_potencia)))


def composicao_vetorial(parcelas: Iterable[Potencias]) -> Potencias:
    total = ZERO
    for p in parcelas:
        total = total + p
    return total


def tensao_referencia(polos: int, sistema: SistemaTensao) -> tuple[float, str]:
    """Tensão usada na corrente e na queda: fase no monofásico, linha no bifásico e no trifásico."""
    if polos == 1:
        return sistema.tensao_fase, "fase"
    return sistema.tensao_linha, "linha"


def corrente_projeto(aparente_va: float, polos: int, sistema: SistemaTensao) -> ResultadoCriterio:
    """I_b pelos três arranjos de polos (A.2.1)."""
    tensao, tipo = tensao_referencia(polos, sistema)
    if polos == 3:
        divisor, formula = math.sqrt(3) * tensao, "I_b = S / (√3 × V_linha)"
    else:
        divisor, formula = tensao, "I_b = S / V_fase" if polos == 1 else "I_b = S / V_linha"
    i_b = aparente_va / divisor
    return ResultadoCriterio(
        valor=i_b, criterio="corrente_de_projeto", item_norma=ITEM_CORRENTE, tabela=None,
        memoria={"formula": formula, "S_va": aparente_va, "polos": polos, "sistema": sistema.value,
                 "tensao_v": tensao, "tensao_tipo": tipo, "divisor": divisor, "I_b_a": i_b},
        aprovado=True)


def _tensao_da_carga_compativel(carga: Carga, tensao_circuito: float, tolerancia_pct: float) -> bool:
    if carga.tensao_nominal_v is None:
        return True
    return abs(carga.tensao_nominal_v - tensao_circuito) <= tensao_circuito * tolerancia_pct / 100


def potencia_circuito(circuito: Circuito, sistema: SistemaTensao, *, tolerancia_tensao_pct: float,
                      potencia_quadro_jusante: Potencias | None = None) -> ResultadoCriterio:
    """S, FP resultante e S de projeto (com fator de demanda) de um circuito.

    `potencia_quadro_jusante`: demanda do quadro alimentado por este circuito (vem da Fase 7).
    O valor do resultado é a potência aparente de projeto, em VA.
    """
    avisos: list[Mensagem] = []
    tensao, _ = tensao_referencia(circuito.polos, sistema)
    linhas, parcelas, soma_aritmetica = [], [], 0.0

    for carga in circuito.cargas:
        p = potencia_carga(carga)
        parcelas.append(p)
        soma_aritmetica += p.aparente_va
        linhas.append({"descricao": carga.descricao, "tipo": carga.tipo.value, "quantidade": carga.quantidade,
                       "potencia_unitaria_w": carga.potencia_w, "fator_potencia": carga.fator_potencia,
                       "fp_presumido": carga.fator_potencia_presumido, "rendimento": carga.rendimento,
                       "P_w": p.ativa_w, "Q_var": p.reativa_var, "S_va": p.aparente_va})
        if not _tensao_da_carga_compativel(carga, tensao, tolerancia_tensao_pct):
            avisos.append(Mensagem(
                Nivel.AVISO,
                f"carga '{carga.descricao}' tem tensão nominal {carga.tensao_nominal_v:g} V, mas o circuito de "
                f"{circuito.polos} polo(s) em {sistema.value} a alimenta em {tensao:g} V"))

    if circuito.quadro_alimentado is not None:
        if potencia_quadro_jusante is None:
            avisos.append(Mensagem(Nivel.INFO, f"demanda do quadro {circuito.quadro_alimentado} ainda não "
                                               "calculada: potência do circuito não determinada"))
        else:
            if circuito.fator_demanda < 1:
                avisos.append(Mensagem(
                    Nivel.AVISO, f"fator de demanda {circuito.fator_demanda:g} aplicado sobre a demanda do quadro "
                                 f"{circuito.quadro_alimentado}, que já tem os fatores dele: o mesmo grupo de "
                                 "cargas recebe FD duas vezes", "Anexo A, A.2.4"))
            parcelas.append(potencia_quadro_jusante)
            soma_aritmetica += potencia_quadro_jusante.aparente_va
            linhas.append({"descricao": f"demanda do quadro {circuito.quadro_alimentado}", "tipo": "quadro",
                           "P_w": potencia_quadro_jusante.ativa_w, "Q_var": potencia_quadro_jusante.reativa_var,
                           "S_va": potencia_quadro_jusante.aparente_va})

    instalada = composicao_vetorial(parcelas)
    projeto = instalada.escalar(circuito.fator_demanda)

    presumidos = [c.descricao for c in circuito.cargas if c.fator_potencia_presumido]
    if presumidos:
        avisos.append(Mensagem(Nivel.INFO, f"FP presumido (não informado pelo equipamento) em: "
                                           f"{', '.join(presumidos)}"))
    if circuito.reserva and not parcelas:
        avisos.append(Mensagem(Nivel.INFO, "circuito reserva sem carga: a reserva entra na demanda do quadro "
                                           "(roteiro 6.11)"))
    if circuito.polos == 2 and circuito.tem_neutro:
        avisos.append(Mensagem(
            Nivel.INFO, "circuito 2F+N calculado como carga entre fases (I_b = S / V_linha), conservador; "
                        "se as cargas forem fase-neutro repartidas, a corrente real é menor"))

    memoria = {
        "cargas": linhas,
        "P_instalada_w": instalada.ativa_w,
        "Q_instalada_var": instalada.reativa_var,
        "S_instalada_va": instalada.aparente_va,
        "FP_resultante": instalada.fator_potencia,
        "S_soma_aritmetica_va": soma_aritmetica,
        "superestimativa_soma_aritmetica_pct": (
            100 * (soma_aritmetica / instalada.aparente_va - 1) if instalada.aparente_va > 0 else None),
        "fator_demanda": circuito.fator_demanda,
        "P_projeto_w": projeto.ativa_w,
        "Q_projeto_var": projeto.reativa_var,
        "S_projeto_va": projeto.aparente_va,
        "formula": "P = Σ P_i·n_i/η_i ; Q = Σ P_abs,i·tan(arccos FP_i) ; S = √(P²+Q²) ; S_projeto = S × FD",
    }
    return ResultadoCriterio(valor=projeto.aparente_va, criterio="potencia_do_circuito", item_norma=ITEM_POTENCIA,
                             tabela=None, memoria=memoria, aprovado=True, avisos=tuple(avisos))


def potencias_de_projeto(resultado: ResultadoCriterio) -> Potencias:
    """Recupera (P, Q) de projeto de um resultado de `potencia_circuito`, para agregar no quadro."""
    return Potencias(resultado.memoria["P_projeto_w"], resultado.memoria["Q_projeto_var"])


def calcular_circuito(circuito: Circuito, sistema: SistemaTensao, *, tolerancia_tensao_pct: float,
                      potencia_quadro_jusante: Potencias | None = None) -> tuple[ResultadoCriterio,
                                                                                 ResultadoCriterio]:
    """Potência e corrente de projeto de um circuito, em sequência."""
    pot = potencia_circuito(circuito, sistema, tolerancia_tensao_pct=tolerancia_tensao_pct,
                            potencia_quadro_jusante=potencia_quadro_jusante)
    corr = corrente_projeto(pot.valor, circuito.polos, sistema)
    return pot, corr
