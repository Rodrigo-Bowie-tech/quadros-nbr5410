"""Fase 9 — sugestão de correção em todo ERRO, importação da aba QUADRO DE CARGA, validação contra a rev12 e CLI.

Os testes que leem as planilhas do usuário só rodam se elas estiverem acessíveis (variáveis de ambiente ou caminho
padrão), como em test_importacao.
"""

import json
import math
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from quadros.cli.app import app
from quadros.io.importar_quadro import (BLOQUEANTE, PREMISSA, ErroImportacao, Importacao, LinhaImportada,
                                        campos_faltando, importar_quadro, relatorio_importacao, sem_comentarios)
from quadros.io.tabelas import tabelas_calculo
from quadros.modelos import SistemaTensao, TipoCarga
from quadros.nucleo.dimensionamento import dimensionar_linha
from quadros.nucleo.projeto import calcular_projeto
from quadros.nucleo.resultado import Mensagem, Nivel
from testes.cenarios import alimentador_11_1, projeto_dois_niveis
from testes.test_quadro_projeto import CFG, ctx

TAB = tabelas_calculo()
REV12 = Path(os.environ.get(
    "QUADROS_PLANILHA_REV12",
    str(Path.home()) + r"\Documents\Dimensionamento de cabos\QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx"))
BAIXADO = Path(os.environ.get(
    "QUADROS_PLANILHA_BAIXADO",
    str(Path.home()) + r"\Documents\Dimensionamento de cabos\Quadro de cargas\QUADRO DE CARGA_baixado.xlsx"))
RESOLUCOES = Path(__file__).parents[1] / "validacao" / "rev12_resolucoes.json"
com_rev12 = pytest.mark.skipif(not REV12.exists(), reason="planilha rev12 não disponível")
com_baixado = pytest.mark.skipif(not BAIXADO.exists(), reason="planilha 'baixado' não disponível")
runner = CliRunner()


def completo_rev12() -> dict:
    """Complemento que torna o quadro da rev12 calculável: resoluções + comprimento/método dos circuitos 2 a 100."""
    comp = json.loads(RESOLUCOES.read_text(encoding="utf-8"))
    comp["circuitos"].update({str(n): {"comprimento_m": 20, "metodo_referencia": "B1"} for n in (2, 3)})
    comp["circuitos"].update({str(n): {"comprimento_m": 20, "metodo_referencia": "B1", "reserva": True}
                              for n in (4, 98, 99, 100)})
    return comp


# =================================================================== roteiro 9: todo ERRO sugere correção

def test_mensagem_mostra_sugestao():
    m = Mensagem(Nivel.ERRO, "x > y", "NBR 5410:2004, 6.2.7", sugestao="seção maior")
    assert str(m) == "ERRO: x > y [NBR 5410:2004, 6.2.7] → sugestão: seção maior"
    assert Mensagem(Nivel.AVISO, "z").sugestao is None


def _erros(resultado):
    linhas = [rq.alimentador for rq in resultado.quadros.values()]
    linhas += [r for rq in resultado.quadros.values() for r in rq.circuitos.values()]
    msgs = [m for rq in resultado.quadros.values() for m in rq.mensagens]
    msgs += [m for r in linhas if r is not None for m in r.mensagens]
    return [m for m in msgs if m.nivel == Nivel.ERRO]


def test_todo_erro_dos_cenarios_tem_sugestao():
    """Cenários que forçam ERRO em critérios diferentes: proteção, ampacidade, queda, seção sem solução."""
    p = projeto_dois_niveis()
    qgbt, qd40 = p.quadro("QGBT"), p.quadro("QD-40")
    circ = [c.model_copy(update={"corrente_nominal_a": 10}) if c.numero == 1 else c for c in qgbt.circuitos]
    longo = [c.model_copy(update={"eletroduto_trecho_max_m": 40, "eletroduto_curvas_90": 4}) for c in qd40.circuitos]
    p = p.model_copy(update={"quadros": [qd40.model_copy(update={"circuitos": longo}),
                                         qgbt.model_copy(update={"circuitos": circ})]})
    erros = _erros(calcular_projeto(p, TAB))
    assert {m.item_norma for m in erros} >= {"NBR 5410:2004, 6.2.11.1.6 b)"} or len(erros) >= 3
    assert all(m.sugestao for m in erros), [str(m) for m in erros if not m.sugestao]


def test_sem_secao_nao_adota_condutor():
    """Nenhuma seção até 630 mm² atende: o programa não cai em 2,5 mm² e verifica lá (defeito da Fase 7)."""
    r = dimensionar_linha(alimentador_11_1(), identificacao="A", descricao="grande", polos=3, tem_neutro=True,
                          tipos_carga=[TipoCarga.QUADRO], corrente_projeto_a=1500, fator_potencia=0.92,
                          terminal=False, contexto=ctx(), config=CFG, tab=TAB, queda_admissivel_pct=3.0)
    assert r.secao_fase is None and r.status == "ERRO"
    final = [m for m in r.mensagens if "seção não adotada" in m.texto]
    assert final and "paralelo" in final[0].sugestao
    assert "queda_acumulada" not in r.criterios and "sobrecarga" not in r.criterios


# =================================================================== importação: funções puras

def _linha(faltando, **dados):
    return LinhaImportada(numero=1, linha_planilha=5, dados=dados, faltando=list(faltando))


def test_campos_faltando_e_comentarios():
    li = _linha(["cargas", "comprimento_m"])
    assert campos_faltando(li, {}) == ["cargas", "comprimento_m"]
    assert campos_faltando(li, {"cargas": [], "comprimento_m": 10}) == ["cargas"]      # lista vazia não supre
    assert campos_faltando(li, {"reserva": True, "comprimento_m": 10}) == []          # reserva supre as cargas
    assert sem_comentarios({"_obs": "x", "a": 1, "b": None}) == {"a": 1}


def _importacao_minima(**kw):
    base = dict(arquivo="x.xlsx", identificacao="QD", local="", sistema=SistemaTensao.V127_220,
                circuitos=[_linha(["comprimento_m"], numero=1, descricao="TUG", polos=1, fases=["A"],
                                  metodo_referencia="B1", queda_admissivel_pct=4,
                                  cargas=[{"descricao": "TUG", "tipo": "tug", "potencia_w": 1000,
                                           "fator_potencia": 0.92}])],
                alimentador={"metodo_referencia": "B1", "comprimento_m": 30, "queda_admissivel_pct": 2},
                alimentador_faltando=[], quadro={}, pendencias=[], calculados={}, celulas={})
    return Importacao(**{**base, **kw})


def test_montar_projeto_exige_complemento_e_aceita_comentarios():
    imp = _importacao_minima()
    with pytest.raises(ErroImportacao) as e:
        imp.montar_projeto()
    assert {p.campo for p in e.value.pendencias} == {"nome", "origem_instalacao", "comprimento_m"}
    modelo = imp.modelo_completar()
    assert modelo["circuitos"] == {"1": {"comprimento_m": None}} and "_ajuda" in modelo
    proj = imp.montar_projeto({"projeto": {"nome": "P", "origem_instalacao": "B", "_nota": "comentário"},
                               "circuitos": {"1": {"comprimento_m": 12, "_porque": "medido em planta"}}})
    assert proj.quadros[0].circuitos[0].comprimento_m == 12
    assert calcular_projeto(proj, TAB).quadros["QD"].circuitos[1].secao_fase == 2.5


def test_montar_projeto_sem_sistema():
    imp = _importacao_minima(sistema=None, circuitos=[])
    assert "quadro" in imp.modelo_completar()
    with pytest.raises(ErroImportacao) as e:
        imp.montar_projeto({"projeto": {"nome": "P", "origem_instalacao": "B"}})
    assert [p.campo for p in e.value.pendencias] == ["sistema_tensao"]


# =================================================================== importação das planilhas reais

@com_rev12
def test_importa_rev12():
    imp = importar_quadro(REV12)
    assert [c.numero for c in imp.circuitos] == [1, 2, 3, 4, 98, 99, 100]
    c1 = imp.linha(1).dados
    assert c1["polos"] == 3 and c1["comprimento_m"] == 160 and c1["metodo_referencia"] == "B1"
    assert sum(k["potencia_w"] * k.get("quantidade", 1) for k in c1["cargas"]) == 304_000
    assert "linha_subterranea" in imp.linha(1).faltando                       # SUBTERRÂNEA com B1: conflito
    assert set(imp.linha(2).faltando) == {"comprimento_m", "metodo_referencia"}
    assert "cargas" in imp.linha(4).faltando                                  # quantidade sem potência unitária
    assert imp.sistema == SistemaTensao.V127_220
    assert imp.alimentador["comprimento_m"] == 140 and imp.alimentador["metodo_referencia"] == "F"
    assert any(p.campo == "origem_instalacao" for p in imp.bloqueantes)
    assert any(p.nivel == PREMISSA and "TN-S" in p.texto for p in imp.pendencias)
    assert "pendência" in relatorio_importacao(imp).lower()


@com_baixado
def test_importa_planilha_vazia_baixado():
    imp = importar_quadro(BAIXADO)
    assert imp.circuitos == []
    campos = {p.campo for p in imp.bloqueantes}
    assert {"sistema_tensao", "comprimento_m", "metodo_referencia", "origem_instalacao"} <= campos
    assert all(p.nivel == BLOQUEANTE for p in imp.bloqueantes)


# =================================================================== validação contra a rev12

@pytest.fixture(scope="module")
def validacao():
    if not REV12.exists():
        pytest.skip("planilha rev12 não disponível")
    from quadros.io.validar_planilha import validar_planilha
    return validar_planilha(REV12, json.loads(RESOLUCOES.read_text(encoding="utf-8")), tab=TAB)


def _comp(val, celula):
    return next(c for c in val.comparacoes if c.celula == celula)


def test_validacao_rev12_numero_a_numero(validacao):
    from quadros.io.validar_planilha import DIVERGE, ERRO_PLANILHA, IGUAL, SO_PROGRAMA
    v = validacao
    ib = _comp(v, "BF5")                                                     # 8.4: divisor fixo 381
    assert ib.situacao == DIVERGE and "8.4" in ib.itens
    assert ib.programa == pytest.approx(304_000 / (math.sqrt(3) * 220), abs=0.01)
    assert _comp(v, "BU5").situacao == IGUAL                                 # fórmula da planilha reproduzida
    bp = _comp(v, "BP5")
    assert bp.situacao == DIVERGE and "1.000 mm²" in bp.explicacao and "8.1" in bp.itens
    assert _comp(v, "BR5").situacao == ERRO_PLANILHA and "8.9" in _comp(v, "BR5").itens   # CONTARVALORES
    bf = _comp(v, "BF105")
    assert bf.situacao == ERRO_PLANILHA and "8.2" in bf.itens
    assert bf.programa == pytest.approx(v.corrente_alimentador["fase_mais_carregada"])
    assert _comp(v, "BI106").situacao == SO_PROGRAMA                         # desvio entre fases
    for cel in ("AP5", "AR5", "BI5", "BI6", "BI7", "AR105"):
        assert _comp(v, cel).situacao == IGUAL, cel
    # toda divergência e todo erro da planilha têm explicação e causa classificada
    for c in v.comparacoes:
        if c.situacao in (DIVERGE, ERRO_PLANILHA):
            assert c.explicacao and c.itens, c


def test_validacao_alimentador_sem_secao(validacao):
    a = validacao.alimentador
    assert a.secao_fase is None and a.protecao.valor == 1200
    assert all(m.sugestao for m in a.mensagens if m.nivel == Nivel.ERRO)


def test_relatorio_validacao(validacao):
    from quadros.relatorio.validacao import relatorio_validacao
    md = relatorio_validacao(validacao)
    assert "## Divergências por item da seção 8" in md and "8.4 — tensão fixa" in md
    assert "linha_subterranea" in md and "Fora da seção 8" in md
    assert "Sem causa classificada" not in md
    assert "→ *condutores em paralelo" in md


@com_rev12
def test_validacao_equivale_ao_calculo_do_projeto():
    """O que a validação dimensiona é o mesmo que calcular_projeto calcula com o mesmo complemento."""
    from quadros.io.validar_planilha import validar_planilha
    comp = completo_rev12()
    val = validar_planilha(REV12, comp, tab=TAB)
    proj = importar_quadro(REV12).montar_projeto(comp)
    rq = calcular_projeto(proj, TAB).quadros[proj.quadros[0].identificacao]
    assert rq.alimentador.corrente_projeto_a == pytest.approx(val.alimentador.corrente_projeto_a)
    assert rq.alimentador.protecao.valor == val.alimentador.protecao.valor
    for n in (1, 2, 3):
        a, b = rq.circuitos[n], val.linhas[n].resultado
        assert a.secao_fase == b.secao_fase and a.protecao.valor == b.protecao.valor, n
        assert a.queda_trecho_pct == pytest.approx(b.queda_trecho_pct) if a.queda_trecho_pct else True
    assert rq.circuitos[2].secao_fase is not None


# =================================================================== CLI

def test_cli_calcular_codigos_de_saida(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(projeto_dois_niveis().model_dump_json(), encoding="utf-8")
    r = runner.invoke(app, ["calcular", str(ok), "-s", str(tmp_path / "saida"), "--no-pdf"])
    assert r.exit_code == 0, r.output
    assert {"quadro_de_cargas.xlsx", "unifilar_QGBT.svg", "unifilar_QD-40.svg"} <= \
        {f.name for f in (tmp_path / "saida").iterdir()}
    assert "QGBT" in r.output and "alimentador" in r.output

    p = projeto_dois_niveis()
    qgbt = p.quadro("QGBT")
    circ = [c.model_copy(update={"corrente_nominal_a": 10}) if c.numero == 1 else c for c in qgbt.circuitos]
    p = p.model_copy(update={"quadros": [p.quadro("QD-40"), qgbt.model_copy(update={"circuitos": circ})]})
    erro = tmp_path / "erro.json"
    erro.write_text(p.model_dump_json(), encoding="utf-8")
    r = runner.invoke(app, ["calcular", str(erro), "-s", str(tmp_path / "s2"), "--no-pdf", "--no-excel",
                            "--no-unifilar"])
    assert r.exit_code == 1 and "sugestão:" in r.output

    ruim = tmp_path / "ruim.json"
    ruim.write_text('{"nome": "x"}', encoding="utf-8")
    assert runner.invoke(app, ["calcular", str(ruim)]).exit_code == 2
    ruim.write_text("{", encoding="utf-8")
    assert runner.invoke(app, ["calcular", str(ruim)]).exit_code == 2


def test_cli_tabelas():
    r = runner.invoke(app, ["tabelas"])
    assert r.exit_code == 0 and "normativa" in r.output


@com_rev12
def test_cli_importar_e_validar(tmp_path):
    saida = tmp_path / "rev12.json"
    r = runner.invoke(app, ["importar", str(REV12), "-s", str(saida)])
    assert r.exit_code == 2 and not saida.exists()
    modelo = json.loads((tmp_path / "rev12_completar.json").read_text(encoding="utf-8"))
    assert modelo["projeto"]["origem_instalacao"] is None and "2" in modelo["circuitos"]

    parcial = tmp_path / "parcial.json"                                       # o que já foi preenchido fica
    parcial.write_text(json.dumps({"projeto": {"nome": "P"}}), encoding="utf-8")
    r = runner.invoke(app, ["importar", str(REV12), "-c", str(parcial), "-s", str(saida)])
    assert r.exit_code == 2
    assert json.loads((tmp_path / "rev12_completar.json").read_text(encoding="utf-8"))["projeto"]["nome"] == "P"

    comp = tmp_path / "completo.json"
    comp.write_text(json.dumps(completo_rev12()), encoding="utf-8")
    r = runner.invoke(app, ["importar", str(REV12), "-c", str(comp), "-s", str(saida)])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["calcular", str(saida), "-s", str(tmp_path / "s"), "--no-pdf", "--no-excel",
                            "--no-unifilar"])
    assert r.exit_code == 1 and "condutores em paralelo" in r.output     # 304 kVA e 354 kVA sem condutor único

    md = tmp_path / "VAL.md"
    r = runner.invoke(app, ["validar", str(REV12), "-r", str(RESOLUCOES), "-s", str(md)])
    assert r.exit_code == 0 and "igual:" in r.output and md.read_text(encoding="utf-8").startswith("# Validação")


@com_baixado
def test_cli_validar_sem_sistema(tmp_path):
    r = runner.invoke(app, ["validar", str(BAIXADO), "-s", str(tmp_path / "v.md")])
    assert r.exit_code == 2
