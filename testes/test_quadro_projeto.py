"""Fase 7 — dimensionamento completo, quadro (demanda, balanceamento, barramento) e árvore de quadros."""

import math

import pytest

from quadros.io.tabelas import tabelas_calculo
from quadros.modelos import (Alimentador, Circuito, ConfiguracaoProjeto, CurvaDisparo, EsquemaAterramento,
                             MetodoReferencia, OrigemInstalacao, Projeto, Quadro, SistemaTensao, TipoCarga,
                             Transformador)
from quadros.nucleo.curto_circuito import fonte_transformador
from quadros.nucleo.dimensionamento import Contexto, dimensionar_linha, formatar_cabos
from quadros.nucleo.potencia import Potencias
from quadros.nucleo.projeto import calcular_projeto
from quadros.nucleo.quadro import (CargaCircuito, balanceamento, cargas_por_fase, corrente_alimentador,
                                   demanda_quadro, desequilibrio_pct, selecionar_barramento, sugestao_gulosa)
from quadros.nucleo.resultado import Nivel
from testes.cenarios import CHUVEIRO, LED, TUG, alimentador_11_1, carga, projeto_dois_niveis

TAB = tabelas_calculo()
SIS = SistemaTensao.V127_220
CFG = ConfiguracaoProjeto()
FONTE_112, _ = fonte_transformador(Transformador(potencia_kva=112.5, impedancia_pct=4), SIS)


def ctx(fonte=FONTE_112, montante=0.0, comprimento=150, esquema=EsquemaAterramento.TN_S):
    return Contexto(SIS, esquema, OrigemInstalacao.A_TRAFO_PROPRIO, fonte, montante, comprimento)


def textos(mensagens, nivel):
    return [m.texto for m in mensagens if m.nivel == nivel]


# =================================================================== dimensionamento completo de uma linha

def dimensiona_a11(**update):
    return dimensionar_linha(alimentador_11_1().model_copy(update=update), identificacao="A11", descricao="A.11",
                             polos=3, tem_neutro=True, tipos_carga=[TipoCarga.QUADRO],
                             corrente_projeto_a=59_891.2 / (math.sqrt(3) * 220), fator_potencia=0.92, terminal=False,
                             contexto=ctx(), config=CFG, tab=TAB, queda_admissivel_pct=3.0)


def test_caso_A11_integrado():
    r = dimensiona_a11()
    assert r.protecao.valor == 200
    assert r.exigencias["capacidade_de_conducao"] == 120 and r.exigencias["queda_de_tensao"] == 185
    assert r.dominante == "queda_de_tensao" and r.dominantes == ["queda_de_tensao"]
    assert r.descricao_cabos == "3F#185mm²+N95mm²+T95mm²"
    # margens (A.11): I_z na seção adotada, folga de queda e corrente máxima no limite
    assert r.margens["I_z_a"] == pytest.approx(254.45, abs=0.01)
    assert r.margens["ampacidade_pct"] == pytest.approx(27.2, abs=0.1)
    assert r.margens["queda_pct"] == pytest.approx(2.885, abs=0.001)
    assert r.margens["corrente_maxima_no_limite_a"] == pytest.approx(163.4, abs=0.1)
    assert r.status == "AVISO" and any("sem margem" in t for t in textos(r.mensagens, Nivel.AVISO))
    assert {"curto_circuito_fase", "protecao_choque", "ocupacao_eletroduto"} <= set(r.nao_verificados)
    assert r.criterios["sobrecarga"].aprovado and r.criterios["queda_acumulada"].aprovado
    assert "A11" in r.fonte_no_fim.origem and r.fonte_no_fim.r_fase_ohm > FONTE_112.r_fase_ohm


def test_aviso_de_criterio_que_nao_governa_e_suprimido():
    """Com queda admissível folgada a ampacidade governa: o 'sem margem' da queda não aparece."""
    r = dimensionar_linha(alimentador_11_1(), identificacao="A11", descricao="A.11", polos=3, tem_neutro=True,
                          tipos_carga=[TipoCarga.QUADRO], corrente_projeto_a=157.2, fator_potencia=0.92,
                          terminal=False, contexto=ctx(comprimento=0), config=CFG, tab=TAB, queda_admissivel_pct=5.0)
    assert r.dominante == "capacidade_de_conducao" and r.secao_fase == 120
    assert r.exigencias["queda_de_tensao"] < 120
    assert not any("sem margem na escolha" in t for t in textos(r.mensagens, Nivel.AVISO))


def circuito_tug(curva, comprimento, **kw):
    base = dict(numero=1, descricao="TUG", polos=1, fases=["A"], cargas=[carga(**TUG, qtd=10)],
                comprimento_m=comprimento, metodo_referencia=MetodoReferencia.B1, corrente_nominal_a=20, curva=curva)
    return Circuito(**(base | kw))


def dimensiona_tug(curva, comprimento, fonte=FONTE_112, **kw):
    return dimensionar_linha(circuito_tug(curva, comprimento, **kw), identificacao="1", descricao="TUG", polos=1,
                             tem_neutro=True, tipos_carga=[TipoCarga.TUG], corrente_projeto_a=10.0, fator_potencia=0.92,
                             terminal=True, contexto=ctx(fonte, montante=1.0, comprimento=0), config=CFG, tab=TAB,
                             queda_admissivel_pct=4.0)


def test_curto_circuito_eleva_a_secao():
    r = dimensiona_tug(CurvaDisparo.D, 30)
    assert r.exigencias["curto_circuito"] == 6 and r.secao_fase == 6 and r.dominante == "curto_circuito"
    assert r.descricao_cabos == "1F#6mm²+N6mm²+T6mm²"
    assert any("solicitação térmica" in t for t in textos(r.mensagens, Nivel.INFO))
    curva_c = dimensiona_tug(CurvaDisparo.C, 30)
    assert curva_c.secao_fase == 2.5 and curva_c.criterios["protecao_choque"].aprovado


def test_protecao_contra_choque_eleva_a_secao():
    r = dimensiona_tug(CurvaDisparo.D, 400)
    assert r.dominante == "protecao_choque" and r.secao_fase == 95 and r.exigencias["queda_de_tensao"] == 35
    assert r.criterios["protecao_choque"].aprovado
    assert any("alternativas: dispositivo DR" in t for t in textos(r.mensagens, Nivel.AVISO))


def test_choque_sem_solucao_por_secao():
    """Falta limitada pela fonte: nem 630 mm² seccionam a tempo — fica o ERRO."""
    fraca, _ = fonte_transformador(Transformador(potencia_kva=5, impedancia_pct=6), SIS)
    r = dimensiona_tug(CurvaDisparo.D, 40, fonte=fraca)
    assert r.secao_fase == 630 and r.status == "ERRO"
    assert not r.criterios["protecao_choque"].aprovado


def test_erro_de_entrada_e_protecao_impossivel():
    fora = dimensiona_tug(CurvaDisparo.C, 30, temperatura_ambiente_c=95)
    assert fora.secao_fase is None and fora.status == "ERRO"
    assert "dado de entrada" in fora.mensagens[0].texto
    sem_disjuntor = dimensionar_linha(circuito_tug(CurvaDisparo.C, 30, corrente_nominal_a=None), identificacao="1",
                                      descricao="x", polos=1, tem_neutro=True, tipos_carga=[TipoCarga.TUG],
                                      corrente_projeto_a=500, fator_potencia=1, terminal=True, contexto=ctx(),
                                      config=CFG, tab=TAB, queda_admissivel_pct=4)
    assert sem_disjuntor.protecao.valor is None and sem_disjuntor.secao_fase is None
    assert sem_disjuntor.status == "ERRO" and sem_disjuntor.descricao_cabos == "—"


def test_formatar_cabos():
    assert formatar_cabos(3, 185, 95, 95) == "3F#185mm²+N95mm²+T95mm²"
    assert formatar_cabos(2, 4, None, 4) == "2F#4mm²+T4mm²"
    assert formatar_cabos(1, 2.5, 2.5, 2.5) == "1F#2,5mm²+N2,5mm²+T2,5mm²"
    assert formatar_cabos(3, 95, 50, 50, paralelo=2) == "2×(3F#95mm²+N50mm²+T50mm²)"
    assert formatar_cabos(3, None, None, None) == "—"


# =================================================================== quadro: demanda, fases, barramento

def cc(numero, fases, va, fp=1.0, reserva=False):
    return CargaCircuito(numero, tuple(fases), Potencias.de_aparente(va, fp), reserva)


def quadro_simples(**kw):
    base = dict(identificacao="Q", sistema_tensao=SistemaTensao.V220_380,
                alimentador=Alimentador(comprimento_m=10, metodo_referencia=MetodoReferencia.B1))
    base.update(kw)
    return Quadro(**base)


def test_demanda_com_reserva_e_fatores():
    q = quadro_simples(fator_demanda_geral=0.8, fator_diversidade=1.25, reserva_va_por_circuito=1000)
    cargas = [cc(1, "A", 3000, 0.8), cc(2, "B", 3000, 0.8), cc(3, "C", 0, reserva=True)]
    d = demanda_quadro(q, cargas, SistemaTensao.V220_380)
    assert d.memoria["S_instalada_va"] == pytest.approx(6000)
    assert d.memoria["S_reserva_va"] == pytest.approx(1000) and d.memoria["FP"] == pytest.approx(0.8)
    assert d.valor == pytest.approx(7000 * 0.8 / 1.25)
    assert d.memoria["I_equilibrada_a"] == pytest.approx(d.valor / (math.sqrt(3) * 380))
    assert textos(d.avisos, Nivel.INFO)
    so_reserva = demanda_quadro(q, [cc(1, "A", 0, reserva=True)], SistemaTensao.V220_380)
    assert so_reserva.memoria["FP"] == pytest.approx(1.0)


def test_balanceamento_avalia_e_sugere():
    cargas = [cc(1, "A", 5000), cc(2, "A", 3000), cc(3, "A", 2000), cc(4, "B", 1000), cc(5, "C", 1000),
              cc(6, "ABC", 3000), cc(7, "C", 0, reserva=True)]
    assert cargas_por_fase(cargas) == {"A": 11000, "B": 2000, "C": 2000}
    r = balanceamento(cargas, CFG)
    assert r.valor == pytest.approx(450)
    sugestao = sugestao_gulosa(cargas)
    assert sugestao[6] == ("A", "B", "C") and 7 not in sugestao
    assert r.memoria["desequilibrio_sugerido_pct"] < r.valor
    aviso = textos(r.avisos, Nivel.AVISO)[0]
    assert "450.0%" in aviso and "redistribuindo" in aviso


def test_balanceamento_sem_sugestao_e_fase_vazia():
    fixo = [cc(1, "AB", 6000), cc(2, "ABC", 300)]
    r = balanceamento(fixo, CFG)
    assert r.valor > 10 and "redistribuindo" not in textos(r.avisos, Nivel.AVISO)[0]
    assert desequilibrio_pct({"A": 1, "B": 1, "C": 0}) is None
    vazio = balanceamento([cc(1, "A", 100)], CFG)
    assert vazio.valor is None and "indefinido" in vazio.avisos[0].texto
    equilibrado = balanceamento([cc(1, "ABC", 900)], CFG)
    assert equilibrado.valor == 0 and not equilibrado.avisos


def test_corrente_do_alimentador_fase_mais_carregada_ou_equilibrada():
    q = quadro_simples()
    cargas = [cc(1, "A", 9000), cc(2, "B", 3000), cc(3, "C", 3000)]
    d, f = demanda_quadro(q, cargas, q.sistema_tensao), balanceamento(cargas, CFG)
    i, mem = corrente_alimentador(d, f, q.sistema_tensao, CFG)
    assert i == pytest.approx(9000 / 220) and mem["I_equilibrada_a"] == pytest.approx(15000 / (math.sqrt(3) * 380))
    i_eq, _ = corrente_alimentador(d, f, q.sistema_tensao, ConfiguracaoProjeto(corrente_alimentador="equilibrada"))
    assert i_eq == pytest.approx(mem["I_equilibrada_a"])


def test_barramento():
    bar = TAB.barramentos
    r = selecionar_barramento(200, bar, "1_nua")
    assert r.valor >= 200 and r.memoria["dimensao_mm"]
    menores = [it["capacidade_a"]["1_nua"] for it in bar["itens"] if it["capacidade_a"]["1_nua"] >= 200]
    assert r.valor == min(menores)
    assert not selecionar_barramento(1e6, bar, "1_nua").aprovado
    suspeitas = {s["linha"] for s in bar["suspeitos"]}
    achou = False
    for it in bar["itens"]:
        for conf, cap in it["capacidade_a"].items():
            r = selecionar_barramento(cap, bar, conf)
            if r.memoria["dimensao_mm"] == it["dimensao_mm"] and it["linha_planilha"] in suspeitas:
                assert any("linha suspeita" in t for t in textos(r.avisos, Nivel.AVISO))
                achou = True
    assert achou


# =================================================================== árvore de quadros

def test_projeto_dois_niveis():
    r = calcular_projeto(projeto_dois_niveis(), TAB)
    assert r.ordem == ["QGBT", "QD-40"]
    qgbt, qd40 = r.quadros["QGBT"], r.quadros["QD-40"]
    # demanda sobe: o circuito 3 do QGBT carrega a demanda do QD-40
    assert qgbt.potencias_circuitos[3].memoria["S_instalada_va"] == pytest.approx(qd40.demanda.valor)
    assert qd40.demanda.memoria["n_reservas"] == 5
    # o circuito 3 do QGBT É o alimentador do QD-40
    assert qgbt.circuitos[3] is qd40.alimentador
    assert qd40.alimentador.corrente_projeto_a == pytest.approx(qd40.corrente_alimentador_a)
    # queda e impedância descem
    assert qd40.queda_no_barramento_pct == pytest.approx(qgbt.queda_no_barramento_pct
                                                         + qd40.alimentador.queda_trecho_pct)
    assert qd40.comprimento_principal_m == 50
    assert qd40.icc3_barramento_a < qgbt.icc3_barramento_a
    assert "QGBT-ALIM" in qd40.alimentador.fonte_no_fim.origem
    queda_terminal = qd40.circuitos[1].criterios["queda_acumulada"]
    assert queda_terminal.memoria["queda_montante_pct"] == pytest.approx(qd40.queda_no_barramento_pct)
    # barramento pela corrente do disjuntor geral
    assert qd40.barramento.valor >= qd40.alimentador.protecao.valor
    # balanceamento do QD-40 (fases fixas do cenário) e reserva não dimensionada
    assert qd40.balanceamento.valor > 10 and qd40.status in ("AVISO", "ERRO")
    assert qd40.circuitos[40].secao_fase is None and "reserva" in qd40.circuitos[40].mensagens[0].texto
    assert r.status in ("AVISO", "ERRO")
    assert any("seletividade" in t for t in textos(qd40.mensagens, Nivel.INFO))


def test_projeto_sem_transformador():
    r = calcular_projeto(projeto_dois_niveis(transformador=False), TAB)
    qd40 = r.quadros["QD-40"]
    assert r.quadros["QGBT"].alimentador.fonte_no_fim is None and qd40.icc3_barramento_a is None
    assert any("desconhecida" in t for t in textos(qd40.alimentador.mensagens, Nivel.INFO))
    assert qd40.circuitos[1].criterios["protecao_choque"].memoria["metodo"].startswith("convencional")


def test_fonte_informada_e_comprimentos_divergentes():
    p = projeto_dois_niveis()
    qd40 = p.quadro("QD-40")
    alim = qd40.alimentador.model_copy(update={"icc_presumida_ka": 5, "comprimento_m": 35})
    p = p.model_copy(update={"quadros": [qd40.model_copy(update={"alimentador": alim}), p.quadro("QGBT")]})
    r = calcular_projeto(p, TAB).quadros["QD-40"].alimentador
    assert any("fonte informada no alimentador" in t for t in textos(r.mensagens, Nivel.INFO))
    assert any("usado o do alimentador" in t for t in textos(r.mensagens, Nivel.AVISO))


def test_quadro_alimentado_por_circuito_bifasico_e_equilibrado():
    sis = SistemaTensao.V220_380
    linha = dict(metodo_referencia=MetodoReferencia.B1, comprimento_m=15)
    qd = Quadro(identificacao="QD", sistema_tensao=sis, quadro_montante="QG", circuitos=[
        Circuito(numero=1, descricao="Chuveiro", polos=1, fases=["A"], cargas=[carga(**CHUVEIRO)], **linha),
        Circuito(numero=2, descricao="LED", polos=1, fases=["B"], cargas=[carga(**LED, qtd=10)], **linha),
    ], alimentador=Alimentador(comprimento_m=15, metodo_referencia=MetodoReferencia.B1))
    qg = Quadro(identificacao="QG", sistema_tensao=sis, circuitos=[
        Circuito(numero=1, descricao="Alim QD", polos=2, fases=["A", "B"], quadro_alimentado="QD", **linha),
        Circuito(numero=2, descricao="LED", polos=1, fases=["C"], cargas=[carga(**LED, qtd=10)], **linha),
    ], alimentador=Alimentador(comprimento_m=10, metodo_referencia=MetodoReferencia.B1))
    p = Projeto(nome="x", origem_instalacao=OrigemInstalacao.C_PONTO_ENTREGA_BT, quadros=[qd, qg],
                configuracao=ConfiguracaoProjeto(corrente_alimentador="equilibrada"))
    r = calcular_projeto(p, TAB)
    alim = r.quadros["QD"].alimentador
    s = r.quadros["QD"].demanda.valor
    assert alim.polos == 2 and alim.corrente_projeto_a == pytest.approx(s / 380)
    assert r.quadros["QG"].alimentador.corrente_projeto_a == pytest.approx(
        r.quadros["QG"].demanda.memoria["I_equilibrada_a"])
