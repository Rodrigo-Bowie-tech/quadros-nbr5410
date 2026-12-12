"""Lista de materiais (roteiro 10.3): cabos por seção, disjuntores por I_n e polos, eletroduto por bitola e
peso de cobre. Sem acréscimo de sobras: o comprimento é o de projeto."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from quadros.modelos import ArranjoCabos, LinhaEletrica, Projeto, TensaoIsolamento
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.relatorio.comum import LinhaDoProjeto, linhas_do_projeto, polegada, secao


@dataclass
class ListaMateriais:
    cabos: list[dict[str, Any]] = field(default_factory=list)
    disjuntores: list[dict[str, Any]] = field(default_factory=list)
    eletrodutos: list[dict[str, Any]] = field(default_factory=list)
    peso_cobre_kg: float = 0.0
    observacoes: list[str] = field(default_factory=list)


def sugestao_eletroduto(entrada: LinhaEletrica, n_condutores: int, maior_secao: float, eletrodutos: dict[str, Any],
                        materiais: dict[str, Any]) -> tuple[str | None, str]:
    """Bitola do catálogo da planilha (só cabos 450/750 V) ou o diâmetro interno informado."""
    if entrada.eletroduto_diametro_interno_mm is not None:
        return f"Ø int. {secao(entrada.eletroduto_diametro_interno_mm)} mm", "diâmetro interno informado"
    if entrada.tensao_isolamento != TensaoIsolamento.V450_750:
        return None, materiais["nota_catalogo_eletroduto"]
    tabela = eletrodutos["tamanho_nominal_por_secao"].get(format(maior_secao, "g"), {})
    tamanho = tabela.get(str(max(n_condutores, 3)))
    if tamanho is None:
        return None, f"{n_condutores} condutores de {secao(maior_secao)} mm² fora do catálogo 'FIOS POR TUBO'"
    pol = eletrodutos["equivalencia_mm_polegada"][str(tamanho)]
    return f"{tamanho} mm ({polegada(pol)}\")", "catálogo 'FIOS POR TUBO' (rev12), pela maior seção"


def _condutores(linha: LinhaDoProjeto) -> list[tuple[str, float, int]]:
    r, n = linha.resultado, linha.entrada.condutores_paralelo
    itens = [("fase", r.secao_fase, r.polos * n)]
    if r.secao_neutro:
        itens.append(("neutro", r.secao_neutro, n))
    if r.secao_pe:
        itens.append(("PE", r.secao_pe, n))
    return itens


def lista_materiais(projeto: Projeto, resultado: ResultadoProjeto, eletrodutos: dict[str, Any],
                    materiais: dict[str, Any]) -> ListaMateriais:
    cabos: dict[tuple, float] = defaultdict(float)
    disjuntores: dict[tuple, int] = defaultdict(int)
    tubos: dict[str, float] = defaultdict(float)
    sem_tubo: list[str] = []
    peso = 0.0
    densidade = materiais["densidade_cobre_kg_por_mm2_m"]
    for linha in linhas_do_projeto(projeto, resultado):
        r, e = linha.resultado, linha.entrada
        if r.protecao is not None and r.protecao.valor is not None:
            curva = e.curva.value if e.curva else "—"
            disjuntores[(e.dispositivo.value, r.protecao.valor, r.polos, curva)] += 1
        if r.secao_fase is None:
            continue
        condutores = _condutores(linha)
        isol = f"{e.isolacao.value} {e.tensao_isolamento.value}"
        for funcao, s, qtd in condutores:
            peso += s * qtd * e.comprimento_m * densidade
        if e.arranjo == ArranjoCabos.MULTIPOLAR:
            cabos[(isol, "multipolar", r.descricao_cabos.split("×(")[-1].rstrip(")"))] += \
                e.comprimento_m * e.condutores_paralelo
        else:
            for funcao, s, qtd in condutores:
                cabos[(isol, funcao, secao(s))] += e.comprimento_m * qtd
        conduto = e.metodo_referencia.value in materiais["metodos_em_conduto"] and not e.diretamente_enterrado
        if conduto:
            n_cond = sum(q for _, _, q in condutores) if e.pe_enfeixado else sum(q for f, _, q in condutores if f != "PE")
            bitola, origem = sugestao_eletroduto(e, n_cond, r.secao_fase, eletrodutos, materiais)
            if bitola is None:
                sem_tubo.append(f"{linha.rotulo}: {origem}")
            else:
                tubos[bitola] += e.comprimento_m
    lista = ListaMateriais(
        cabos=[{"isolacao": k[0], "funcao": k[1], "secao": k[2], "metros": m} for k, m in sorted(cabos.items())],
        disjuntores=[{"dispositivo": k[0], "corrente_nominal_a": k[1], "polos": k[2], "curva": k[3], "quantidade": q}
                     for k, q in sorted(disjuntores.items())],
        eletrodutos=[{"bitola": b, "metros": m} for b, m in sorted(tubos.items())],
        peso_cobre_kg=peso)
    lista.observacoes.append("Comprimentos de projeto, sem acréscimo para sobras, emendas e subidas.")
    lista.observacoes.append("Eletroduto contado como um por circuito, no comprimento do circuito: o programa não "
                             "conhece as rotas compartilhadas — ajuste a metragem pelo traçado real.")
    lista.observacoes.append(f"Peso de cobre (só condutores): {materiais['nota_densidade']}.")
    lista.observacoes += [f"eletroduto não quantificado — {s}" for s in sem_tubo]
    return lista
