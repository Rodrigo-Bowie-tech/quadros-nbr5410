"""Eletroduto — NBR 5410:2004, 6.2.11.1.6 (ocupação) e 6.2.11.1.7 (trechos e curvas).

- Ocupação pela área externa dos cabos sobre a área INTERNA real do eletroduto (caso 11.5): sem o diâmetro
  interno, ou sem o diâmetro externo de algum cabo, a verificação fica "não verificada".
- O diâmetro externo vem do catálogo informado na linha ou, para unipolares EPR/XLPE 0,6/1 kV, do catálogo
  HEPR da planilha. Para PVC 450/750 V e cabos multipolares não há dado: não se presume.
- Taxa de projeto (ex.: 20% de concessionária) verificada à parte, como AVISO.
"""

from __future__ import annotations

import math
from typing import Any

from quadros.modelos import ArranjoCabos, ConfiguracaoProjeto, Isolacao, LinhaEletrica, TensaoIsolamento
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_OCUPACAO = "NBR 5410:2004, 6.2.11.1.6"
ITEM_TRECHO = "NBR 5410:2004, 6.2.11.1.7"


def _chave(s: float) -> str:
    return format(float(s), "g")


def diametro_cabo(linha: LinhaEletrica, secao: float, catalogo: dict[str, Any]) -> tuple[float | None, str]:
    if linha.diametro_externo_cabos_mm and _chave(secao) in linha.diametro_externo_cabos_mm:
        return linha.diametro_externo_cabos_mm[_chave(secao)], "catálogo informado na linha"
    cabo = catalogo["cabo"]
    compativel = (linha.isolacao == Isolacao.EPR_XLPE and linha.tensao_isolamento == TensaoIsolamento.KV0_6_1
                  and linha.arranjo != ArranjoCabos.MULTIPOLAR)
    if compativel and _chave(secao) in catalogo["itens"]:
        return (catalogo["itens"][_chave(secao)]["diametro_externo_mm"],
                f"{catalogo['titulo']} ({cabo['isolacao']} {cabo['tensao_isolamento']}, fabricante não identificado)")
    return None, (f"sem diâmetro externo para {secao:g} mm² {linha.isolacao.value} {linha.tensao_isolamento.value}"
                  + (" multipolar" if linha.arranjo == ArranjoCabos.MULTIPOLAR else ""))


def cabos_do_circuito(linha: LinhaEletrica, *, polos: int, secao_fase: float, secao_neutro: float | None,
                      secao_pe: float | None, catalogo: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Lista de condutores no eletroduto (fases, neutro, PE enfeixado) × condutores em paralelo."""
    n = linha.condutores_paralelo
    pedidos = [("fase", secao_fase, polos * n)]
    if secao_neutro:
        pedidos.append(("neutro", secao_neutro, n))
    if secao_pe and linha.pe_enfeixado:
        pedidos.append(("PE", secao_pe, n))
    cabos, faltando = [], []
    for funcao, secao, qtd in pedidos:
        d, origem = diametro_cabo(linha, secao, catalogo)
        if d is None:
            faltando.append(origem)
        cabos.append({"funcao": funcao, "secao_mm2": secao, "quantidade": qtd, "diametro_mm": d, "origem": origem})
    return cabos, faltando


def area_circulo(d_mm: float) -> float:
    return math.pi * d_mm ** 2 / 4


def taxa_maxima(n_condutores: int, regras: dict[str, Any]) -> float:
    taxas = regras["taxa_ocupacao_maxima_pct"]
    return taxas["1"] if n_condutores == 1 else taxas["2"] if n_condutores == 2 else taxas["3_ou_mais"]


def ocupacao(cabos: list[dict[str, Any]], diametro_interno_mm: float | None, *, regras: dict[str, Any],
             config: ConfiguracaoProjeto, faltando: list[str] | None = None) -> ResultadoCriterio:
    """Valor = ocupação (%)."""
    faltando = list(faltando or [])
    if diametro_interno_mm is None:
        faltando.append("diâmetro interno do eletroduto não informado (a designação comercial não basta)")
    n = sum(c["quantidade"] for c in cabos)
    memoria: dict[str, Any] = {"cabos": cabos, "n_condutores": n, "diametro_interno_mm": diametro_interno_mm}
    if faltando:
        return ResultadoCriterio(None, "ocupacao_eletroduto", ITEM_OCUPACAO, None, memoria, True,
                                 tuple(Mensagem(Nivel.INFO, f"ocupação não verificada: {f}") for f in faltando),
                                 verificado=False)
    area_cabos = sum(c["quantidade"] * area_circulo(c["diametro_mm"]) for c in cabos)
    area_util = area_circulo(diametro_interno_mm)
    pct = 100 * area_cabos / area_util
    limite = taxa_maxima(n, regras)
    memoria.update({"area_cabos_mm2": area_cabos, "area_interna_mm2": area_util, "ocupacao_pct": pct,
                    "taxa_normativa_pct": limite, "taxa_projeto_pct": config.taxa_ocupacao_projeto_pct,
                    "formula": "ocupação = Σ n·π·Ø_ext²/4 ÷ (π·Ø_int²/4)"})
    avisos: list[Mensagem] = []
    aprovado = pct <= limite
    if not aprovado:
        avisos.append(Mensagem(Nivel.ERRO, f"ocupação {pct:.2f}% > {limite:g}% ({n} condutores)", ITEM_OCUPACAO,
                               sugestao="eletroduto maior ou divida os circuitos em mais eletrodutos"))
    elif config.taxa_ocupacao_projeto_pct is not None and pct > config.taxa_ocupacao_projeto_pct:
        avisos.append(Mensagem(Nivel.AVISO, f"ocupação {pct:.2f}% dentro da norma ({limite:g}%), acima do critério de "
                                            f"projeto de {config.taxa_ocupacao_projeto_pct:g}%"))
    return ResultadoCriterio(pct, "ocupacao_eletroduto", ITEM_OCUPACAO, None, memoria, aprovado, tuple(avisos))


def trecho_e_curvas(linha: LinhaEletrica, regras: dict[str, Any]) -> ResultadoCriterio:
    """Trecho contínuo ≤ 15 m (interno) ou 30 m (externo), menos 3 m por curva de 90°; no máximo 3 curvas.
    Valor = comprimento máximo admissível do trecho (m)."""
    if linha.eletroduto_trecho_max_m is None or linha.eletroduto_curvas_90 is None:
        return ResultadoCriterio(None, "trecho_eletroduto", ITEM_TRECHO, None, {}, True,
                                 (Mensagem(Nivel.INFO, "trecho entre caixas e número de curvas não informados: "
                                                       "trechos de eletroduto não verificados"),), verificado=False)
    local = "externo" if linha.eletroduto_area_externa else "interno"
    curvas = linha.eletroduto_curvas_90
    maximo = regras["trecho_continuo_max_m"][local] - regras["reducao_por_curva_90_m"] * curvas
    trecho = linha.eletroduto_trecho_max_m
    avisos: list[Mensagem] = []
    if curvas > regras["curvas_90_max_por_trecho"]:
        avisos.append(Mensagem(Nivel.ERRO, f"{curvas} curvas de 90° no trecho (máximo "
                                           f"{regras['curvas_90_max_por_trecho']})", ITEM_TRECHO,
                               sugestao="intercale uma caixa de passagem"))
    excesso = trecho - maximo
    if excesso > 0:
        tamanhos = math.ceil(excesso / regras["trecho_acrescimo_por_tamanho_m"])
        avisos.append(Mensagem(Nivel.ERRO, f"trecho de {trecho:g} m > {maximo:g} m admissíveis ({local}, {curvas} curva(s))",
                               ITEM_TRECHO,
                               sugestao="intercale caixa de passagem; só em área inacessível a norma admite manter o "
                                        f"trecho com eletroduto {tamanhos} tamanho(s) nominal(is) acima"))
    memoria = {"local": local, "curvas_90": curvas, "trecho_m": trecho, "maximo_m": maximo}
    return ResultadoCriterio(maximo, "trecho_eletroduto", ITEM_TRECHO, None, memoria, not avisos, tuple(avisos))


def raio_curvatura(linha: LinhaEletrica, cabos: list[dict[str, Any]], regras: dict[str, Any]) -> ResultadoCriterio:
    """Raio mínimo = 12 × Ø externo (unipolar XLPE; critério de catálogo). Valor = raio mínimo (mm)."""
    r = regras["raio_minimo_curvatura"]
    diametros = [c["diametro_mm"] for c in cabos if c["diametro_mm"] is not None]
    if not diametros:
        return ResultadoCriterio(None, "raio_curvatura", r["fonte"], None, {}, True,
                                 (Mensagem(Nivel.INFO, "diâmetro dos cabos desconhecido: raio de curvatura não verificado"),),
                                 verificado=False)
    minimo = r["multiplo_diametro_externo"] * max(diametros)
    memoria = {"raio_minimo_mm": minimo, "raio_disponivel_mm": linha.raio_curvatura_disponivel_mm,
               "natureza": r["natureza"]}
    if linha.raio_curvatura_disponivel_mm is None:
        return ResultadoCriterio(minimo, "raio_curvatura", r["fonte"], None, memoria, True,
                                 (Mensagem(Nivel.INFO, f"raio de curvatura não informado (mínimo {minimo:.0f} mm)"),),
                                 verificado=False)
    if linha.raio_curvatura_disponivel_mm < minimo:
        return ResultadoCriterio(minimo, "raio_curvatura", r["fonte"], None, memoria, True,
                                 (Mensagem(Nivel.AVISO, f"raio disponível {linha.raio_curvatura_disponivel_mm:g} mm < "
                                                        f"{minimo:.0f} mm ({r['multiplo_diametro_externo']} × Ø, critério "
                                                        "de catálogo)"),))
    return ResultadoCriterio(minimo, "raio_curvatura", r["fonte"], None, memoria, True)
