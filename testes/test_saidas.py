"""Fase 8 — saídas: lista de materiais, memória de cálculo, Excel, PDF e unifilar."""

import math
import xml.etree.ElementTree as ET

import openpyxl
import pdfplumber
import pytest

from quadros.io.exportar_excel import exportar_excel
from quadros.io.tabelas import carregar, tabelas_calculo
from quadros.modelos import ArranjoCabos, ConfiguracaoProjeto, EsquemaAterramento, OrigemInstalacao, SistemaTensao
from quadros.modelos import TipoCarga, Transformador
from quadros.nucleo.curto_circuito import fonte_transformador
from quadros.nucleo.dimensionamento import Contexto, dimensionar_linha
from quadros.nucleo.projeto import calcular_projeto
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio
from quadros.relatorio.comum import (AVISO, ERRO, NAO_VERIFICADO, OK, entrada_efetiva, linhas_do_projeto,
                                     nome_criterio, num, polegada, secao, texto_premissa, veredito)
from quadros.relatorio.materiais import lista_materiais, sugestao_eletroduto
from quadros.relatorio.memoria import consolidacao, memoria_linha
from quadros.relatorio.pdf import exportar_pdf
from quadros.relatorio.unifilar import unifilar_svg
from testes.cenarios import alimentador_11_1, projeto_dois_niveis

TAB = tabelas_calculo()
ELETRODUTOS, MATERIAIS = carregar("eletrodutos"), carregar("materiais")
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def caso():
    p = projeto_dois_niveis()
    r = calcular_projeto(p, TAB)
    return p, r, lista_materiais(p, r, ELETRODUTOS, MATERIAIS)


@pytest.fixture(scope="module")
def caso_com_erro():
    """Chuveiro do QGBT com disjuntor imposto de 10 A para I_b = 14,5 A: ERRO de proteção."""
    p = projeto_dois_niveis()
    qgbt = p.quadro("QGBT")
    circuitos = [c.model_copy(update={"corrente_nominal_a": 10}) if c.numero == 1 else c for c in qgbt.circuitos]
    p = p.model_copy(update={"quadros": [p.quadro("QD-40"), qgbt.model_copy(update={"circuitos": circuitos})]})
    r = calcular_projeto(p, TAB)
    return p, r, lista_materiais(p, r, ELETRODUTOS, MATERIAIS)


# =================================================================== formatação e veredito

def test_formatacao_pt_br():
    assert num(1234.567) == "1.234,57" and num(2.885, 3, "%") == "2,885 %" and num(None) == "—"
    assert secao(2.5) == "2,5" and secao(185) == "185" and secao(None) == "—"
    assert [polegada(v) for v in (0.5, 0.75, 1, 1.25, 3.5)] == ["1/2", "3/4", "1", "1 1/4", "3 1/2"]
    assert texto_premissa(None) == "—" and texto_premissa(True) == "sim" and texto_premissa(False) == "não"
    assert texto_premissa(2.0) == "2" and texto_premissa(0.25) == "0,25"
    assert texto_premissa({"tug": 20, "iluminacao": 16}) == "tug: 20 ; iluminacao: 16"
    assert texto_premissa("fase_mais_carregada") == "fase mais carregada"
    assert nome_criterio("queda_de_tensao") == "queda de tensão" and nome_criterio(None) == "—"


def test_veredito():
    base = dict(valor=1, criterio="x", item_norma="i", tabela=None, memoria={})
    assert veredito(None) == NAO_VERIFICADO
    assert veredito(ResultadoCriterio(aprovado=True, **base)) == OK
    assert veredito(ResultadoCriterio(aprovado=True, avisos=(Mensagem(Nivel.AVISO, "a"),), **base)) == AVISO
    assert veredito(ResultadoCriterio(aprovado=False, **base)) == ERRO
    assert veredito(ResultadoCriterio(aprovado=True, verificado=False, **base)) == NAO_VERIFICADO


# =================================================================== lista de materiais

def test_lista_de_materiais(caso):
    p, r, mat = caso
    linhas = list(linhas_do_projeto(p, r))
    com_disjuntor = [l for l in linhas if l.resultado.protecao is not None]
    assert sum(d["quantidade"] for d in mat.disjuntores) == len(com_disjuntor) == 39   # 2 alimentadores + 37
    geral = [d for d in mat.disjuntores if d["corrente_nominal_a"] == 225]
    assert geral == [{"dispositivo": "disjuntor_iec_60947_2", "corrente_nominal_a": 225, "polos": 3, "curva": "—",
                      "quantidade": 1}]
    fase95 = next(c for c in mat.cabos if c["funcao"] == "fase" and c["secao"] == "95")
    assert fase95["metros"] == pytest.approx(3 * 30)               # alimentador do QD-40, contado uma vez
    assert any(c["funcao"] == "multipolar" for c in mat.cabos)     # motores em cabo multipolar
    peso = 0.0
    for l in linhas:
        res, e = l.resultado, l.entrada
        if res.secao_fase:
            peso += (res.secao_fase * res.polos + (res.secao_neutro or 0) + (res.secao_pe or 0)) * e.comprimento_m
    assert mat.peso_cobre_kg == pytest.approx(peso * MATERIAIS["densidade_cobre_kg_por_mm2_m"])
    assert mat.eletrodutos == [{"bitola": '16 mm (1/2")', "metros": pytest.approx(940)}]
    assert any("um por circuito" in o for o in mat.observacoes)
    assert any("0,6/1 kV" in o for o in mat.observacoes)          # alimentadores fora do catálogo BWF


def test_sugestao_de_eletroduto():
    alim = alimentador_11_1()
    assert sugestao_eletroduto(alim.model_copy(update={"eletroduto_diametro_interno_mm": 75.4}), 5, 185,
                               ELETRODUTOS, MATERIAIS)[0] == "Ø int. 75,4 mm"
    assert sugestao_eletroduto(alim, 5, 185, ELETRODUTOS, MATERIAIS)[0] is None
    pvc = projeto_dois_niveis().quadro("QD-40").circuitos[0]
    assert sugestao_eletroduto(pvc, 3, 2.5, ELETRODUTOS, MATERIAIS)[0] == '16 mm (1/2")'
    assert sugestao_eletroduto(pvc, 2, 2.5, ELETRODUTOS, MATERIAIS)[0] == '16 mm (1/2")'   # mínimo da tabela: 3
    assert sugestao_eletroduto(pvc, 9, 16, ELETRODUTOS, MATERIAIS)[0] == '41 mm (1 1/2")'
    fora, motivo = sugestao_eletroduto(pvc, 12, 400, ELETRODUTOS, MATERIAIS)
    assert fora is None and "fora do catálogo" in motivo


def test_materiais_cabo_multipolar_e_enterrado():
    alim = alimentador_11_1().model_copy(update={"arranjo": ArranjoCabos.MULTIPOLAR, "diretamente_enterrado": True,
                                                 "corrente_nominal_a": None, "espacamento_cabos_enterrados": "um_diametro"})
    p = projeto_dois_niveis()
    qd40 = p.quadro("QD-40").model_copy(update={"alimentador": alim})
    p = p.model_copy(update={"quadros": [qd40, p.quadro("QGBT")]})
    r = calcular_projeto(p, TAB)
    mat = lista_materiais(p, r, ELETRODUTOS, MATERIAIS)
    desc = r.quadros["QD-40"].alimentador.descricao_cabos
    assert {"isolacao": "EPR/XLPE 0,6/1kV", "funcao": "multipolar", "secao": desc, "metros": 150} in mat.cabos
    assert not any("QD-40 — alimentador" in o for o in mat.observacoes)   # diretamente enterrado: sem eletroduto


# =================================================================== memória de cálculo

def a11():
    fonte, _ = fonte_transformador(Transformador(potencia_kva=112.5, impedancia_pct=4), SistemaTensao.V127_220)
    ctx = Contexto(SistemaTensao.V127_220, EsquemaAterramento.TN_S, OrigemInstalacao.A_TRAFO_PROPRIO, fonte, 0, 150)
    linha = alimentador_11_1().model_copy(update={"tempo_atuacao_s": 0.2, "disparo_magnetico_multiplo": 5,
                                                  "eletroduto_diametro_interno_mm": 75.4,
                                                  "eletroduto_trecho_max_m": 10, "eletroduto_curvas_90": 1})
    return dimensionar_linha(linha, identificacao="A11", descricao="A.11", polos=3, tem_neutro=True,
                             tipos_carga=[TipoCarga.QUADRO], corrente_projeto_a=59_891.2 / (math.sqrt(3) * 220),
                             fator_potencia=0.92, terminal=False, contexto=ctx, config=ConfiguracaoProjeto(), tab=TAB,
                             queda_admissivel_pct=3.0)


def test_memoria_A11_tem_os_seis_criterios():
    blocos = memoria_linha(a11())
    titulos = [b.titulo for b in blocos]
    for prefixo in ("1.", "2.", "3.", "4.", "5.", "6."):
        assert any(t.startswith(prefixo) for t in titulos), prefixo
    por_titulo = {b.titulo: b for b in blocos}
    queda = por_titulo["3. Queda de tensão"]
    assert queda.veredito == AVISO and "2,885 %" in queda.resultado
    assert any("ΔV = 1,732 × 157,17 × 0,150" in v for v in queda.valores)
    assert any("120 mm²" in v for v in queda.valores)                      # fórmula simplificada das planilhas
    amp = por_titulo["2. Capacidade de condução de corrente"]
    assert amp.tabela.startswith("Tabelas 37") and any("238,9" in v for v in amp.valores)
    curto = por_titulo["4. Curto-circuito — fase"]
    assert curto.veredito == OK and any("7.381 A" in v for v in curto.valores)
    choque = por_titulo["6. Proteção contra choques (seccionamento automático)"]
    assert choque.veredito == OK and "1.575 A" in choque.resultado
    ocupacao = por_titulo["Eletroduto — ocupação"]
    assert ocupacao.veredito == OK and "%" in ocupacao.resultado
    assert por_titulo["Eletroduto — trechos e curvas"].veredito == OK
    assert por_titulo["Raio de curvatura"].veredito == NAO_VERIFICADO
    assert all(b.item_norma for b in blocos)
    consolidado = consolidacao(a11())
    assert "critério dominante: queda de tensão" in consolidado
    assert any("185" in t for t in consolidado) and any("163,4 A" in t for t in consolidado)


def test_memoria_de_linha_sem_secao(caso):
    _, r, _ = caso
    reserva = r.quadros["QD-40"].circuitos[40]
    assert memoria_linha(reserva) == []
    nao_verificado = memoria_linha(r.quadros["QD-40"].circuitos[1])
    curto = next(b for b in nao_verificado if b.titulo.startswith("4. "))
    assert curto.veredito == NAO_VERIFICADO and curto.resultado.startswith("não verificado")


# =================================================================== Excel

def test_excel(caso, tmp_path):
    p, r, mat = caso
    caminho = exportar_excel(p, r, mat, tmp_path / "quadro.xlsx")
    wb = openpyxl.load_workbook(caminho)
    assert wb.sheetnames == ["Resumo", "MEMÓRIA DE CÁLCULO", "QGBT", "QD-40", "Mensagens", "Materiais"]
    sem = openpyxl.load_workbook(exportar_excel(p, r, mat, tmp_path / "sem.xlsx", auditoria=False))
    assert sem.sheetnames == ["Resumo", "QGBT", "QD-40", "Mensagens", "Materiais"]
    ws = wb["QD-40"]
    cab = [c.value for c in ws[4]]
    for titulo in ("Circuito", "FCA", "FCT", "Disjuntor (A)", "Seção adotada (mm²)", "Critério dominante",
                   "Descrição do circuito", "Capacidade de condução", "Queda de tensão", "Status"):
        assert titulo in cab, titulo
    col = {t: i for i, t in enumerate(cab)}
    linhas = {row[0].value: row for row in ws.iter_rows(min_row=5, max_row=44)}
    assert len(linhas) == 40
    c1 = linhas["1"]
    assert c1[col["Descrição do circuito"]].value == r.quadros["QD-40"].circuitos[1].descricao_cabos
    assert c1[col["Curto-circuito (fase)"]].value == NAO_VERIFICADO
    assert c1[col["Capacidade de condução"]].value == OK
    assert c1[col["Capacidade de condução"]].fill.fgColor.rgb.endswith("C6EFCE")
    assert c1[col["I_b (A)"]].value == pytest.approx(r.quadros["QD-40"].circuitos[1].corrente_projeto_a)  # sem arredondar
    assert linhas["40"][col["Status"]].value == OK and linhas["40"][col["Disjuntor (A)"]].value is None
    qgbt = wb["QGBT"]
    cab_q = [c.value for c in qgbt[4]]
    c3 = next(row for row in qgbt.iter_rows(min_row=5) if row[0].value == "QD-40-ALIM")
    assert c3[cab_q.index("Curva")].value == "—"                  # dados de linha do alimentador do QD-40
    assert c3[cab_q.index("Quadros (VA)")].value == pytest.approx(r.quadros["QD-40"].demanda.valor)
    assert wb["Resumo"]["A3"].value is None
    assert wb["Materiais"]["A1"].value == "Cabos"


def test_excel_com_erro(caso_com_erro, tmp_path):
    p, r, mat = caso_com_erro
    assert r.status == ERRO
    wb = openpyxl.load_workbook(exportar_excel(p, r, mat, tmp_path / "erro.xlsx"))
    assert "não emitir" in wb["Resumo"]["A3"].value
    niveis = [row[0].value for row in wb["Mensagens"].iter_rows(min_row=2)]
    assert "ERRO" in niveis


# =================================================================== PDF

def _texto_pdf(caminho):
    with pdfplumber.open(caminho) as pdf:
        return len(pdf.pages), "\n".join(pg.extract_text() or "" for pg in pdf.pages)


def test_pdf(caso, tmp_path):
    p, r, mat = caso
    paginas, texto = _texto_pdf(exportar_pdf(p, r, mat, tmp_path / "memoria.pdf"))
    assert paginas > len(list(linhas_do_projeto(p, r)))           # ao menos uma página por linha
    for trecho in ("Memória de cálculo", "Premissas de projeto", "Quadro QD-40", "Consolidação",
                   "3. Queda de tensão", "Lista de materiais", "Peso total de cobre", "critério dominante"):
        assert trecho in texto, trecho
    assert "PRELIMINAR" not in texto
    assert "SituacaoChoque" not in texto and "TipoCarga" not in texto


def test_pdf_preliminar_com_erro(caso_com_erro, tmp_path):
    p, r, mat = caso_com_erro
    _, texto = _texto_pdf(exportar_pdf(p, r, mat, tmp_path / "erro.pdf"))
    assert "PRELIMINAR" in texto and "não-conformidade" in texto


# =================================================================== unifilar

def test_unifilar(caso):
    p, r, _ = caso
    raiz = ET.fromstring(unifilar_svg(p, r, "QD-40"))
    ramos = raiz.findall(f"{SVG}g")
    assert len(ramos) == 40
    textos = ["".join(t.itertext()) for t in raiz.iter(f"{SVG}text")]
    assert any(t.startswith("Alimentação: de QGBT, circuito 3") for t in textos)
    assert any("Barramento" in t for t in textos)
    reserva = next(g for g in ramos if g.get("data-numero") == "40")
    assert reserva.find(f"{SVG}line").get("stroke-dasharray")
    motor = next(g for g in ramos if g.get("data-numero") == "6")
    assert any("3F#" in "".join(t.itertext()) for t in motor.iter(f"{SVG}text"))
    assert any(t == "ABC" for t in ("".join(x.itertext()) for x in motor.iter(f"{SVG}text")))
    qgbt = ET.fromstring(unifilar_svg(p, r, "QGBT"))
    assert float(qgbt.get("width")) >= 720
    ramo3 = next(g for g in qgbt.findall(f"{SVG}g") if g.get("data-numero") == "3")
    rotulos = ["".join(t.itertext()) for t in ramo3.iter(f"{SVG}text")]
    assert "225 A 3P" in rotulos and any("→ QD-40" in t for t in rotulos)
    assert any("origem da instalação" in t for t in ("".join(x.itertext()) for x in qgbt.iter(f"{SVG}text")))


def test_unifilar_com_erro_e_descricao_longa(caso_com_erro):
    p, r, _ = caso_com_erro
    raiz = ET.fromstring(unifilar_svg(p, r, "QGBT"))
    ramo1 = next(g for g in raiz.findall(f"{SVG}g") if g.get("data-numero") == "1")
    assert ramo1.get("data-status") == "ERRO" and ramo1.find(f"{SVG}line").get("stroke") == "#c00000"
    longo = p.quadro("QGBT").circuitos[1].model_copy(update={"descricao": "Iluminação externa do estacionamento norte"})
    assert len(entrada_efetiva(p, longo).descricao) > 34
