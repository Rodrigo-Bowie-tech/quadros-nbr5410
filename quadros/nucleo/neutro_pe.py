"""Condutor neutro e condutor de proteção — NBR 5410:2004, 6.2.6.2 (Tabela 48) e 6.4.3.1 (Tabela 58).

Dimensionados por circuito, a partir da seção de fase do próprio circuito (corrige o defeito 8.3).
"""

from __future__ import annotations

from typing import Any

from quadros.modelos import LinhaEletrica
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_NEUTRO = "NBR 5410:2004, 6.2.6.2"
ITEM_PE = "NBR 5410:2004, 6.4.3.1"


def _chave(s: float) -> str:
    return format(float(s), "g")


def secao_neutro(linha: LinhaEletrica, *, secao_fase: float, polos: int, tem_neutro: bool, t48: dict[str, Any],
                 t46: dict[str, Any], secao_imposta_mm2: float | None = None) -> ResultadoCriterio:
    """Valor = seção do neutro (mm²), ou None se o circuito não tem neutro."""
    tdh = linha.tdh_terceira_harmonica_pct
    lim15 = t46["neutro_carregado"]["tdh_terceira_limite_pct"]
    lim33 = t46["neutro_dimensiona"]["tdh_terceira_limite_pct"]
    regras = t48["regras_harmonicas"]
    avisos: list[Mensagem] = []
    memoria: dict[str, Any] = {"secao_fase_mm2": secao_fase, "polos": polos, "tdh3_pct": tdh}
    if not tem_neutro:
        memoria["regra"] = "circuito sem neutro"
        return ResultadoCriterio(None, "neutro", ITEM_NEUTRO, None, memoria, True)

    secao, regra, tabela = secao_fase, None, None
    if polos == 1:
        regra = regras["monofasico"]
    elif polos == 2:
        regra = regras["duas_fases_e_neutro"]
        if tdh > lim33:
            avisos.append(Mensagem(Nivel.AVISO, f"2F+N com TDH₃ = {tdh:g}% > {lim33}%: o neutro pode precisar ser maior "
                                                "que a fase — dimensione pela corrente de neutro (Anexo F)", ITEM_NEUTRO))
    elif tdh > lim33:
        regra = regras["tdh_acima_33"] + " — a seção de fase já foi escolhida por I_N (ampacidade)"
    elif tdh > lim15:
        regra = regras["tdh_acima_15_ate_33"]
    elif secao_fase <= t48["igual_a_fase_ate_mm2"]:
        regra = f"fase ≤ {t48['igual_a_fase_ate_mm2']} mm²: neutro igual à fase (Tabela 48)"
    elif _chave(secao_fase) not in t48["reducao_permitida"]:
        regra = "Tabela 48 vai até 400 mm²: sem redução (a extensão da planilha não é normativa)"
        avisos.append(Mensagem(Nivel.INFO, f"fase de {secao_fase:g} mm² acima da Tabela 48: neutro igual à fase"))
    elif not linha.permitir_neutro_reduzido:
        regra = "redução não permitida pelo projetista (circuito desequilibrado ou neutro sem proteção)"
    else:
        secao = float(t48["reducao_permitida"][_chave(secao_fase)])
        regra, tabela = "redução da Tabela 48", "Tabela 48"
        avisos.append(Mensagem(Nivel.INFO, "neutro reduzido: premissas declaradas — circuito equilibrado em serviço "
                                           f"normal, TDH₃ ≤ {lim15}% e neutro protegido contra sobrecorrentes",
                               "NBR 5410:2004, 6.2.6.2.6"))
    memoria.update({"regra": regra, "secao_neutro_mm2": secao})

    aprovado = True
    if secao_imposta_mm2 is not None:
        memoria["secao_imposta_mm2"] = secao_imposta_mm2
        if secao_imposta_mm2 < secao_fase and tdh > lim15:
            aprovado = False
            avisos.append(Mensagem(Nivel.ERRO, f"neutro reduzido ({secao_imposta_mm2:g} mm²) com TDH₃ = {tdh:g}% > "
                                               f"{lim15}%", "NBR 5410:2004, 6.2.6.2.3",
                                   sugestao=f"neutro com a seção da fase ({secao_fase:g} mm²) ou maior"))
        elif secao_imposta_mm2 < secao:
            aprovado = False
            avisos.append(Mensagem(Nivel.ERRO, f"neutro de {secao_imposta_mm2:g} mm² abaixo do mínimo de {secao:g} mm² "
                                               f"({regra})", ITEM_NEUTRO, sugestao=f"neutro de {secao:g} mm² ou maior"))
        secao = secao_imposta_mm2
    return ResultadoCriterio(secao, "neutro", ITEM_NEUTRO, tabela, memoria, aprovado, tuple(avisos))


def secao_pe(linha: LinhaEletrica, *, secao_fase: float, t58: dict[str, Any], secoes: list[float],
             secao_minima_curto_mm2: float | None = None) -> ResultadoCriterio:
    """PE pela Tabela 58 (6.4.3.1.3), com o mínimo de 6.4.3.1.4 fora do conduto e, se informada, a exigência da
    equação adiabática (6.4.3.1.2). Valor = seção do PE (mm²)."""
    avisos: list[Mensagem] = []
    pela_tabela = float(t58["pe_por_fase_mm2"][_chave(secao_fase)])
    memoria: dict[str, Any] = {"secao_fase_mm2": secao_fase, "pe_tabela_58_mm2": pela_tabela,
                               "pe_enfeixado": linha.pe_enfeixado}
    exigencias = [(pela_tabela, "Tabela 58")]
    if any(e["fase_mm2"] == _chave(secao_fase) for e in t58["empates"]):
        avisos.append(Mensagem(Nivel.INFO, f"S/2 = {secao_fase / 2:g} mm² equidistante de duas seções padronizadas: "
                                           f"adotada a maior ({pela_tabela:g} mm²)", ITEM_PE))
    if not linha.pe_enfeixado:
        minimos = t58["minimo_fora_do_conduto_mm2"]
        if linha.pe_protecao_mecanica is None:
            minimo = minimos["sem_protecao_mecanica"]
            avisos.append(Mensagem(Nivel.INFO, "PE fora do conduto das fases sem informação de proteção mecânica: "
                                               f"aplicado o mínimo sem proteção ({minimo:g} mm²)"))
        else:
            minimo = minimos["com_protecao_mecanica" if linha.pe_protecao_mecanica else "sem_protecao_mecanica"]
        exigencias.append((float(minimo), t58["item_minimo_fora_do_conduto"]))
        memoria["minimo_fora_do_conduto_mm2"] = minimo
    if secao_minima_curto_mm2 is not None:
        comercial = next((s for s in secoes if s >= secao_minima_curto_mm2), None)
        memoria["pe_curto_mm2"] = secao_minima_curto_mm2
        if comercial is None:
            avisos.append(Mensagem(Nivel.ERRO, f"nenhuma seção comercial atende os {secao_minima_curto_mm2:.1f} mm² que a "
                                               "solicitação térmica do PE exige", "NBR 5410:2004, 6.4.3.1.2",
                                   sugestao="dispositivo que atue mais rápido (menor tempo de interrupção) ou PE "
                                            "em mais de um condutor"))
        else:
            exigencias.append((comercial, "equação adiabática (6.4.3.1.2)"))
    secao, origem = max(exigencias)
    if secao > pela_tabela and origem.startswith("equação"):
        avisos.append(Mensagem(Nivel.AVISO, f"a Tabela 58 dá {pela_tabela:g} mm², mas a solicitação térmica do PE exige "
                                            f"{secao_minima_curto_mm2:.1f} mm²: adotado {secao:g} mm²", ITEM_PE))
    memoria.update({"secao_pe_mm2": secao, "criterio_dominante": origem,
                    "exigencias": [{"secao_mm2": s, "origem": o} for s, o in exigencias]})
    return ResultadoCriterio(secao, "condutor_de_protecao", ITEM_PE, "Tabela 58", memoria, not any(
        m.nivel == Nivel.ERRO for m in avisos), tuple(avisos))
