"""Seção mínima dos condutores — NBR 5410:2004, 6.2.6.1.1, Tabela 47 (cobre, instalações fixas, isolados)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from quadros.modelos import TipoCarga
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM = "NBR 5410:2004, 6.2.6.1.1"


def secao_minima(tipos_carga: Iterable[TipoCarga], t47: dict[str, Any], *,
                 secao_adotada_mm2: float | None = None) -> ResultadoCriterio:
    """Iluminação → 1,5 mm²; força (inclui TUG, TUE, motor, alimentação de quadro) → 2,5 mm².

    Circuito sem cargas (reserva, alimentador) ou misto é classificado como força: o mais exigente.
    Valor = seção mínima (mm²). Com `secao_adotada_mm2`, verifica também.
    """
    classificacao = t47["classificacao_tipo_carga"]
    minimos = t47["instalacoes_fixas_condutores_isolados"]
    tipos = sorted({t.value for t in tipos_carga}) or ["reserva"]
    usos = sorted({classificacao[t] for t in tipos})
    uso = "forca" if "forca" in usos else usos[0]
    minimo = float(minimos[uso]["cobre"])
    memoria = {"tipos_de_carga": tipos, "classificacao": uso, "secao_minima_mm2": minimo,
               "secao_adotada_mm2": secao_adotada_mm2}
    avisos: list[Mensagem] = []
    aprovado = True
    if secao_adotada_mm2 is not None and secao_adotada_mm2 < minimo:
        aprovado = False
        avisos.append(Mensagem(Nivel.ERRO, f"seção {secao_adotada_mm2:g} mm² < mínimo de {minimo:g} mm² para circuito "
                                           f"de {'força' if uso == 'forca' else uso}", ITEM,
                               sugestao=f"seção de pelo menos {minimo:g} mm²"))
    return ResultadoCriterio(minimo, "secao_minima", ITEM, "Tabela 47", memoria, aprovado, tuple(avisos))
