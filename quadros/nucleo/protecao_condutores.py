"""Proteção contra choques por seccionamento automático — NBR 5410:2004, 5.1.2.2.4; Anexo A, A.8.

Esquema TN:  Z_s × I_a ≤ U_o, com Z_s = laço da fonte + L × (fase + PE), somado vetorialmente.
- Sem impedância da fonte: método convencional (80% de U_o sobre o laço do cabo), declarado no relatório.
- I_a: corrente que garante o seccionamento no tempo da Tabela 25 (circuito terminal) ou em 5 s (distribuição).
  Para disjuntor, o disparo magnético garantido; fusível gG e caixa moldada sem ajuste dependem de curva/ajuste
  não informados → "não verificado", com o valor que a proteção precisa atingir.
- Esquemas TT e IT exigem eletrodo/DR ou a análise de primeira falta: fora desta versão (INFO).
"""

from __future__ import annotations

import math
from typing import Any

from quadros.modelos import EsquemaAterramento, LinhaEletrica, SistemaTensao, SituacaoChoque, TipoDispositivo
from quadros.nucleo.condutor import TabelasCondutor
from quadros.nucleo.curto_circuito import ImpedanciaFonte, condutores, disparo_magnetico
from quadros.nucleo.resultado import ErroEntrada, Mensagem, Nivel, ResultadoCriterio

ITEM = "NBR 5410:2004, 5.1.2.2.4"


def tempo_seccionamento(u_o: float, situacao: SituacaoChoque, terminal: bool, t25: dict[str, Any]
                        ) -> tuple[float, str]:
    if not terminal:
        return t25["circuitos_de_distribuicao_s"], "circuito de distribuição (até 5 s)"
    for linha in t25["valores"]:
        if u_o in linha["uo_v"]:
            return linha[situacao.value], f"Tabela 25, U_o = {u_o:g} V, {situacao.value.replace('_', ' ')}"
    raise ErroEntrada(f"U_o = {u_o:g} V não consta da Tabela 25")


def laco_de_falta(linha: LinhaEletrica, *, sistema: SistemaTensao, fonte: ImpedanciaFonte | None, secao_fase: float,
                  secao_pe: float, tab: TabelasCondutor, fracao_convencional: float) -> dict[str, Any]:
    """Z_s e I_falta no fim do trecho (A.8)."""
    c = condutores(linha, secao_fase=secao_fase, secao_neutro=None, secao_pe=secao_pe, tab=tab)
    l_km = linha.comprimento_m / 1000
    u_o = sistema.tensao_fase
    r_cabo = l_km * (c.r_fase + c.r_pe)
    x_cabo = l_km * (c.x_fase + c.x_retorno)
    if fonte is None:
        i = fracao_convencional * u_o / r_cabo
        return {"metodo": f"convencional ({100 * fracao_convencional:g}% de U_o; impedância da fonte desconhecida)", "fracao_convencional": fracao_convencional, "R_cabo_ohm": r_cabo,
                "X_cabo_ohm": x_cabo, "Z_s_ohm": None, "I_falta_a": i, "U_o_v": u_o, "condutores": c.memoria,
                "formula": "I_falta ≈ 0,8 × U_o / [L × (R_fase + R_PE)]"}
    r = fonte.r_laco_ohm + r_cabo
    x = fonte.x_laco_ohm + x_cabo
    if fonte.angulo_conhecido:
        z = math.hypot(r, x)
    else:
        z = math.hypot(fonte.r_laco_ohm, fonte.x_laco_ohm) + math.hypot(r_cabo, x_cabo)
    return {"metodo": f"laço completo ({fonte.origem})" + ("" if fonte.angulo_conhecido else ", soma de módulos"),
            "R_laco_ohm": r, "X_laco_ohm": x, "R_cabo_ohm": r_cabo, "X_cabo_ohm": x_cabo, "Z_s_ohm": z,
            "I_falta_a": u_o / z, "U_o_v": u_o, "condutores": c.memoria,
            "formula": "Z_s = √[(R_fonte + L(R_f + R_PE))² + (X_fonte + L(X_f + X_PE))²] ; I_falta = U_o / Z_s"}


def protecao_choque(linha: LinhaEletrica, *, sistema: SistemaTensao, esquema: EsquemaAterramento,
                    fonte: ImpedanciaFonte | None, secao_fase: float, secao_pe: float | None, corrente_nominal_a: float,
                    terminal: bool, situacao: SituacaoChoque, t25: dict[str, Any], tdisp: dict[str, Any],
                    tab: TabelasCondutor) -> ResultadoCriterio:
    """Valor = corrente de falta fase-PE no fim do trecho (A)."""
    if esquema in (EsquemaAterramento.TT, EsquemaAterramento.IT):
        return ResultadoCriterio(None, "protecao_choque", ITEM, None, {"esquema": esquema.value}, True,
                                 (Mensagem(Nivel.INFO, f"esquema {esquema.value}: seccionamento automático depende de "
                                                       "eletrodo de aterramento/DR (TT) ou da análise de primeira e "
                                                       "segunda falta (IT) — fora desta versão"),), verificado=False)
    if secao_pe is None:
        return ResultadoCriterio(None, "protecao_choque", ITEM, None, {}, True,
                                 (Mensagem(Nivel.INFO, "seção do PE não definida: laço de falta não verificado"),),
                                 verificado=False)
    laco = laco_de_falta(linha, sistema=sistema, fonte=fonte, secao_fase=secao_fase, secao_pe=secao_pe, tab=tab,
                         fracao_convencional=t25["metodo_convencional"]["fracao_uo"])
    t_max, origem_t = tempo_seccionamento(sistema.tensao_fase, situacao, terminal, t25)
    i_a, origem_ia = disparo_magnetico(linha, corrente_nominal_a, tdisp)
    i_f = laco["I_falta_a"]
    memoria = {**laco, "esquema": esquema.value, "terminal": terminal, "tempo_maximo_s": t_max,
               "origem_tempo": origem_t, "I_a_a": i_a, "origem_I_a": origem_ia, "I_n_a": corrente_nominal_a,
               "multiplo_disponivel": i_f / corrente_nominal_a}
    avisos: list[Mensagem] = []
    if fonte is None:
        avisos.append(Mensagem(Nivel.INFO, "Z_montante não informada → laço de falta parcial: método convencional "
                                           "(80% de U_o), premissa conservadora na maioria dos casos, não em todos"))
    if i_a is None:
        if linha.dispositivo == TipoDispositivo.DISJUNTOR_IEC_60947_2:
            texto = (f"{origem_ia}: I_falta = {i_f:.0f} A = {i_f / corrente_nominal_a:.1f} × I_n; ajuste o disparo "
                     f"magnético em no máximo esse múltiplo para seccionar em {t_max:g} s")
        else:
            texto = f"{origem_ia}: confirme que I_falta = {i_f:.0f} A funde o fusível em até {t_max:g} s"
        avisos.append(Mensagem(Nivel.INFO, texto, ITEM))
        return ResultadoCriterio(i_f, "protecao_choque", ITEM, "Tabela 25", memoria, True, tuple(avisos),
                                 verificado=False)
    aprovado = True
    if i_f < i_a:
        texto = (f"I_falta = {i_f:.0f} A < I_a = {i_a:.0f} A ({origem_ia}): o seccionamento em {t_max:g} s não está "
                 "garantido pelo disparo magnético")
        if terminal:
            aprovado = False
            avisos.append(Mensagem(Nivel.ERRO, texto, ITEM,
                                   sugestao="curva de disparo mais baixa (B), PE/fase maior, circuito mais curto ou "
                                            "dispositivo DR"))
        else:
            avisos.append(Mensagem(Nivel.AVISO, texto + " — confirme na curva térmica que atua em até 5 s", ITEM))
    return ResultadoCriterio(i_f, "protecao_choque", ITEM, "Tabela 25", memoria, aprovado, tuple(avisos))
