"""Gera o modelo vazio `quadros/dados/planilha/modelo_qlf.xlsx` a partir de uma planilha preenchida no modelo QLF.

Uso:  python validacao/criar_modelo_qlf.py <planilha QLF preenchida>

- apaga os dados do projeto: local, identificação, cargas, FP, fases, descrição, comprimento, FCT, FCA, queda,
  I_cc, tempo, I²t e o rodapé (reserva, demanda, método, comprimento, queda, fatores, I_cc e tempo do alimentador);
- devolve a fórmula às células em que um valor foi digitado por cima dela (ex.: disjuntor), copiando a fórmula
  da mesma coluna de outra linha;
- estende a todas as linhas de circuito as fórmulas dos critérios ① a ⑤ e o que depende delas (SEÇÃO, colunas
  BT a CD): na planilha de origem elas só existem nas linhas preenchidas. Essas fórmulas e as do EQUILÍBRIO DE
  FASES ganham a guarda IF($AV="","",…), para a linha sem carga (vazia, ou reserva com as fases marcadas) ficar
  em branco em vez de dar #VALOR!;
- remove a aba PJLF (dados de outra obra, que nenhuma fórmula usa) e os nomes de autor das propriedades do arquivo.
As abas de tabela (DISJUNTORES, CAP CONDUÇÃO, R E X…) ficam como estão.
"""

from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
from openpyxl.formula.translate import Translator
from openpyxl.utils import column_index_from_string

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from quadros.io.importar_qlf import layout_qlf  # noqa: E402

DESTINO = RAIZ / "quadros" / "dados" / "planilha" / "modelo_qlf.xlsx"
ABAS_REMOVIDAS = ["PJLF"]


def _formula(v) -> bool:
    return isinstance(v, str) and v.startswith("=")


def main(origem: Path) -> None:
    lay = layout_qlf()
    wb = openpyxl.load_workbook(origem)
    ws = wb[lay["aba"]]
    for cel in lay["celulas_cabecalho"].values():
        ws[cel] = None
    primeira, ultima = lay["primeira_linha_circuito"], lay["ultima_linha_circuito"]
    for c in range(2, ws.max_column + 1):
        fonte = next((r for r in range(primeira, ultima + 1) if _formula(ws.cell(r, c).value)), None)
        for r in range(primeira, ultima + 1):
            cel = ws.cell(r, c)
            if cel.value is None or _formula(cel.value):
                continue
            if fonte is not None:
                origem_f = ws.cell(fonte, c)
                cel.value = Translator(origem_f.value, origin=origem_f.coordinate).translate_formula(cel.coordinate)
            else:
                cel.value = None
    _estender_criterios(ws, lay, primeira, ultima)
    total = ultima + 1
    for campo, spec in lay["rodape"].items():
        if "celula" in spec:
            ws[spec["celula"]] = None
            continue
        for r in range(total + 1, total + 15):
            for c in range(1, ws.max_column + 1):
                t = ws.cell(r, c).value
                if isinstance(t, str) and _norm(t).startswith(_norm(spec["rotulo"])):
                    alvo = ws.cell(r, column_index_from_string(spec["coluna_valor"]))
                    if not _formula(alvo.value):
                        alvo.value = None
    for nome in ABAS_REMOVIDAS:
        if nome in wb.sheetnames:
            del wb[nome]
    wb.properties.creator = "Quadros NBR 5410"
    wb.properties.lastModifiedBy = None
    wb.properties.title = "Modelo de quadro de cargas (QLF)"
    wb.active = wb.sheetnames.index(lay["aba"])
    wb.save(DESTINO)
    print(f"modelo gravado em {DESTINO.relative_to(RAIZ)}")


def _estender_criterios(ws, lay, primeira: int, ultima: int) -> None:
    from quadros.io.importar_quadro import _achar_colunas
    cols = _achar_colunas(ws, lay["campos_calculados"])
    colunas = [*cols["equilibrio"], cols["secao_circuito"][0], *range(cols["secao_minima"][0], cols["cabos"][0] + 1)]
    for c in colunas:
        origem = ws.cell(primeira, c)
        if not _formula(origem.value):
            continue
        corpo = origem.value[1:]
        guarda = f'IF($AV{primeira}="","",'
        if corpo.startswith(guarda):
            corpo = corpo[len(guarda):-1]
        modelo = f'=IF($AV{primeira}="","",{corpo})'
        for r in range(primeira, ultima + 1):
            alvo = ws.cell(r, c)
            alvo.value = Translator(modelo, origin=origem.coordinate).translate_formula(alvo.coordinate)


def _norm(t: str) -> str:
    from quadros.io.tabelas import normalizar_texto
    return normalizar_texto(t)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
