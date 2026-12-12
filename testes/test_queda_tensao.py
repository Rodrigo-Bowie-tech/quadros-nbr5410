"""Fase 4 — queda de tensão (NBR 5410 6.2.7; Anexo A, A.3–A.5; casos 11.1 a 11.4)."""

import math

import pytest

from quadros.io.tabelas import carregar, secoes_comerciais, tabelas_condutor
from quadros.modelos import (ArranjoCabos, Circuito, ConfiguracaoProjeto, Isolacao, MetodoReferencia,
                             OrigemInstalacao, SistemaTensao)
from quadros.nucleo.condutor import (efeito_pelicular, impedancia, reatancia, reatancia_por_dmg, resistencia_ca,
                                     resistencia_cc, temperatura_operacao, temperatura_real)
from quadros.nucleo.queda_tensao import (calcular_queda, dimensionar_queda, fator_circuito, limite_queda,
                                         piso_reativo_pct, queda_exata, queda_tensao, quedas_nos_quadros,
                                         secao_simplificada, suplementacao, verificar_queda_acumulada)
from quadros.nucleo.resultado import ErroEntrada, Nivel
from testes.cenarios import TUG, alimentador_11_1, carga
from testes.test_modelos import projeto_tres_niveis

TAB = tabelas_condutor()
TRR = TAB.resistencia_reatancia
TLIM = carregar("queda_tensao_limites")
CFG = ConfiguracaoProjeto()
SECOES = secoes_comerciais()
SIS = SistemaTensao.V127_220
I_B = 59_891.2 / (math.sqrt(3) * 220)       # 157,17 A


def limite_alimentador(pct=3.0, origem=OrigemInstalacao.A_TRAFO_PROPRIO, montante=0.0, comprimento=150):
    return limite_queda(pct, terminal=False, queda_montante_pct=montante, origem=origem,
                        comprimento_linha_principal_m=comprimento, tlim=TLIM)


def queda(secao, corrente=I_B, fp=0.92, linha=None):
    return calcular_queda(linha or alimentador_11_1(), secao, corrente_a=corrente, polos=3, sistema=SIS,
                          fator_potencia=fp, theta_c=90, tab=TAB)


def dimensiona(corrente=I_B, fp=0.92, limite=None, linha=None, config=CFG):
    return dimensionar_queda(linha or alimentador_11_1(), corrente_a=corrente, polos=3, sistema=SIS,
                             fator_potencia=fp, limite=limite or limite_alimentador(), config=config, tab=TAB,
                             secoes=SECOES)


def textos(resultado, nivel):
    return [m.texto for m in resultado.avisos if m.nivel == nivel]


# ------------------------------------------------------------------- condutor (A.3, A.4)

def test_resistencia_corrigida_185():
    assert temperatura_operacao(Isolacao.EPR_XLPE, TAB.temperaturas) == 90
    assert temperatura_operacao(Isolacao.PVC, TAB.temperaturas) == 70
    assert resistencia_cc(185, 90, TRR) == pytest.approx(0.0991 * 1.2751, rel=1e-4)
    assert round(resistencia_cc(185, 90, TRR), 4) == 0.1264
    with pytest.raises(ErroEntrada):
        resistencia_cc(800, 90, TRR)


def test_efeito_pelicular_500_mm2():
    """A.10: 500 mm² → y_s ≈ 0,052."""
    assert efeito_pelicular(resistencia_cc(500, 90, TRR), TRR) == pytest.approx(0.052, abs=0.001)
    with pytest.raises(ErroEntrada):
        efeito_pelicular(0.005, TRR)   # x_s > 2,8


def test_pelicular_so_a_partir_de_240():
    r185, mem, av = resistencia_ca(185, 90, TRR)
    assert mem["y_s"] == 0 and not av and r185 == resistencia_cc(185, 90, TRR)
    r240, mem, av = resistencia_ca(240, 90, TRR)
    assert mem["y_s"] > 0.01 and av and av[0].nivel == Nivel.INFO
    assert r240 == pytest.approx(resistencia_cc(240, 90, TRR) * (1 + mem["y_s"]))


def test_reatancia_por_dmg_e_padroes():
    assert reatancia_por_dmg(23.5, 8.1, TRR) == pytest.approx(0.099, abs=0.001)
    assert reatancia_por_dmg(130, 8.1, TRR) == pytest.approx(0.228, abs=0.001)
    alim = alimentador_11_1()
    assert reatancia(alim, TRR)[0] == 0.10
    assert reatancia(alim.model_copy(update={"reatancia_ohm_km": 0.085}), TRR)[:2] == (0.085, "catálogo (informada na linha)")
    g = alim.model_copy(update={"arranjo": ArranjoCabos.ESPACADOS_HORIZONTAL})
    x, _, av = reatancia(g, TRR)
    assert x == 0.17 and av


def test_paralelo_divide_r_e_x():
    alim = alimentador_11_1().model_copy(update={"condutores_paralelo": 2, "arranjo_simetrico_confirmado": True})
    z = impedancia(alim, 185, 90, TAB)
    assert z.resistencia_ohm_km == pytest.approx(0.1264 / 2, rel=1e-3)
    assert z.reatancia_ohm_km == pytest.approx(0.05)


def test_temperatura_real():
    assert temperatura_real(30, 90, 100, 200) == pytest.approx(45)


# ------------------------------------------------------------------- caso 11.1

def test_caso_11_1_queda_185_e_150():
    q185 = queda(185)
    assert q185["coeficiente_ohm_km"] == pytest.approx(0.15545, abs=1e-5)   # divergência 2: roteiro 0,1551
    assert q185["dV_v"] == pytest.approx(6.35, abs=0.01)
    assert q185["dV_pct"] == pytest.approx(2.886, abs=0.01)
    q150 = queda(150)
    assert q150["R_ca_ohm_km"] == pytest.approx(0.1581, abs=1e-4)
    assert q150["dV_v"] == pytest.approx(7.54, abs=0.01)
    assert q150["dV_pct"] == pytest.approx(3.43, abs=0.01)
    assert q185["parcela_reativa_pct"] == pytest.approx(25, abs=1)   # A.4.3


def test_caso_11_1_dimensionamento():
    r = dimensiona()
    assert r.valor == 185 and r.aprovado
    assert r.memoria["limite"]["origem"] == "critério de projeto"
    assert [q["secao_mm2"] for q in r.memoria["iteracao"]][-2:] == [150, 185]
    assert not r.memoria["iteracao"][-2]["aprova"]
    assert r.memoria["dV_pct"] == pytest.approx(2.886, abs=0.01)
    # 2,886% está entre 90% e 100% de 3%: sem margem
    assert any("sem margem para expansão" in t for t in textos(r, Nivel.AVISO))


def test_forma_exata_proxima_da_aproximacao():
    """A.5.3: o termo desprezado fica abaixo de 0,1% da tensão nominal."""
    q = queda(185)
    assert abs(q["dV_exata_pct"] - q["dV_pct"]) < 0.1
    assert q["dV_exata_pct"] > q["dV_pct"]


def test_queda_exata_monofasica():
    exata = queda_exata(2.0, 127, 10, 0.5, 0.0, 1.0, 0.0)
    assert exata == pytest.approx(2 * 10 * 0.5)


# ------------------------------------------------------------------- caso 11.2

def test_caso_11_2_dimensionando_pela_corrente_nominal():
    q185 = queda(185, corrente=200)
    assert q185["dV_pct"] == pytest.approx(3.66, abs=0.02)       # roteiro 3,66% (coef. 0,1551)
    assert q185["dV_pct"] < 4
    # 240 e 300 mm²: o programa aplica o efeito pelicular (A.3.5); o roteiro dá 3,02% e 2,59% sem ele
    q240, q300 = queda(240, corrente=200), queda(300, corrente=200)
    assert q240["dV_pct"] == pytest.approx(3.02, abs=0.03) and q240["dV_pct"] > 3
    assert q300["dV_pct"] == pytest.approx(2.59, abs=0.04) and q300["dV_pct"] < 3
    r = dimensiona(corrente=200)
    assert r.valor == 300
    assert any("240 mm² reprova por apenas" in t for t in textos(r, Nivel.AVISO))


def test_corrente_nominal_em_4_pct_aprova_185():
    r = dimensiona(corrente=200, limite=limite_alimentador(4.0))
    assert r.valor == 185


# ------------------------------------------------------------------- caso 11.3

def test_caso_11_3_simplificada_diverge_duas_secoes():
    s = secao_simplificada(k=math.sqrt(3), corrente_a=157.2, comprimento_m=150, resistividade=0.017241,
                           fator_potencia=0.92, tensao_v=220, queda_pct=3)
    assert s == pytest.approx(98.2, abs=0.1)
    assert queda(120, corrente=157.2)["dV_pct"] == pytest.approx(4.06, abs=0.01)
    r = dimensiona(corrente=157.2)
    assert r.memoria["secao_simplificada_comercial_mm2"] == 120
    assert r.memoria["diferenca_secoes_simplificada"] == 2
    assert any("fórmula simplificada" in t for t in textos(r, Nivel.AVISO))


# ------------------------------------------------------------------- caso 11.4

def test_caso_11_4_queda_quase_constante_com_o_fp():
    dv = {fp: queda(185, corrente=157.2, fp=fp)["dV_pct"] for fp in (0.80, 0.85, 0.90, 0.95)}
    assert dv[0.80] == pytest.approx(2.99, abs=0.01)
    assert dv[0.95] == pytest.approx(2.81, abs=0.01)
    assert max(dv.values()) - min(dv.values()) < 0.2


def test_caso_11_4_inversao_do_fp_so_na_simplificada():
    def simpl(fp):
        return secao_simplificada(k=math.sqrt(3), corrente_a=157.2, comprimento_m=150, resistividade=0.017241,
                                  fator_potencia=fp, tensao_v=220, queda_pct=3)
    assert simpl(0.80) < simpl(0.95)          # a simplificada "afina" o cabo quando o FP piora
    completa = {fp: dimensiona(corrente=157.2, fp=fp).valor for fp in (0.80, 0.95)}
    assert completa[0.80] >= completa[0.95]   # a completa nunca faz isso


# ------------------------------------------------------------------- piso reativo e casos sem solução

def test_piso_reativo():
    alim = alimentador_11_1()
    piso = piso_reativo_pct(alim, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92, x_ohm_km=0.10)
    assert piso == pytest.approx(100 * math.sqrt(3) * I_B * 0.150 * 0.10 * math.sin(math.acos(0.92)) / 220)
    longo = alim.model_copy(update={"comprimento_m": 700})
    r = dimensiona(linha=longo)
    assert r.valor is None and not r.aprovado
    assert any("piso reativo" in m.texto for m in r.erros)
    assert any(m.nivel == Nivel.AVISO and "retorno decrescente" in m.texto for m in r.avisos)


def test_sem_solucao_sem_ser_pelo_piso():
    linha = Circuito(numero=1, descricao="x", polos=1, fases=["A"], cargas=[carga(**TUG)], comprimento_m=2000,
                     metodo_referencia=MetodoReferencia.B1)
    lim = limite_queda(4, terminal=True, queda_montante_pct=0, origem=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                       comprimento_linha_principal_m=0, tlim=TLIM)
    r = dimensionar_queda(linha, corrente_a=100, polos=1, sistema=SIS, fator_potencia=1.0, limite=lim, config=CFG,
                          tab=TAB, secoes=SECOES)
    assert r.valor is None and any("paralelo" in m.sugestao for m in r.erros)


def test_montante_esgotou_o_limite():
    lim = limite_queda(4, terminal=True, queda_montante_pct=5.0, origem=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                       comprimento_linha_principal_m=0, tlim=TLIM)
    assert lim.valor_pct == 0
    linha = Circuito(numero=1, descricao="x", polos=1, fases=["A"], cargas=[carga(**TUG)], comprimento_m=10,
                     metodo_referencia=MetodoReferencia.B1)
    r = dimensionar_queda(linha, corrente_a=10, polos=1, sistema=SIS, fator_potencia=1.0, limite=lim, config=CFG,
                          tab=TAB, secoes=SECOES)
    assert r.valor is None and r.memoria["secao_simplificada_mm2"] is None


# ------------------------------------------------------------------- limites (6.2.7)

def test_suplementacao():
    assert suplementacao(OrigemInstalacao.A_TRAFO_PROPRIO, 150, TLIM) == pytest.approx(0.25)
    assert suplementacao(OrigemInstalacao.A_TRAFO_PROPRIO, 400, TLIM) == 0.5
    assert suplementacao(OrigemInstalacao.C_PONTO_ENTREGA_BT, 400, TLIM) == 0
    assert suplementacao(OrigemInstalacao.D_GERADOR_PROPRIO, 90, TLIM) == 0


def test_limite_que_vale():
    proj = limite_alimentador(3.0)
    assert proj.valor_pct == 3 and proj.normativo_pct == pytest.approx(7.25)
    term = limite_queda(5, terminal=True, queda_montante_pct=1, origem=OrigemInstalacao.A_TRAFO_PROPRIO,
                        comprimento_linha_principal_m=0, tlim=TLIM)
    assert term.valor_pct == 4 and "4% no circuito terminal" in term.origem
    total = limite_queda(4, terminal=True, queda_montante_pct=2.5, origem=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                         comprimento_linha_principal_m=0, tlim=TLIM)
    assert total.valor_pct == pytest.approx(2.5) and "desde a origem" in total.origem


def test_limite_normativo_governa_e_informa():
    lim = limite_queda(4, terminal=True, queda_montante_pct=2.0, origem=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                       comprimento_linha_principal_m=0, tlim=TLIM)
    r = dimensiona(limite=lim)
    assert any("governado" in t for t in textos(r, Nivel.INFO))


def test_verificacao_de_secao_imposta():
    lim = limite_alimentador(3.0)
    r150 = queda_tensao(alimentador_11_1(), 150, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                        limite=lim, config=CFG, tab=TAB)
    assert r150.aprovado      # 3,43% passa no normativo (7,25%)...
    assert any("critério de projeto" in t for t in textos(r150, Nivel.AVISO))   # ...mas fora do projeto: AVISO
    lim_c = limite_queda(3.0, terminal=False, queda_montante_pct=2.0, origem=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                         comprimento_linha_principal_m=150, tlim=TLIM)
    r_c = queda_tensao(alimentador_11_1(), 150, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                       limite=lim_c, config=CFG, tab=TAB)
    assert not r_c.aprovado and r_c.erros                               # 2 + 3,43 > 5%
    r185 = queda_tensao(alimentador_11_1(), 185, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                        limite=lim, config=CFG, tab=TAB)
    assert r185.aprovado and not r185.erros and r185.valor == pytest.approx(2.886, abs=0.01)


def test_terminal_acima_de_4_e_erro():
    lim = limite_queda(5, terminal=True, queda_montante_pct=0, origem=OrigemInstalacao.A_TRAFO_PROPRIO,
                       comprimento_linha_principal_m=0, tlim=TLIM)
    r = queda_tensao(alimentador_11_1(), 120, corrente_a=157.2, polos=3, sistema=SIS, fator_potencia=0.92,
                     limite=lim, config=CFG, tab=TAB)
    assert not r.aprovado and "4% do circuito terminal" in r.erros[0].texto


def test_temperatura_real_opcional():
    cfg = ConfiguracaoProjeto(usar_temperatura_real_na_queda=True)
    lim = limite_alimentador()
    sem_iz = queda_tensao(alimentador_11_1(), 185, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                          limite=lim, config=cfg, tab=TAB)
    assert sem_iz.memoria["theta_c"] == 90 and textos(sem_iz, Nivel.INFO)
    com_iz = queda_tensao(alimentador_11_1(), 185, corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                          limite=lim, config=cfg, tab=TAB, capacidade_a=255.4)
    assert com_iz.memoria["theta_c"] < 90 and com_iz.valor < sem_iz.valor
    assert any("deixa de ser conservador" in t for t in textos(com_iz, Nivel.AVISO))
    d = dimensionar_queda(alimentador_11_1(), corrente_a=I_B, polos=3, sistema=SIS, fator_potencia=0.92,
                          limite=lim, config=cfg, tab=TAB, secoes=SECOES, capacidade_a=255.4)
    assert d.memoria["theta_c"] < 90


def test_fator_circuito():
    assert fator_circuito(1, SistemaTensao.V220_380) == (2.0, 220)
    assert fator_circuito(2, SistemaTensao.V220_380) == (2.0, 380)
    assert fator_circuito(3, SistemaTensao.V220_380) == (math.sqrt(3), 380)


def test_monofasico_usa_2_e_tensao_de_fase():
    c = Circuito(numero=1, descricao="x", polos=1, fases=["A"], cargas=[carga(**TUG)], comprimento_m=30,
                 metodo_referencia=MetodoReferencia.B1)
    q = calcular_queda(c, 2.5, corrente_a=10, polos=1, sistema=SIS, fator_potencia=1.0, theta_c=70, tab=TAB)
    assert q["dV_v"] == pytest.approx(2 * 10 * 0.030 * 7.41 * 1.1965, rel=1e-4)
    assert q["dV_pct"] == pytest.approx(100 * q["dV_v"] / 127)


# ------------------------------------------------------------------- queda acumulada (A.5.8)

def test_acumulada_independente_do_limite_do_terminal():
    """Terminal com 3,5% em quadro que já acumula 2,5%: 6% ≤ 7% no total, mas OK no terminal (≤ 4%)."""
    ok = verificar_queda_acumulada(3.5, terminal=True, queda_montante_pct=2.5,
                                   origem=OrigemInstalacao.A_TRAFO_PROPRIO, comprimento_linha_principal_m=50, tlim=TLIM)
    assert ok.aprovado and ok.valor == pytest.approx(6.0)
    term = verificar_queda_acumulada(4.5, terminal=True, queda_montante_pct=1.0,
                                     origem=OrigemInstalacao.A_TRAFO_PROPRIO, comprimento_linha_principal_m=50,
                                     tlim=TLIM)
    assert not term.aprovado and len(term.erros) == 1 and "terminal" in term.erros[0].texto
    ambos = verificar_queda_acumulada(4.5, terminal=True, queda_montante_pct=3.0,
                                      origem=OrigemInstalacao.C_PONTO_ENTREGA_BT, comprimento_linha_principal_m=50,
                                      tlim=TLIM)
    assert len(ambos.erros) == 2


def test_acumulada_com_suplementacao():
    r = verificar_queda_acumulada(3.0, terminal=True, queda_montante_pct=4.2, origem=OrigemInstalacao.A_TRAFO_PROPRIO,
                                  comprimento_linha_principal_m=200, tlim=TLIM)
    assert r.memoria["limite_total_pct"] == pytest.approx(7.5) and r.aprovado
    r_c = verificar_queda_acumulada(3.0, terminal=True, queda_montante_pct=2.2,
                                    origem=OrigemInstalacao.C_PONTO_ENTREGA_BT, comprimento_linha_principal_m=200,
                                    tlim=TLIM)
    assert not r_c.aprovado


def test_arvore_de_tres_niveis_propaga_a_queda():
    p = projeto_tres_niveis()
    quedas = quedas_nos_quadros(p, {"QGBT": 1.0, "QD-01": 1.5, "QD-02": 0.8})
    assert quedas["QGBT"].queda_acumulada_pct == pytest.approx(1.0)
    assert quedas["QD-01"].queda_acumulada_pct == pytest.approx(2.5)
    assert quedas["QD-02"].queda_acumulada_pct == pytest.approx(3.3)
    assert quedas["QD-02"].comprimento_linha_principal_m == 450
    assert quedas["QD-02"].caminho == ("QGBT", "QD-01", "QD-02")
    term = verificar_queda_acumulada(3.5, terminal=True, queda_montante_pct=quedas["QD-02"].queda_acumulada_pct,
                                     origem=p.origem_instalacao,
                                     comprimento_linha_principal_m=quedas["QD-02"].comprimento_linha_principal_m,
                                     tlim=TLIM)
    assert term.memoria["limite_total_pct"] == pytest.approx(7.5)
    assert term.valor == pytest.approx(6.8) and term.aprovado


def test_raiz_alimentada_de_fora_soma_a_queda_informada():
    p = projeto_tres_niveis()
    dados = p.model_dump()
    dados["quadros"][1]["queda_acumulada_montante_pct"] = 0.7    # QGBT
    from quadros.modelos import Projeto
    p2 = Projeto.model_validate(dados)
    q = quedas_nos_quadros(p2, {"QGBT": 1.0, "QD-01": 1.5, "QD-02": 0.8})
    assert q["QD-02"].queda_acumulada_pct == pytest.approx(4.0)
