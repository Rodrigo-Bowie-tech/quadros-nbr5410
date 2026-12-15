"""Interface gráfica: a ponte projeto ↔ grades (funções puras) e a página Streamlit rodada pelo AppTest."""

import json
import os
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from quadros.interface.grade import (CAMPOS_AVANCADOS, Alimentador, Circuito, cargas_para_linhas,
                                     circuitos_para_linhas, de_legivel, legivel, linhas_para_cargas,
                                     linhas_para_circuitos, linhas_resultado, projeto_vazio, quadro_da_importacao,
                                     tipo_campo, validar_projeto)
from quadros.io.tabelas import tabelas_calculo
from quadros.modelos import ConfiguracaoProjeto, Projeto
from quadros.nucleo.projeto import calcular_projeto
from testes.cenarios import projeto_dois_niveis

APP = str(Path(__file__).parents[1] / "quadros" / "interface" / "app.py")
REV12 = Path(os.environ.get(
    "QUADROS_PLANILHA_REV12",
    str(Path.home()) + r"\Documents\Dimensionamento de cabos\QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx"))
com_rev12 = pytest.mark.skipif(not REV12.exists(), reason="planilha rev12 não disponível")


# =================================================================== grades (sem Streamlit)

def _ida_e_volta(dados):
    for q in dados["quadros"]:
        base = q["circuitos"]
        cargas, avisos = linhas_para_cargas(cargas_para_linhas(base))
        assert avisos == []
        q["circuitos"] = linhas_para_circuitos(circuitos_para_linhas(base), base, cargas)
    return dados


def test_grade_ida_e_volta_preserva_o_projeto():
    p = projeto_dois_niveis()
    dados = p.model_dump(mode="json")
    dados["quadros"][0]["circuitos"][0]["eletroduto_curvas_90"] = 2          # campo fora da grade
    p = Projeto.model_validate(dados)
    novo, erros = validar_projeto(_ida_e_volta(p.model_dump(mode="json")))
    assert erros == [] and novo == p


def test_grade_celulas_vazias_e_linhas_novas():
    base = [{"numero": 1, "descricao": "TUG", "polos": 1, "fases": ["A"], "comprimento_m": 10,
             "metodo_referencia": "B1", "corrente_nominal_a": 20, "tdh_terceira_harmonica_pct": 20,
             "cargas": [{"descricao": "TUG", "tipo": "tug", "potencia_w": 100}]}]
    linhas = circuitos_para_linhas(base)
    assert linhas[0]["fases"] == "A" and linhas[0]["_base"] == 0
    linhas[0]["corrente_nominal_a"] = float("nan")                            # usuário apagou a I_n imposta
    linhas[0]["fases"] = "b"
    linhas.append({"_base": pd.NA, "numero": 2.0, "descricao": "Chuveiro", "polos": 2, "fases": "AB",
                   "metodo_referencia": "D", "comprimento_m": 12.0})          # linha nova, método D
    linhas.append({"_base": None, "numero": None, "descricao": "  "})        # linha vazia: ignorada
    cargas, avisos = linhas_para_cargas([
        {"circuito": 2, "descricao": "Chuveiro", "tipo": "tue", "potencia_w": 5500.0, "quantidade": 1.0},
        {"circuito": None, "descricao": "solta", "potencia_w": 10},
        {"circuito": None, "descricao": None, "fator_potencia_presumido": True}])
    assert avisos == ["carga da linha 2 ('solta') sem circuito"]
    c = linhas_para_circuitos(linhas, base, cargas)
    assert len(c) == 2
    assert c[0]["corrente_nominal_a"] is None and c[0]["fases"] == ["B"]     # vazio = não informado
    assert c[0]["tdh_terceira_harmonica_pct"] == 20 and c[0]["cargas"] == []  # avançado preservado
    assert c[1]["numero"] == 2 and isinstance(c[1]["numero"], int) and c[1]["linha_subterranea"] is True
    assert c[1]["cargas"][0]["quantidade"] == 1 and "tdh_terceira_harmonica_pct" not in c[1]


def test_tipos_de_campo_e_rotulos():
    assert tipo_campo(Circuito, "curva") == ("opcoes", True, ["B", "C", "D"])
    assert tipo_campo(Circuito, "comprimento_m") == ("numero", False, [])
    assert tipo_campo(Circuito, "circuitos_agrupados")[0] == "inteiro"
    assert tipo_campo(Alimentador, "pe_protecao_mecanica") == ("booleano", True, [])
    assert tipo_campo(Alimentador, "espacamento_dutos_m")[2] == ["nulo", "0.25", "0.5", "1.0"]
    assert tipo_campo(Alimentador, "impedancia_montante_ohm")[0] == "json"
    assert tipo_campo(ConfiguracaoProjeto, "piso_disjuntor_a")[0] == "json"
    assert tipo_campo(Circuito, "descricao")[0] == "texto"
    # a origem "B" e a curva "B" têm textos diferentes, e o inverso volta ao valor
    assert legivel("B", "origem_instalacao").startswith("B — transformador da distribuidora")
    assert legivel("B", "curva") == "B" and legivel(None) == "—"
    assert de_legivel(legivel("disjuntor_iec_60947_2"), ["disjuntor_iec_60947_2", "fusivel_gg"]) == \
        "disjuntor_iec_60947_2"
    assert "linha_subterranea" not in CAMPOS_AVANCADOS and "eletroduto_curvas_90" in CAMPOS_AVANCADOS


def test_erros_de_entrada_em_portugues():
    _, erros = validar_projeto(projeto_vazio())
    assert erros == ["Nome do projeto: não pode ficar vazio", "Origem da instalação (6.2.7.1): obrigatório",
                     "quadro QGBT › alimentador › Comprimento (m): obrigatório",
                     "quadro QGBT › alimentador › Método: obrigatório"]
    dados = projeto_dois_niveis().model_dump(mode="json")
    q = dados["quadros"][0]
    q["circuitos"][0]["cargas"][0]["potencia_w"] = -5
    q["circuitos"][1]["metodo_referencia"] = "X"
    q["circuitos"][2]["fator_demanda"] = 1.5
    q["circuitos"][3]["polos"] = 3
    dados["quadros"][1]["alimentador"]["queda_admissivel_pct"] = "abc"
    _, erros = validar_projeto(dados)
    texto = "\n".join(erros)
    assert f"quadro {q['identificacao']} › circuito 1 › carga" in texto and "deve ser maior que 0" in texto
    assert "fora das opções ('A1', 'A2'" in texto and " ou 'G'" in texto
    assert "deve ser no máximo 1" in texto
    assert "número inválido" in texto


def test_tabela_de_resultados():
    p = projeto_dois_niveis()
    r = calcular_projeto(p, tabelas_calculo())
    linhas = linhas_resultado(p, r, "QD-40")
    assert linhas[0]["Circuito"] == "Alimentador" and linhas[0]["I_n (A)"] == 225
    assert linhas[0]["Cabos"] == "3F#95mm²+N50mm²+T50mm²"
    assert len(linhas) == 1 + len(p.quadro("QD-40").circuitos)
    reserva = next(x for x in linhas if x["Descrição"].startswith("Reserva"))
    assert reserva["Cabos"] == "—"


@com_rev12
def test_quadro_importado_vai_incompleto_para_o_editor():
    from quadros.io.importar_quadro import importar_quadro
    q = quadro_da_importacao(importar_quadro(REV12))
    assert q["sistema_tensao"] == "127/220" and len(q["circuitos"]) == 7
    c2 = next(c for c in q["circuitos"] if c["numero"] == 2)
    assert c2["comprimento_m"] is None and c2["metodo_referencia"] is None    # não presume
    dados = projeto_vazio()
    dados["quadros"] = [q]
    _, erros = validar_projeto(dados)
    assert "quadro QD › circuito 2 › Comprimento (m): obrigatório" in erros


# =================================================================== a página (AppTest)

@pytest.fixture
def pagina(tmp_path, monkeypatch):
    monkeypatch.setenv("QUADROS_AUTOSAVE", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _botao(at, rotulo):
    return next(b for b in at.button if b.label == rotulo)


def _por_rotulo(widgets, rotulo):
    return next(w for w in widgets if w.label == rotulo)


def test_pagina_vazia_lista_o_que_falta(pagina, tmp_path):
    assert any("a corrigir" in e.label for e in pagina.expander)
    assert any("Complete o projeto" in i.value for i in pagina.info)
    assert (tmp_path / "ultimo_projeto.json").exists()


def test_exemplo_calcula_e_gera_saidas(pagina, tmp_path):
    at = _botao(pagina, "Exemplo").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Entrada completa" in s.value for s in at.success)
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["Demanda"] == "109,2 kVA" and metricas["Disjuntor geral"] == "225 A"
    at = _botao(at, "Gerar Excel, modelo QLF e PDF").click().run()
    assert not at.exception, [e.value for e in at.exception]
    saidas = at.session_state["saidas"]
    assert saidas["xlsx"][:2] == b"PK" and saidas["pdf"][:4] == b"%PDF" and saidas["qlf"][:2] == b"PK"
    assert saidas["qlf_erro"] is None
    salvo = json.loads((tmp_path / "ultimo_projeto.json").read_text(encoding="utf-8"))
    assert salvo["nome"].startswith("Exemplo")

    # nova sessão recupera o último projeto
    outra = AppTest.from_file(APP, default_timeout=120)
    outra.run()
    assert outra.session_state["projeto"]["nome"].startswith("Exemplo")
    assert {m.label: m.value for m in outra.metric}["Demanda"] == "109,2 kVA"


def test_editar_campos_da_barra_lateral(pagina):
    at = pagina
    _por_rotulo(at.sidebar.text_input, "Nome do projeto").input("Prédio A").run()
    _por_rotulo(at.sidebar.selectbox, "Origem da instalação (6.2.7.1)").select("C").run()
    assert at.session_state["projeto"]["nome"] == "Prédio A"
    assert at.session_state["projeto"]["origem_instalacao"] == "C"
    _por_rotulo(at.number_input, "Comprimento (m)").set_value(25.0).run()
    assert at.session_state["projeto"]["quadros"][0]["alimentador"]["comprimento_m"] == 25
    erros = next(e for e in at.expander if "a corrigir" in e.label)
    assert "1 item" in erros.label                                             # só falta o método


def test_adicionar_e_remover_quadro(pagina):
    at = _botao(pagina, "Exemplo").click().run()
    _por_rotulo(at.text_input, "Identificação do novo quadro").input("QD-50").run()
    _por_rotulo(at.selectbox, "Alimentado por").select("QGBT").run()
    at = _botao(at, "Criar").click().run()
    assert not at.exception, [e.value for e in at.exception]
    quadros = at.session_state["projeto"]["quadros"]
    novo = quadros[-1]
    assert novo["identificacao"] == "QD-50" and novo["quadro_montante"] == "QGBT"
    qgbt = next(q for q in quadros if q["identificacao"] == "QGBT")
    assert any(c.get("quadro_alimentado") == "QD-50" for c in qgbt["circuitos"])
    at = _botao(at, "Remover").click().run()
    quadros = at.session_state["projeto"]["quadros"]
    assert [q["identificacao"] for q in quadros] == ["QD-40", "QGBT"]
    assert not any(c.get("quadro_alimentado") == "QD-50" for q in quadros for c in q["circuitos"])


@com_rev12
def test_importar_e_validar_pela_pagina(pagina):
    at = pagina
    campos = [w for w in at.text_input if w.label == "ou caminho do arquivo neste computador"]
    campos[0].input(f'"{REV12}"').run()                                        # aspas do "copiar como caminho"
    assert not at.exception, [e.value for e in at.exception]
    at = _botao(at, "Abrir como projeto novo").click().run()
    q = at.session_state["projeto"]["quadros"][0]
    assert len(q["circuitos"]) == 7 and at.session_state["pendencias_importacao"]["QD"]
    assert any("pendência(s) da importação" in e.label for e in at.expander)
    at = _botao(at, "Já resolvi: dispensar a lista").click().run()
    assert "QD" not in at.session_state["pendencias_importacao"]

    campos = [w for w in at.text_input if w.label == "ou caminho do arquivo neste computador"]
    campos[1].input(str(REV12)).run()
    origem = [w for w in at.selectbox if w.label == "Origem da instalação (6.2.7.1)" and w not in at.sidebar.selectbox]
    origem[-1].select("A").run()
    at = _botao(at, "Validar").click().run()
    assert not at.exception, [e.value for e in at.exception]
    cont = at.session_state["validacao"]["contagem"]
    assert cont["erro na planilha"] == 44 and sum(cont.values()) > 90


def test_importar_modelo_qlf_pela_pagina(pagina, tmp_path):
    from quadros.io.exportar_qlf import exportar_qlf
    from quadros.io.tabelas import PASTA_DADOS, tabelas_calculo
    from quadros.modelos import Projeto
    from quadros.nucleo.projeto import calcular_projeto
    p = Projeto.model_validate_json((PASTA_DADOS / "exemplos" / "projeto_exemplo.json").read_text(encoding="utf-8"))
    arq = exportar_qlf(p, calcular_projeto(p, tabelas_calculo()), tmp_path / "exportado.xlsx").caminho
    at = pagina
    campos = [w for w in at.text_input if w.label == "ou caminho do arquivo neste computador"]
    campos[0].input(str(arq)).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("guarda o projeto completo" in i.value for i in at.info)
    _por_rotulo(at.selectbox, "Aba do modelo QLF").select("QC QGBT").run()
    at = _botao(at, "Abrir como projeto novo").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert [q["identificacao"] for q in at.session_state["projeto"]["quadros"]] == ["QGBT"]
    assert at.session_state["projeto"]["origem_instalacao"] == p.origem_instalacao.value
    at = _botao(at, "Abrir o projeto completo gravado neste arquivo").click().run()
    assert Projeto.model_validate(at.session_state["projeto"]) == p


def test_caminho_invalido(pagina):
    campos = [w for w in pagina.text_input if w.label == "ou caminho do arquivo neste computador"]
    campos[0].input(r"C:\não\existe.xlsx").run()
    assert any("não encontrado" in e.value for e in pagina.error)


def test_cli_interface_chama_o_streamlit(monkeypatch):
    import subprocess
    from quadros.cli.app import app
    chamadas = []
    monkeypatch.setattr(subprocess, "call", lambda cmd: chamadas.append(cmd) or 0)
    r = CliRunner().invoke(app, ["interface", "--porta", "8600"])
    assert r.exit_code == 0 and "localhost:8600" in r.output
    cmd = chamadas[0]
    assert cmd[1:4] == ["-m", "streamlit", "run"] and cmd[cmd.index("--server.address") + 1] == "localhost"
