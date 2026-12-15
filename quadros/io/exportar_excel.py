"""Quadro de cargas em Excel (roteiro 10.1).

Uma aba por quadro na ordem de colunas da aba 'QUADRO DE CARGA' da rev12 (cargas, potências, instalação,
fatores, corrente, disjuntor, fases, equilíbrio, seções, descrição), mais as seções por critério e uma coluna
OK / AVISO / ERRO / NÃO VERIFICADO por verificação. A grade de potências unitárias da planilha vira uma coluna
de potência por tipo de carga. Abas finais: resumo, mensagens e lista de materiais.
Valores numéricos são gravados sem arredondar; o formato da célula é que limita as casas.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from quadros.modelos import Circuito, LinhaEletrica, Projeto, TipoCarga
from quadros.nucleo.dimensionamento import ResultadoLinha
from quadros.nucleo.projeto import ResultadoProjeto, ResultadoQuadro
from quadros.nucleo.resultado import Nivel
from quadros.relatorio.comum import (AVISO, ERRO, NAO_VERIFICADO, OK, VERIFICACOES, criterio, entrada_efetiva,
                                     linhas_do_projeto, nome_criterio, veredito)
from quadros.relatorio.materiais import ListaMateriais

CORES = {OK: "C6EFCE", AVISO: "FFEB9C", ERRO: "FFC7CE", NAO_VERIFICADO: "E7E6E6"}
GRUPOS_CARGA = [("Iluminação (W)", {TipoCarga.ILUMINACAO}), ("Tomadas (W)", {TipoCarga.TUG}),
                ("Ar cond. (W)", {TipoCarga.AR_CONDICIONADO}), ("Outras (W)", {TipoCarga.TUE, TipoCarga.MOTOR})]
FINO = Side(style="thin", color="999999")
BORDA = Border(left=FINO, right=FINO, top=FINO, bottom=FINO)


def _fator(r: ResultadoLinha, nome: str) -> float | None:
    amp = r.criterios.get("capacidade_de_conducao")
    return amp.memoria["fatores"][nome]["valor"] if amp else None


def _mem(r: ResultadoLinha, chave_criterio: str, chave: str) -> Any:
    c = r.criterios.get(chave_criterio)
    return c.memoria.get(chave) if c else None


def _potencia_por_tipo(c: Circuito, tipos: set[TipoCarga]) -> float | None:
    total = sum(k.potencia_w * k.quantidade for k in c.cargas if k.tipo in tipos)
    return total or None


# (cabeçalho, largura, formato, função(entrada, resultado, rq, pot) → valor)
Coluna = tuple[str, float, str | None, Callable[..., Any]]


def _colunas() -> list[Coluna]:
    cols: list[Coluna] = [("Circuito", 9, None, lambda e, r, pot: r.identificacao),
                          ("Descrição", 26, None, lambda e, r, pot: r.descricao)]
    for titulo, tipos in GRUPOS_CARGA:
        cols.append((titulo, 11, "#,##0", lambda e, r, pot, t=tipos: _potencia_por_tipo(e, t)
                     if isinstance(e, Circuito) else None))
    cols += [
        ("Quadros (VA)", 11, "#,##0", lambda e, r, pot: pot.memoria["cargas"][-1]["S_va"]
         if isinstance(e, Circuito) and e.quadro_alimentado and pot else None),
        ("Total (W)", 11, "#,##0", lambda e, r, pot: pot.memoria["P_instalada_w"] if pot else None),
        ("FP", 7, "0.000", lambda e, r, pot: r.fator_potencia),
        ("Total (VA)", 11, "#,##0", lambda e, r, pot: pot.memoria["S_instalada_va"] if pot else None),
        ("FD", 6, "0.00", lambda e, r, pot: e.fator_demanda if isinstance(e, Circuito) else None),
        ("S projeto (VA)", 12, "#,##0", lambda e, r, pot: pot.memoria["S_projeto_va"] if pot else None),
        ("Queda admissível (%)", 10, "0.00", lambda e, r, pot: _mem(r, "queda_de_tensao", "limite")["projeto_pct"]
         if _mem(r, "queda_de_tensao", "limite") else None),
        ("Comprimento (m)", 11, "0.0", lambda e, r, pot: e.comprimento_m),
        ("Método", 8, None, lambda e, r, pot: _mem(r, "capacidade_de_conducao", "coluna") or e.metodo_referencia.value),
        ("Isolação", 10, None, lambda e, r, pot: e.isolacao.value),
        ("Tensão de isolamento", 11, None, lambda e, r, pot: e.tensao_isolamento.value),
        ("Forma de agrupamento", 11, None, lambda e, r, pot: e.forma_agrupamento),
        ("Circuitos agrupados", 11, None, lambda e, r, pot: e.circuitos_agrupados),
        ("FCA", 7, "0.000", lambda e, r, pot: _fator(r, "FCA")),
        ("Linha", 12, None, lambda e, r, pot: "subterrânea" if e.linha_subterranea else "não subterrânea"),
        ("Temp. ambiente (°C)", 10, "0", lambda e, r, pot: e.temperatura_ambiente_c),
        ("FCT", 7, "0.000", lambda e, r, pot: _fator(r, "FCT")),
        ("Tensão (V)", 8, "0", lambda e, r, pot: _mem(r, "queda_de_tensao", "V_ref")),
        ("I_b (A)", 9, "0.00", lambda e, r, pot: r.corrente_projeto_a),
        ("I corrigida (A)", 10, "0.00", lambda e, r, pot: _mem(r, "capacidade_de_conducao", "I_tabela_a")),
        ("Polos", 6, None, lambda e, r, pot: r.polos),
        ("Disjuntor (A)", 9, "0", lambda e, r, pot: r.protecao.valor if r.protecao else None),
        ("Curva", 6, None, lambda e, r, pot: e.curva.value if e.curva else "—"),
    ]
    for f in "ABC":
        cols.append((f"Fase {f}", 6, None, lambda e, r, pot, f=f: "X" if isinstance(e, Circuito) and f in e.fases
                     else ("X" if not isinstance(e, Circuito) else None)))
    for f in "ABC":
        cols.append((f"Equilíbrio {f} (VA)", 11, "#,##0", lambda e, r, pot, f=f: (
            pot.memoria["S_projeto_va"] / len(e.fases) if isinstance(e, Circuito) and f in e.fases and pot else None)))
    cols += [
        ("Seção mínima (mm²)", 9, "General", lambda e, r, pot: r.exigencias.get("secao_minima")),
        ("Seção ampacidade (mm²)", 10, "General", lambda e, r, pot: r.exigencias.get("capacidade_de_conducao")),
        ("Seção queda (mm²)", 9, "General", lambda e, r, pot: r.exigencias.get("queda_de_tensao")),
        ("Seção curto (mm²)", 9, "General", lambda e, r, pot: r.exigencias.get("curto_circuito")),
        ("Seção choque (mm²)", 9, "General", lambda e, r, pot: r.exigencias.get("protecao_choque")),
        ("Seção adotada (mm²)", 10, "General", lambda e, r, pot: r.secao_fase),
        ("Critério dominante", 18, None, lambda e, r, pot: nome_criterio(r.dominante)),
        ("Descrição do circuito", 30, None, lambda e, r, pot: r.descricao_cabos),
        ("I_z (A)", 9, "0.0", lambda e, r, pot: r.margens.get("I_z_a")),
        ("ΔV trecho (%)", 9, "0.00", lambda e, r, pot: r.queda_trecho_pct),
        ("ΔV acumulada (%)", 10, "0.00", lambda e, r, pot: _mem(r, "queda_acumulada", "queda_total_pct")),
    ]
    for chave, titulo in VERIFICACOES:
        cols.append((titulo, 12, "status", lambda e, r, pot, k=chave: veredito(criterio(r, k))
                     if r.protecao is not None else None))
    cols += [("Status", 9, "status", lambda e, r, pot: r.status),
             ("Erros e avisos", 70, None, lambda e, r, pot: " | ".join(
                 str(m) for m in r.mensagens if m.nivel != Nivel.INFO))]
    return cols


def _escrever_linha(ws, linha: int, cols: list[Coluna], entrada: LinhaEletrica, r: ResultadoLinha, pot) -> None:
    for j, (_, _, fmt, f) in enumerate(cols, start=1):
        cel = ws.cell(linha, j, f(entrada, r, pot))
        cel.border = BORDA
        if fmt == "status" and cel.value in CORES:
            cel.fill = PatternFill("solid", fgColor=CORES[cel.value])
            cel.alignment = Alignment(horizontal="center")
        elif fmt and fmt != "status":
            cel.number_format = fmt


def _aba_quadro(wb: Workbook, projeto: Projeto, rq: ResultadoQuadro) -> None:
    q = projeto.quadro(rq.identificacao)
    ws = wb.create_sheet(rq.identificacao[:31])
    cols = _colunas()
    ws.cell(1, 1, f"QUADRO DE CARGAS — {q.identificacao}").font = Font(bold=True, size=14)
    ws.cell(2, 1, f"Local: {q.local or '—'}   Sistema: {q.sistema_tensao.value} V   Esquema: "
                  f"{q.esquema_aterramento.value}   Status: {rq.status}")
    for j, (titulo, largura, _, _) in enumerate(cols, start=1):
        c = ws.cell(4, j, titulo)
        c.font, c.border = Font(bold=True), BORDA
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        ws.column_dimensions[get_column_letter(j)].width = largura
    ws.row_dimensions[4].height = 45
    linha = 5
    for c in q.circuitos:
        _escrever_linha(ws, linha, cols, entrada_efetiva(projeto, c), rq.circuitos[c.numero],
                        rq.potencias_circuitos[c.numero])
        linha += 1
    linha += 1
    ws.cell(linha, 1, "ALIMENTADOR").font = Font(bold=True)
    _escrever_linha(ws, linha + 1, cols, q.alimentador, rq.alimentador, None)
    linha += 3
    d, b = rq.demanda.memoria, rq.balanceamento.memoria
    resumo = [
        ("Potência instalada (VA)", d["S_instalada_va"], "#,##0"),
        (f"Reserva ({d['n_reservas']} circuitos) (VA)", d["S_reserva_va"], "#,##0"),
        ("Fator de demanda geral", d["fator_demanda_geral"], "0.00"),
        ("Fator de diversidade", d["fator_diversidade"], "0.00"),
        ("Potência demandada (VA)", d["S_demandada_va"], "#,##0"),
        ("FP do quadro", d["FP"], "0.000"),
        ("Corrente equilibrada S/(√3·V) (A)", rq.corrente_memoria["I_equilibrada_a"], "0.00"),
        ("Corrente da fase mais carregada (A)", rq.corrente_memoria["I_fase_mais_carregada_a"], "0.00"),
        ("Corrente de projeto do alimentador (A)", rq.alimentador.corrente_projeto_a, "0.00"),
        *[(f"Carga na fase {f} (VA)", b["S_por_fase_va"][f], "#,##0") for f in "ABC"],
        ("Desequilíbrio (%)", rq.balanceamento.valor, "0.0"),
        ("Desequilíbrio com a redistribuição sugerida (%)", b["desequilibrio_sugerido_pct"], "0.0"),
        ("Queda acumulada no barramento (%)", rq.queda_no_barramento_pct, "0.00"),
        ("I_cc trifásica no barramento (A)", rq.icc3_barramento_a, "#,##0"),
        ("Barramento", f"{rq.barramento.memoria.get('dimensao_mm', '—')} mm — "
                       f"{rq.barramento.memoria.get('configuracao')}", None),
        ("Capacidade do barramento (A)", rq.barramento.valor, "0"),
    ]
    for rotulo, valor, fmt in resumo:
        ws.cell(linha, 1, rotulo).font = Font(bold=True)
        cel = ws.cell(linha, 4, valor)
        if fmt:
            cel.number_format = fmt
        linha += 1
    for m in rq.mensagens:
        if m.nivel != Nivel.INFO:
            ws.cell(linha, 1, str(m))
            linha += 1
    ws.freeze_panes = "C5"


def _aba_mensagens(wb: Workbook, projeto: Projeto, resultado: ResultadoProjeto) -> None:
    ws = wb.create_sheet("Mensagens")
    for j, t in enumerate(("Nível", "Linha", "Mensagem", "Referência", "Sugestão de correção"), start=1):
        ws.cell(1, j, t).font = Font(bold=True)
    i = 2
    for ident in resultado.ordem:
        for m in resultado.quadros[ident].mensagens:
            for j, v in enumerate((m.nivel.value, ident, m.texto, m.item_norma or "", m.sugestao or ""), start=1):
                ws.cell(i, j, v)
            i += 1
    for linha in linhas_do_projeto(projeto, resultado):
        for m in linha.resultado.mensagens:
            for j, v in enumerate((m.nivel.value, linha.rotulo, m.texto, m.item_norma or "", m.sugestao or ""), start=1):
                ws.cell(i, j, v)
            ws.cell(i, 1).fill = PatternFill("solid", fgColor=CORES.get(m.nivel.value, "FFFFFF"))
            i += 1
    for j, w in enumerate((9, 26, 100, 34, 70), start=1):
        ws.column_dimensions[get_column_letter(j)].width = w


def _aba_materiais(wb: Workbook, materiais: ListaMateriais) -> None:
    ws = wb.create_sheet("Materiais")
    i = 1

    def bloco(titulo, cabecalho, linhas):
        nonlocal i
        ws.cell(i, 1, titulo).font = Font(bold=True, size=12)
        i += 1
        for j, t in enumerate(cabecalho, start=1):
            ws.cell(i, j, t).font = Font(bold=True)
        i += 1
        for valores in linhas:
            for j, v in enumerate(valores, start=1):
                ws.cell(i, j, v)
            i += 1
        i += 1

    bloco("Cabos", ("Isolação", "Função", "Seção (mm²)", "Metros"),
          [(c["isolacao"], c["funcao"], c["secao"], c["metros"]) for c in materiais.cabos])
    bloco("Dispositivos de proteção", ("Tipo", "I_n (A)", "Polos", "Curva", "Quantidade"),
          [(d["dispositivo"], d["corrente_nominal_a"], d["polos"], d["curva"], d["quantidade"])
           for d in materiais.disjuntores])
    bloco("Eletrodutos", ("Bitola", "Metros"), [(e["bitola"], e["metros"]) for e in materiais.eletrodutos])
    ws.cell(i, 1, "Peso total de cobre (kg)").font = Font(bold=True)
    ws.cell(i, 4, materiais.peso_cobre_kg).number_format = "0.0"
    i += 2
    for obs in materiais.observacoes:
        ws.cell(i, 1, obs)
        i += 1
    for j, w in enumerate((24, 16, 12, 12, 12), start=1):
        ws.column_dimensions[get_column_letter(j)].width = w


def exportar_excel(projeto: Projeto, resultado: ResultadoProjeto, materiais: ListaMateriais,
                   caminho: str | Path, *, auditoria: bool = True) -> Path:
    """Resumo, uma aba por quadro, mensagens, materiais e (auditoria=True) a aba MEMÓRIA DE CÁLCULO, com as tabelas,
    as equações e o cálculo refeito em fórmulas do Excel ao lado do valor do programa."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    ws.cell(1, 1, f"Projeto: {projeto.nome}").font = Font(bold=True, size=14)
    ws.cell(2, 1, f"Status geral: {resultado.status}")
    if resultado.status == ERRO:
        ws.cell(3, 1, "Há não-conformidades normativas (ERRO): documento preliminar, não emitir.").font = \
            Font(bold=True, color="C00000")
    for j, t in enumerate(("Quadro", "Montante", "S demandada (VA)", "I alimentador (A)", "Alimentador",
                           "Disjuntor geral (A)", "ΔV barramento (%)", "Status"), start=1):
        ws.cell(5, j, t).font = Font(bold=True)
    for i, ident in enumerate(resultado.ordem, start=6):
        rq, q = resultado.quadros[ident], projeto.quadro(ident)
        valores = (ident, q.quadro_montante or "origem", rq.demanda.valor, rq.alimentador.corrente_projeto_a,
                   rq.alimentador.descricao_cabos, rq.alimentador.protecao.valor if rq.alimentador.protecao else None,
                   rq.queda_no_barramento_pct, rq.status)
        for j, v in enumerate(valores, start=1):
            ws.cell(i, j, v)
        ws.cell(i, 8).fill = PatternFill("solid", fgColor=CORES[rq.status])
    for j, w in enumerate((12, 12, 16, 16, 32, 16, 16, 10), start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    for ident in resultado.ordem:
        _aba_quadro(wb, projeto, resultado.quadros[ident])
    _aba_mensagens(wb, projeto, resultado)
    _aba_materiais(wb, materiais)
    if auditoria:
        from quadros.relatorio.auditoria import escrever_aba_auditoria
        escrever_aba_auditoria(wb, projeto, resultado, posicao=1)
        wb.calculation.fullCalcOnLoad = True
    caminho = Path(caminho)
    wb.save(caminho)
    return caminho
