"""Reprodutibilidade: reimportar a planilha e o PDF gera exatamente os JSON gravados.

Os testes só rodam se as fontes estiverem acessíveis (variáveis de ambiente ou caminho padrão).
"""

import os
from pathlib import Path

import pytest

from quadros.io import extrair_norma, importar_planilha
from quadros.io.tabelas import PASTA_NBR, PASTA_REFERENCIA, ler_json

PLANILHA = Path(os.environ.get(
    "QUADROS_PLANILHA_REV12",
    str(Path.home()) + r"\Documents\Dimensionamento de cabos\QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx"))
PDF = Path(os.environ.get("QUADROS_PDF_NBR5410", str(Path.home()) + r"\Documents\Normas\NBR5410_comentada.pdf"))


@pytest.mark.skipif(not PLANILHA.exists(), reason="planilha rev12 não disponível")
def test_reimportar_planilha_e_deterministico(monkeypatch, tmp_path):
    import openpyxl
    wb = openpyxl.load_workbook(PLANILHA, data_only=True)
    bruto, info = importar_planilha.extrair_ampacidade(
        importar_planilha.achar_aba(wb, "CAP CONDUCAO 70"), "tabela_36_ampacidade_pvc")
    canonica = importar_planilha.canonica_ampacidade(bruto, info, "PVC")
    gravada = ler_json(PASTA_NBR / "tabela_36_ampacidade_pvc.json")
    assert canonica["valores"] == gravada["valores"]
    assert canonica["correcoes"] == gravada["correcoes"]


@pytest.mark.skipif(not PLANILHA.exists(), reason="planilha rev12 não disponível")
def test_defeitos_do_roteiro_detectados_nas_formulas():
    achados = importar_planilha.analisar_formulas(PLANILHA)
    roteiro = {a["roteiro"] for a in achados}
    for item in ("8.2", "8.3", "8.4", "8.5", "8.9"):
        assert item in roteiro, f"defeito {item} não detectado"


@pytest.mark.skipif(not PDF.exists(), reason="PDF da NBR 5410 não disponível")
def test_reextrair_pdf_e_deterministico():
    pdfplumber = pytest.importorskip("pdfplumber")
    with pdfplumber.open(PDF) as pdf:
        paginas = [p.extract_text() or "" for p in pdf.pages[100:125]]
    # páginas 101-125 contêm as Tabelas 36 a 48
    for n in (36, 37, 38, 39):
        nova = extrair_norma.extrair_ampacidade(paginas, n)
        gravada = ler_json(PASTA_REFERENCIA / f"tabela_{n}.json")
        assert nova["valores"] == gravada["valores"], f"Tabela {n}"


def test_combinar_milhares_resolve_espacos():
    anterior = [765, 685, 696, 623, 998, 879, 825, 725, 1122, 923, 711, 596]
    tokens = "885 792 805 721 1 158 1020 952 837 1 311 1 074 811 679".split()
    assert extrair_norma._combinar_milhares(tokens, 12, anterior) == [
        885, 792, 805, 721, 1158, 1020, 952, 837, 1311, 1074, 811, 679]


def test_combinar_milhares_ambiguo_falha():
    with pytest.raises(extrair_norma.ErroExtracao):
        extrair_norma._combinar_milhares("1 100 1 200".split(), 3, None)
