"""Modelo de planilha QLF (QUADROS DE CARGAS): importação, exportação com fórmulas e aba MEMÓRIA DE CÁLCULO.

O teste que lê a planilha do usuário só roda se QUADROS_PLANILHA_QLF apontar para ela.
"""

import os
from pathlib import Path

import openpyxl
import pytest
from typer.testing import CliRunner

from quadros.cli.app import app
from quadros.io.exportar_qlf import MODELO, exportar_qlf, lista_circuitos, nota_rodape
from quadros.io.importar_qlf import (abas_qlf, importar_planilha_quadro, importar_qlf, layout_qlf, ler_lista_circuitos,
                                     ler_nota, modelo_da_planilha, projeto_gravado, temperatura_do_fct)
from quadros.io.importar_quadro import BLOQUEANTE
from quadros.io.tabelas import PASTA_DADOS, carregar, tabelas_calculo
from quadros.modelos import Projeto
from quadros.nucleo.projeto import calcular_projeto
from quadros.relatorio.auditoria import NOME_ABA

TAB = tabelas_calculo()
QLF = Path(os.environ.get("QUADROS_PLANILHA_QLF", "nao_informada.xlsx"))
com_qlf = pytest.mark.skipif(not QLF.exists(), reason="planilha QLF do usuário não disponível")


def projeto_exemplo() -> Projeto:
    return Projeto.model_validate_json((PASTA_DADOS / "exemplos" / "projeto_exemplo.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def exportado(tmp_path_factory):
    p = projeto_exemplo()
    r = calcular_projeto(p, TAB)
    exp = exportar_qlf(p, r, tmp_path_factory.mktemp("qlf") / "exemplo_QLF.xlsx")
    return p, r, exp


# ------------------------------------------------------------------ textos da nota e listas de circuitos

def test_lista_de_circuitos_ida_e_volta():
    assert lista_circuitos([1, 2, 3, 5, 7, 8]) == "1-3, 5, 7-8"
    assert ler_lista_circuitos("1-3, 5, 7-8") == {1, 2, 3, 5, 7, 8}
    assert ler_lista_circuitos("4 E 6") == {4, 6}


def test_nota_do_rodape_ida_e_volta():
    p = projeto_exemplo()
    lay = layout_qlf()
    for q in p.quadros:
        nota = ler_nota(nota_rodape(p, q, lay), lay)
        assert nota["sistema"] == q.sistema_tensao
        assert nota["esquema"] == q.esquema_aterramento
        assert nota["origem"] == p.origem_instalacao.value
        assert nota["sem_neutro"] == {c.numero for c in q.circuitos if not c.tem_neutro}
        for c in q.circuitos:
            metodo = nota["metodo"].get(c.numero) or nota["metodo_todos"]
            disp = nota["dispositivo"].get(c.numero) or nota["dispositivo_todos"]
            assert metodo and disp, c.numero
        assert nota["metodo_alimentador"].startswith(q.alimentador.metodo_referencia.value)


def test_temperatura_pelo_fct_no_ar_e_no_solo():
    assert temperatura_do_fct(0.87, "PVC") == 40
    assert temperatura_do_fct(1.0, "EPR/XLPE") == 30
    solo = carregar("tabela_40_temperatura")["valores"]["subterranea"]
    valores = [v["PVC"] for v in solo.values() if v.get("PVC") is not None]
    for t, v in solo.items():
        if v.get("PVC") is not None and valores.count(v["PVC"]) == 1:
            assert temperatura_do_fct(v["PVC"], "PVC", subterranea=True) == float(t)


def test_reserva_global_entra_na_demanda():
    p = projeto_exemplo()
    q = p.quadros[0]
    base = calcular_projeto(p, TAB).quadros[q.identificacao].demanda
    q2 = q.model_copy(update={"reserva_va_total": 7000.0})
    p2 = p.model_copy(update={"quadros": [q2, *p.quadros[1:]]})
    dem = calcular_projeto(p2, TAB).quadros[q.identificacao].demanda
    assert dem.memoria["S_reserva_va"] == pytest.approx(7000)
    assert dem.valor > base.valor


# ------------------------------------------------------------------ modelo e exportação

def test_modelo_publicado_nao_tem_dados_de_projeto():
    wb = openpyxl.load_workbook(MODELO)
    lay = layout_qlf()
    ws = wb[lay["aba"]]
    assert ws[lay["celulas_cabecalho"]["local"]].value is None
    assert ws[lay["celulas_cabecalho"]["identificacao"]].value is None
    assert ws[lay["rodape"]["nota"]["celula"]].value is None
    for r in range(lay["primeira_linha_circuito"], lay["ultima_linha_circuito"] + 1):
        for c in range(2, ws.max_column + 1):
            v = ws.cell(r, c).value
            assert v is None or (isinstance(v, str) and v.startswith("=")), ws.cell(r, c).coordinate
    assert wb.properties.lastModifiedBy is None


def test_exportacao_qlf(exportado):
    p, _, exp = exportado
    assert exp.abas == {"QD-40": "QC QD-40", "QGBT": "QC QGBT"}
    wb = openpyxl.load_workbook(exp.caminho)
    assert wb.sheetnames[:3] == ["QC QD-40", "QC QGBT", NOME_ABA]
    assert wb[layout_qlf()["aba_projeto"]].sheet_state == "hidden"
    ws = wb["QC QD-40"]
    assert ws["AX2"].value == "QD-40"
    assert isinstance(ws["AZ5"].value, str) and ws["AZ5"].value.startswith("=")     # fórmulas do modelo preservadas
    aud = wb[NOME_ABA]
    formulas = [c.value for row in aud.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert len(formulas) > 3000
    assert not [f for f in formulas if "NA()" in f]                                 # nenhum nome sem célula
    assert modelo_da_planilha(exp.caminho) == "qlf"
    assert abas_qlf(exp.caminho) == ["QC QD-40", "QC QGBT"]
    assert Projeto.model_validate(projeto_gravado(exp.caminho)) == p


def test_reimportar_o_exportado_da_o_mesmo_resultado(exportado):
    p, r, exp = exportado
    imp = importar_qlf(exp.caminho, aba="QC QD-40")
    assert not [x for x in imp.pendencias if x.nivel == BLOQUEANTE]
    proj = imp.montar_projeto({"projeto": {"nome": "ida e volta"}})
    assert proj.origem_instalacao == p.origem_instalacao               # veio da nota do rodapé
    r1 = calcular_projeto(proj, TAB).quadros["QD-40"]
    r0 = r.quadros["QD-40"]
    assert r1.demanda.valor == pytest.approx(r0.demanda.valor)
    for n, a in r0.circuitos.items():
        b = r1.circuitos[n]
        assert b.corrente_projeto_a == pytest.approx(a.corrente_projeto_a), n
        assert b.secao_fase == a.secao_fase, n
        assert (b.protecao and b.protecao.valor) == (a.protecao and a.protecao.valor), n
    # o quadro de cima também volta inteiro (o circuito que alimenta o QD-40 vira carga na coluna QUADROS)
    imp2 = importar_planilha_quadro(exp.caminho, aba="QC QGBT")
    assert imp2.montar_projeto({"projeto": {"nome": "x"}}).quadros[0].identificacao == "QGBT"


def test_fca_editado_na_planilha_volta_a_pedir_o_agrupamento(exportado, tmp_path):
    _, _, exp = exportado
    wb = openpyxl.load_workbook(exp.caminho)
    ws = wb["QC QD-40"]
    ws["BO5"] = 0.5                                     # FCA diferente do exportado
    editado = tmp_path / "editado.xlsx"
    wb.save(editado)
    imp = importar_qlf(editado, aba="QC QD-40")
    assert any(x.nivel == BLOQUEANTE and x.onde == "circuito 1" and x.celula == "BO5" for x in imp.pendencias)


def test_alimentador_sem_secao_nao_quebra_a_exportacao(tmp_path):
    """Nenhuma seção atende o alimentador: os circuitos ficam no método convencional de choque, a queda a montante
    vem do programa e os FCT/FCA saem do dimensionamento (sem eles, as fórmulas do modelo dividem por zero)."""
    p = projeto_exemplo()
    qd = p.quadro("QD-40")
    qd = qd.model_copy(update={"alimentador": qd.alimentador.model_copy(update={"comprimento_m": 20000})})
    p = p.model_copy(update={"quadros": [qd if q.identificacao == "QD-40" else q for q in p.quadros]})
    r = calcular_projeto(p, TAB)
    assert r.quadros["QD-40"].alimentador.secao_fase is None
    exp = exportar_qlf(p, r, tmp_path / "sem_secao.xlsx")
    wb = openpyxl.load_workbook(exp.caminho)
    formulas = [c.value for row in wb[NOME_ABA].iter_rows() for c in row
                if isinstance(c.value, str) and c.value.startswith("=")]
    assert not [f for f in formulas if "NA()" in f]
    ws = wb["QC QD-40"]
    dimensionados = [c.numero for c in qd.circuitos if c.cargas]                 # reserva vazia não é dimensionada
    assert all(ws.cell(4 + n, ws["BN4"].column).value for n in dimensionados)   # FCT de todos eles


def test_excel_padrao_tem_a_aba_de_auditoria(tmp_path):
    from quadros.io.exportar_excel import exportar_excel
    from quadros.relatorio.materiais import lista_materiais
    p = projeto_exemplo()
    r = calcular_projeto(p, TAB)
    mat = lista_materiais(p, r, carregar("eletrodutos"), carregar("materiais"))
    wb = openpyxl.load_workbook(exportar_excel(p, r, mat, tmp_path / "q.xlsx"))
    assert wb.sheetnames[1] == NOME_ABA
    assert wb.calculation.fullCalcOnLoad


# ------------------------------------------------------------------ CLI

def test_cli_importar_gravado_e_calcular_com_qlf(exportado, tmp_path):
    p, _, exp = exportado
    runner = CliRunner()
    saida = tmp_path / "p.json"
    res = runner.invoke(app, ["importar", str(exp.caminho), "--gravado", "-s", str(saida)])
    assert res.exit_code == 0, res.output
    assert Projeto.model_validate_json(saida.read_text(encoding="utf-8")) == p
    res = runner.invoke(app, ["importar", str(exp.caminho), "-a", "QC QD-40", "-s", str(tmp_path / "qd.json")])
    assert "Modelo QLF" in res.output and "--gravado" in res.output
    res = runner.invoke(app, ["calcular", str(saida), "-s", str(tmp_path / "out"), "--no-pdf", "--no-unifilar",
                              "--no-excel"])
    assert res.exit_code == 0, res.output
    assert (tmp_path / "out" / "quadro_de_cargas_QLF.xlsx").exists()


# ------------------------------------------------------------------ planilha do usuário

@com_qlf
def test_planilha_do_usuario():
    imp = importar_qlf(QLF)
    assert len(imp.circuitos) == 28
    assert imp.quadro["fator_demanda_geral"] == pytest.approx(0.9)
    assert imp.quadro["reserva_va_total"] == pytest.approx(5000)
    assert imp.alimentador["comprimento_m"] == pytest.approx(6)
    assert imp.sistema is not None
