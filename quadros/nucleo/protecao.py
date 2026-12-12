"""Seleção da corrente nominal do dispositivo de proteção (roteiro 6.6, primeira parte).

Regra normativa: I_b ≤ I_n (NBR 5410:2004, 5.3.4.1, condição 1). A verificação I_n ≤ I_z fica em
`ampacidade.py` e a condição de I_2 em `sobrecarga.py` (Fase 5).

O piso por tipo de circuito (16 A iluminação, 20 A TUG, 25 A ar-condicionado) é critério de projeto
da planilha, não da norma: só entra se `ConfiguracaoProjeto.aplicar_piso_disjuntor_por_tipo` = True.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from quadros.modelos import ConfiguracaoProjeto, TipoCarga, TipoDispositivo
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_SELECAO = "NBR 5410:2004, 5.3.4.1 (I_b ≤ I_n)"


def serie_do_dispositivo(dispositivo: TipoDispositivo, disjuntores: dict[str, Any],
                         dispositivos: dict[str, Any]) -> tuple[list[float], str]:
    """Correntes nominais disponíveis para o tipo de dispositivo, e a fonte da série."""
    if dispositivo == TipoDispositivo.FUSIVEL_GG:
        gg = dispositivos["dispositivos"]["fusivel_gg"]
        return sorted(float(v) for v in gg["serie_nominal_a"]), gg["fonte_serie"]
    serie = disjuntores["serie"]
    if dispositivo == TipoDispositivo.DISJUNTOR_NBR_NM_60898:
        valores = [d["nominal_a"] for d in serie if d["tipo"] == dispositivo.value]
    else:  # caixa moldada: a planilha só lista acima de 125 A, mas o tipo existe em toda a faixa
        valores = [d["nominal_a"] for d in serie]
    return sorted(float(v) for v in valores), f"{disjuntores['tabela']} ({disjuntores['fonte']['planilha']})"


def piso_por_tipo(tipos_carga: Iterable[TipoCarga], config: ConfiguracaoProjeto) -> float | None:
    if not config.aplicar_piso_disjuntor_por_tipo:
        return None
    pisos = [config.piso_disjuntor_a[t] for t in set(tipos_carga) if t in config.piso_disjuntor_a]
    return max(pisos) if pisos else None


def selecionar_corrente_nominal(corrente_projeto_a: float, dispositivo: TipoDispositivo,
                                serie: Sequence[float], fonte_serie: str, *,
                                corrente_imposta_a: float | None = None,
                                corrente_regulagem_a: float | None = None,
                                piso_a: float | None = None,
                                folga_piso_aviso_pct: float = 25.0) -> ResultadoCriterio:
    """Menor I_n da série com I_n ≥ I_b (e ≥ piso, se houver); ou confere a I_n imposta pelo usuário.

    Com regulagem I_r (unidade térmica ajustável), I_b é comparada a I_r (Anexo A, A.9).
    O valor do resultado é a I_n adotada (A), ou None se nenhuma da série atende.
    """
    avisos: list[Mensagem] = []
    i_b = corrente_projeto_a
    memoria: dict[str, Any] = {"I_b_a": i_b, "dispositivo": dispositivo.value, "serie": list(serie),
                               "fonte_serie": fonte_serie, "piso_a": piso_a, "I_r_a": corrente_regulagem_a}

    if corrente_imposta_a is not None:
        i_n, origem = corrente_imposta_a, "imposta pelo usuário"
        if corrente_imposta_a not in serie:
            avisos.append(Mensagem(Nivel.AVISO, f"I_n = {corrente_imposta_a:g} A não consta da série de "
                                                f"{dispositivo.value}; confira o catálogo"))
    else:
        alvo = max(i_b, piso_a or 0.0, corrente_regulagem_a or 0.0)
        candidatos = [v for v in serie if v >= alvo]
        if not candidatos:
            memoria["alvo_a"] = alvo
            return ResultadoCriterio(
                valor=None, criterio="corrente_nominal_protecao", item_norma=ITEM_SELECAO, tabela=fonte_serie,
                memoria=memoria, aprovado=False,
                avisos=(Mensagem(Nivel.ERRO, f"nenhuma corrente nominal da série de {dispositivo.value} atende "
                                             f"{alvo:.1f} A (máximo {max(serie):g} A)", ITEM_SELECAO,
                                 sugestao="troque o tipo de dispositivo (ex.: caixa moldada) ou divida a carga em "
                                          "mais circuitos"),))
        i_n, origem = candidatos[0], "selecionada da série"
        memoria["alvo_a"] = alvo
        if piso_a is not None and piso_a > i_b:
            sem_piso = next(v for v in serie if v >= max(i_b, corrente_regulagem_a or 0.0))
            memoria["I_n_sem_piso_a"] = sem_piso
            if i_n > i_b * (1 + folga_piso_aviso_pct / 100):
                avisos.append(Mensagem(
                    Nivel.AVISO, f"piso de {piso_a:g} A (critério de projeto) elevou I_n para {i_n:g} A, "
                                 f"{100 * (i_n / i_b - 1):.0f}% acima de I_b = {i_b:.2f} A "
                                 f"(sem o piso seria {sem_piso:g} A)"))

    i_comparada = corrente_regulagem_a if corrente_regulagem_a is not None else i_n
    aprovado = i_b <= i_comparada
    if not aprovado:
        nome = "I_r" if corrente_regulagem_a is not None else "I_n"
        avisos.append(Mensagem(Nivel.ERRO, f"I_b = {i_b:.2f} A > {nome} = {i_comparada:g} A: proteção "
                                           "subdimensionada", ITEM_SELECAO,
                               sugestao=f"{nome} de pelo menos {i_b:.1f} A (e confira I_z do condutor)"))
    memoria.update({"I_n_a": i_n, "origem": origem, "corrente_comparada_a": i_comparada,
                    "folga_pct": 100 * (i_comparada / i_b - 1) if i_b > 0 else None})
    return ResultadoCriterio(valor=i_n, criterio="corrente_nominal_protecao", item_norma=ITEM_SELECAO,
                             tabela=fonte_serie, memoria=memoria, aprovado=aprovado, avisos=tuple(avisos))
