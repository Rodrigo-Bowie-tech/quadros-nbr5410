"""Exporta o projeto no modelo de planilha QLF (o mesmo que `importar_qlf` lê), com a aba de auditoria.

Uma aba 'QUADRO DE CARGA' por quadro, a partir de `dados/planilha/modelo_qlf.xlsx` (modelo vazio derivado da
planilha QLF-RU-01). O exportador grava só as células de entrada; as fórmulas do modelo continuam lá e o Excel
as recalcula ao abrir. O resultado do programa, com equações, valores, referências e tabelas, vai na aba
'MEMÓRIA DE CÁLCULO' (`quadros.relatorio.auditoria`), que também compara, linha a linha, a seção, a corrente e a
queda do programa com as das fórmulas da planilha.

O que o modelo não tem como representar vira aviso, gravado na própria aba de auditoria:
- fator de demanda por circuito e fator de diversidade (o modelo só tem o FD geral do quadro);
- forma de agrupamento, temperatura, arranjo etc.: vão como FCT e FCA (os fatores que o programa calculou);
- cada grupo de colunas de carga tem um número fixo de potências unitárias.
O projeto completo vai numa aba oculta: reimportar o arquivo recupera tudo, inclusive o que o modelo não mostra.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from quadros.io.importar_quadro import _achar_colunas, _grupos_de_carga
from quadros.io.importar_qlf import layout_qlf
from quadros.io.tabelas import PASTA_DADOS, normalizar_texto
from quadros.modelos import (Circuito, CurvaDisparo, Isolacao, Projeto, Quadro, SistemaTensao, TipoCarga,
                             TipoDispositivo)
from quadros.nucleo.projeto import ResultadoProjeto, ResultadoQuadro
from quadros.relatorio.comum import entrada_efetiva

MODELO = PASTA_DADOS / "planilha" / "modelo_qlf.xlsx"
GRUPO_POR_TIPO = {TipoCarga.ILUMINACAO: "ILUMINACAO (W)", TipoCarga.TUG: "TOMADAS (W)", TipoCarga.TUE: "TOMADAS (W)",
                  TipoCarga.MOTOR: "TOMADAS (W)", TipoCarga.RESERVA: "TOMADAS (W)",
                  TipoCarga.AR_CONDICIONADO: "AR COND. (W)", TipoCarga.QUADRO: "QUADROS (VA)"}
GRUPO_TRANSBORDO = "QUADROS (VA)"
CHUNK_JSON = 30000


class ErroExportacao(ValueError):
    """O projeto não cabe no modelo (mais de 100 circuitos, potências unitárias demais num grupo…)."""


@dataclass
class ExportacaoQLF:
    caminho: Path
    abas: dict[str, str]                       # quadro → nome da aba
    avisos: list[str] = field(default_factory=list)


def nome_aba(ident: str, usados: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "-", f"QC {ident}")[:31]
    nome, i = base, 2
    while nome in usados:
        nome = f"{base[:28]}~{i}"
        i += 1
    usados.add(nome)
    return nome


def lista_circuitos(numeros: list[int]) -> str:
    """[1, 2, 3, 5] → '1-3, 5'."""
    partes, ns = [], sorted(numeros)
    i = 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        partes.append(str(ns[i]) if i == j else f"{ns[i]}-{ns[j]}")
        i = j + 1
    return ", ".join(partes)


def _por_valor(itens: dict[int, str]) -> str:
    """{1: 'B1', 2: 'B1', 3: 'C'} → 'B1' se todos iguais, senão '1-2 = B1 | 3 = C'."""
    valores = sorted(set(itens.values()))
    if len(valores) == 1:
        return valores[0]
    return " | ".join(f"{lista_circuitos([n for n, v in itens.items() if v == val])} = {val}" for val in valores)


def _metodo_texto(linha) -> str:
    codigo = {"trifolio": "TRI", "justapostos_plano": "JUST", "espacados_horizontal": "HOR",
              "espacados_vertical": "VER", "multipolar": "MULT"}.get(linha.arranjo.value)
    m = linha.metodo_referencia.value
    carregados = 2 if getattr(linha, "polos", 3) == 1 or (getattr(linha, "polos", 3) == 2
                                                          and not getattr(linha, "tem_neutro", True)) else 3
    return f"{m} - {carregados}{codigo}" if codigo else m


def _iso_texto(linha) -> str:
    return f"{'PVC' if linha.isolacao == Isolacao.PVC else 'EPR/XLPE'} {linha.tensao_isolamento.value}"


def _disp_texto(linha) -> str:
    if linha.dispositivo == TipoDispositivo.DISJUNTOR_NBR_NM_60898:
        return f"DISJUNTOR NBR NM 60898 CURVA {(linha.curva or CurvaDisparo.C).value}"
    if linha.dispositivo == TipoDispositivo.DISJUNTOR_IEC_60947_2:
        return "DISJUNTOR NBR IEC 60947-2"
    return "FUSÍVEL gG"


def nota_rodape(projeto: Projeto, q: Quadro, lay: dict[str, Any]) -> str:
    """Nota do rodapé no formato que o importador lê de volta: o que a grade do modelo não tem."""
    cfg = projeto.configuracao
    circ = {c.numero: entrada_efetiva(projeto, c) for c in q.circuitos}
    a = q.alimentador
    linhas = [f"QUEDA DE TENSÃO MÁXIMA ADMITIDA PARA ALIMENTAÇÃO = {cfg.queda_max_alimentador_pct:g}%",
              f"QUEDA DE TENSÃO MÁXIMA ADMITIDA PARA CIRCUITOS = {cfg.queda_max_circuito_pct:g}%",
              f"SISTEMA DE TENSÃO: {q.sistema_tensao.value} V",
              f"ESQUEMA DE ATERRAMENTO: {q.esquema_aterramento.value}",
              f"ORIGEM DA INSTALAÇÃO: {projeto.origem_instalacao.value} (NBR 5410, 6.2.7.1)"]
    if circ:
        sem_neutro = [n for n, c in circ.items() if not c.tem_neutro]
        linhas += [f"MÉTODO DE INSTALAÇÃO DOS CIRCUITOS: {_por_valor({n: _metodo_texto(c) for n, c in circ.items()})}",
                   f"ISOLAÇÃO DOS CIRCUITOS: {_por_valor({n: _iso_texto(c) for n, c in circ.items()})}",
                   f"CIRCUITOS SEM NEUTRO: {lista_circuitos(sem_neutro) if sem_neutro else 'NENHUM'}",
                   f"DISPOSITIVO DOS CIRCUITOS: {_por_valor({n: _disp_texto(c) for n, c in circ.items()})}"]
        if any(c.condutores_paralelo > 1 for c in circ.values()):
            linhas.append("CONDUTORES EM PARALELO POR FASE: "
                          + _por_valor({n: str(c.condutores_paralelo) for n, c in circ.items()}))
    linhas += [f"MÉTODO DO ALIMENTADOR: {_metodo_texto(a)}", f"ISOLAÇÃO DO ALIMENTADOR: {_iso_texto(a)}",
               f"DISPOSITIVO DO ALIMENTADOR: {_disp_texto(a)}"]
    if a.condutores_paralelo > 1:
        linhas.append(f"CONDUTORES EM PARALELO DO ALIMENTADOR: {a.condutores_paralelo}")
    return ";\n".join(linhas) + "."


def trocar_tensoes(formula: str, sistema: SistemaTensao, lay: dict[str, Any]) -> str:
    """127/220/381 escritos nas fórmulas → tensões do sistema do quadro (uma passada só)."""
    t = lay["tensoes_nas_formulas"]
    mapa = {str(t["fase"]): f"{sistema.tensao_fase:g}", str(t["linha"]): f"{sistema.tensao_linha:g}",
            str(t["raiz3_linha"]): f"{round(math.sqrt(3) * sistema.tensao_linha):g}"}
    padrao = re.compile(r"(?<![A-Za-z$\d.])(" + "|".join(mapa) + r")(?![\d.])")
    return padrao.sub(lambda m: mapa[m.group(1)], formula)


def _fatores(rl) -> tuple[float | None, float | None]:
    """FCT e FCA da linha; sem seção adotada, os do dimensionamento (dependem só da instalação)."""
    crit = rl.criterios if rl else {}
    amp = crit.get("capacidade_de_conducao") or crit.get("dimensionamento_ampacidade")
    f = amp.memoria.get("fatores") if amp else None
    if not f:
        return None, None
    return f["FCT"]["valor"], f["FCA"]["valor"]


def _icc_inicio_ka(rl) -> float | None:
    cc = rl.criterios.get("curto_circuito_fase") if rl else None
    correntes = cc.memoria.get("correntes") if cc else None
    return correntes["Icc3_inicio_a"] / 1000 if correntes and correntes.get("Icc3_inicio_a") else None


def _cargas_da_linha(projeto: Projeto, resultado: ResultadoProjeto, c: Circuito) -> list[tuple[str, float, int]]:
    """(grupo, potência ativa unitária W, quantidade) de cada carga do circuito, na convenção do modelo."""
    itens = [(GRUPO_POR_TIPO[k.tipo], k.potencia_w / k.rendimento, k.quantidade) for k in c.cargas]
    if c.quadro_alimentado:
        d = resultado.quadros[c.quadro_alimentado].demanda.memoria
        itens.append((GRUPO_POR_TIPO[TipoCarga.QUADRO], d["P_demandada_w"], 1))
    return itens


def _colunas_de_potencia(ws, lay: dict[str, Any], pedidos: dict[str, set[float]], ident: str
                         ) -> dict[tuple[str, float], int]:
    """Uma coluna para cada potência unitária: a do modelo, se igual; senão uma vazia ou com valor sem uso."""
    lin = lay["linha_potencia_unitaria"]
    grupos = {normalizar_texto(g["cabecalho"]): cs for g, cs in _grupos_de_carga(ws, lay)}
    mapa: dict[tuple[str, float], int] = {}
    livres: dict[str, list[int]] = {}
    for g, cols in grupos.items():
        pedidas = pedidos.get(g, set())
        presets = {c: ws.cell(lin, c).value for c in cols}
        for p in pedidas:
            c = next((c for c, v in presets.items() if isinstance(v, (int, float)) and abs(v - p) < 1e-9), None)
            if c is not None:
                mapa[(g, p)] = c
        usadas = {mapa[(g, p)] for p in pedidas if (g, p) in mapa}
        livres[g] = ([c for c in cols if presets[c] in (None, "")] +
                     [c for c in cols if presets[c] not in (None, "") and c not in usadas])
    for g in grupos:
        for p in sorted(pedidos.get(g, set())):
            if (g, p) in mapa:
                continue
            destino = g if livres[g] else GRUPO_TRANSBORDO
            if not livres.get(destino):
                raise ErroExportacao(f"quadro {ident}: potências unitárias diferentes demais no grupo {g} "
                                     f"(o modelo tem {len(grupos[g])} colunas)")
            c = livres[destino].pop(0)
            ws.cell(lin, c, p)
            mapa[(g, p)] = c
    return mapa


def _preencher(ws, lay: dict[str, Any], projeto: Projeto, resultado: ResultadoProjeto, q: Quadro,
               avisos: list[str]) -> dict[str, Any]:
    """Preenche a aba; devolve os FCT e FCA gravados (o importador compara com os da planilha)."""
    rq: ResultadoQuadro = resultado.quadros[q.identificacao]
    gravados: dict[str, Any] = {"circuitos": {}, "alimentador": None}
    cols = _achar_colunas(ws, lay["campos_entrada"])

    def c_(campo: str) -> int:
        return cols[campo][0]

    cab = lay["celulas_cabecalho"]
    ws[cab["local"]], ws[cab["identificacao"]] = q.local or None, q.identificacao
    primeira, ultima = lay["primeira_linha_circuito"], lay["ultima_linha_circuito"]
    if any(c.numero > ultima - primeira + 1 for c in q.circuitos):
        raise ErroExportacao(f"quadro {q.identificacao}: o modelo vai até o circuito {ultima - primeira + 1}")

    cargas = {c.numero: _cargas_da_linha(projeto, resultado, c) for c in q.circuitos}
    pedidos: dict[str, set[float]] = {}
    for itens in cargas.values():
        for g, p, _ in itens:
            pedidos.setdefault(g, set()).add(p)
    colunas = _colunas_de_potencia(ws, lay, pedidos, q.identificacao)

    for c in q.circuitos:
        r = primeira + c.numero - 1
        e = entrada_efetiva(projeto, c)
        rl = rq.circuitos.get(c.numero)
        pot = rq.potencias_circuitos.get(c.numero)
        soma: dict[int, int] = {}
        for g, p, n in cargas[c.numero]:
            soma[colunas[(g, p)]] = soma.get(colunas[(g, p)], 0) + n
        for col, n in soma.items():
            ws.cell(r, col, n)
        fp = pot.memoria.get("FP_resultante") if pot else None
        if fp:
            ws.cell(r, c_("fator_potencia"), fp)
        for f, col in zip("ABC", cols["fases"]):
            ws.cell(r, col, "X" if f in c.fases else None)
        ws.cell(r, c_("descricao"), lay["rotulo_reserva"] if c.reserva and not c.cargas and not c.quadro_alimentado
                else c.descricao)
        ws.cell(r, c_("comprimento"), e.comprimento_m)
        fct, fca = _fatores(rl)
        ws.cell(r, c_("fct"), fct)
        ws.cell(r, c_("fca"), fca)
        gravados["circuitos"][str(c.numero)] = [fct, fca]
        ws.cell(r, c_("queda_admissivel"), c.queda_admissivel_pct)
        ws.cell(r, c_("icc"), _icc_inicio_ka(rl))
        ws.cell(r, c_("tempo"), e.tempo_atuacao_s)
        if e.corrente_nominal_a:
            ws.cell(r, c_("disjuntor"), e.corrente_nominal_a)
        if c.fator_demanda != 1:
            avisos.append(f"{q.identificacao}, circuito {c.numero}: fator de demanda {c.fator_demanda:g} não tem coluna "
                          "no modelo; as fórmulas da planilha calculam sem ele")
        if c.quadro_alimentado:
            avisos.append(f"{q.identificacao}, circuito {c.numero}: alimenta o quadro {c.quadro_alimentado}; a "
                          "demanda dele vai na coluna QUADROS (VA) como potência ativa (W), que é como a fórmula "
                          "TOTAL (W) do modelo a soma")

    # rodapé
    total = ultima + 1
    rod = {campo: (r, column_index_from_string(spec["coluna_valor"]))
           for campo, spec in lay["rodape"].items() if "rotulo" in spec
           for r in range(total + 1, total + 15)
           if any(normalizar_texto(str(ws.cell(r, cc).value or "")).startswith(normalizar_texto(spec["rotulo"]))
                  for cc in range(1, ws.max_column + 1))}
    a = q.alimentador
    fd = q.fator_demanda_geral / q.fator_diversidade
    if q.fator_diversidade != 1:
        avisos.append(f"{q.identificacao}: o modelo não tem fator de diversidade; o FATOR DE DEMANDA do rodapé recebe "
                      f"FD geral ÷ F_div = {fd:.4g}")
    fct, fca = _fatores(rq.alimentador)
    gravados["alimentador"] = [fct, fca]
    icc_alim = _icc_inicio_ka(rq.alimentador) or a.icc_presumida_ka
    valores = {"carga_reserva": rq.demanda.memoria["S_reserva_va"], "fator_demanda_geral": fd,
               "metodo": a.metodo_referencia.value, "comprimento": a.comprimento_m,
               "queda_admissivel": a.queda_admissivel_pct, "fct": fct, "fca": fca, "icc": icc_alim,
               "tempo": a.tempo_atuacao_s}
    for campo, v in valores.items():
        if campo in rod:
            ws.cell(*rod[campo], v)
    if a.corrente_nominal_a:
        ws.cell(total, c_("disjuntor"), a.corrente_nominal_a)
    ws[lay["rodape"]["nota"]["celula"]] = nota_rodape(projeto, q, lay)
    if q.sistema_tensao != SistemaTensao.V127_220:
        for row in ws.iter_rows():
            for cel in row:
                if isinstance(cel.value, str) and cel.value.startswith("="):
                    cel.value = trocar_tensoes(cel.value, q.sistema_tensao, lay)
    return gravados


def _gravar_projeto(wb, projeto: Projeto, fatores: dict[str, Any], lay: dict[str, Any]) -> None:
    """Aba oculta com o projeto completo e os FCT/FCA exportados, em JSON (pedaços de até 30 mil caracteres)."""
    ws = wb.create_sheet(lay["aba_projeto"])
    texto = json.dumps({"versao": 1, "projeto": projeto.model_dump(mode="json"), "fatores": fatores},
                       ensure_ascii=False)
    for i in range(0, len(texto), CHUNK_JSON):
        ws.cell(i // CHUNK_JSON + 1, 1, texto[i:i + CHUNK_JSON])
    ws.sheet_state = "hidden"


def exportar_qlf(projeto: Projeto, resultado: ResultadoProjeto, caminho: str | Path, *,
                 auditoria: bool = True) -> ExportacaoQLF:
    lay = layout_qlf()
    wb = openpyxl.load_workbook(MODELO)
    base = wb[lay["aba"]]
    area = base.print_area
    idents = [q.identificacao for q in projeto.quadros]
    abas: dict[str, str] = {}
    if len(idents) == 1:
        abas[idents[0]] = base.title
    else:
        usados = set(wb.sheetnames)
        for i, ident in enumerate(idents):
            ws = wb.copy_worksheet(base)
            ws.title = nome_aba(ident, usados)
            wb.move_sheet(ws, offset=-(len(wb.sheetnames) - 1 - i))
            abas[ident] = ws.title
        del wb[base.title]
    avisos: list[str] = []
    fatores: dict[str, Any] = {}
    for ident, nome in abas.items():
        ws = wb[nome]
        if area:
            ws.print_area = re.sub(r"^.*!", "", area if isinstance(area, str) else area[0])
        fatores[ident] = _preencher(ws, lay, projeto, resultado, projeto.quadro(ident), avisos)
    if auditoria:
        from quadros.relatorio.auditoria import escrever_aba_auditoria
        escrever_aba_auditoria(wb, projeto, resultado, abas_qlf=abas, avisos_exportacao=avisos,
                               posicao=len(abas))
    _gravar_projeto(wb, projeto, fatores, lay)
    wb.active = 0
    wb.calculation.fullCalcOnLoad = True
    caminho = Path(caminho)
    wb.save(caminho)
    return ExportacaoQLF(caminho, abas, avisos)


__all__ = ["ErroExportacao", "ExportacaoQLF", "MODELO", "exportar_qlf", "lista_circuitos", "nota_rodape",
           "trocar_tensoes"]
