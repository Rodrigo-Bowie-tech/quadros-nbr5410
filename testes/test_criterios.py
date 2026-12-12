"""Fase 5 — seção mínima, sobrecarga, curto-circuito e proteção contra choques (um teste por critério,
com e sem os dados de entrada)."""

import math

import pytest

from quadros.io.tabelas import secoes_comerciais, tabelas_condutor, tabelas_criterios
from quadros.modelos import (Circuito, CurvaDisparo, EsquemaAterramento, Isolacao, MetodoReferencia, SistemaTensao,
                             SituacaoChoque, TipoCarga, TipoDispositivo, Transformador)
from quadros.nucleo.curto_circuito import (ImpedanciaFonte, condutores, correntes_curto, disparo_magnetico, fator_k,
                                           fonte_da_linha, fonte_icc_presumida, fonte_transformador, secao_adiabatica,
                                           temperaturas_fase, temperaturas_pe, verificar_curto_circuito)
from quadros.nucleo.protecao_condutores import laco_de_falta, protecao_choque, tempo_seccionamento
from quadros.nucleo.resultado import ErroEntrada, Nivel
from quadros.nucleo.secao_minima import secao_minima
from quadros.nucleo.sobrecarga import fator_i2, verificar_sobrecarga
from testes.cenarios import TUG, alimentador_11_1, carga

T = tabelas_criterios()
TAB = tabelas_condutor()
SECOES = secoes_comerciais()
SIS = SistemaTensao.V127_220
TRAFO = Transformador(potencia_kva=112.5, impedancia_pct=4)
TRAFO_PCU = Transformador(potencia_kva=112.5, impedancia_pct=4, perdas_cobre_w=1500)


def circ(**kw):
    base = dict(numero=1, descricao="TUG", polos=1, fases=["A"], cargas=[carga(**TUG)], comprimento_m=30,
                metodo_referencia=MetodoReferencia.B1, corrente_nominal_a=20)
    base.update(kw)
    return Circuito(**base)


def textos(r, nivel):
    return [m.texto for m in r.avisos if m.nivel == nivel]


# =================================================================== seção mínima (Tabela 47)

def test_secao_minima_iluminacao_e_forca():
    assert secao_minima([TipoCarga.ILUMINACAO], T["t47"]).valor == 1.5
    assert secao_minima([TipoCarga.TUG], T["t47"]).valor == 2.5
    misto = secao_minima([TipoCarga.ILUMINACAO, TipoCarga.TUE], T["t47"])
    assert misto.valor == 2.5 and misto.memoria["classificacao"] == "forca"
    assert secao_minima([], T["t47"]).valor == 2.5            # reserva / alimentador


def test_secao_minima_verifica_adotada():
    r = secao_minima([TipoCarga.TUG], T["t47"], secao_adotada_mm2=1.5)
    assert not r.aprovado and "2,5" not in r.erros[0].texto and "2.5" in r.erros[0].texto
    assert secao_minima([TipoCarga.ILUMINACAO], T["t47"], secao_adotada_mm2=1.5).aprovado


# =================================================================== sobrecarga (5.3.4)

def test_caso_A11_sobrecarga():
    r = verificar_sobrecarga(corrente_projeto_a=157.2, corrente_nominal_a=200, capacidade_a=200.88,
                             dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2, tdisp=T["tdisp"])
    assert r.aprovado and r.valor == pytest.approx(260)
    assert r.memoria["limite_I2_a"] == pytest.approx(1.45 * 200.88)


def test_fusivel_gg_reprova_onde_disjuntor_passa():
    """A.10: com gG a condição 2 exige I_n ≤ 0,906 I_z."""
    comum = dict(corrente_projeto_a=30, corrente_nominal_a=32, capacidade_a=33, tdisp=T["tdisp"])
    disj = verificar_sobrecarga(dispositivo=TipoDispositivo.DISJUNTOR_NBR_NM_60898, **comum)
    gg = verificar_sobrecarga(dispositivo=TipoDispositivo.FUSIVEL_GG, **comum)
    assert disj.aprovado
    assert not gg.aprovado and "condição 2" in gg.erros[0].texto
    assert gg.memoria["I_ajuste_maximo_a"] == pytest.approx(1.45 * 33 / 1.6)


def test_fator_i2_do_fusivel_por_faixa():
    gg = TipoDispositivo.FUSIVEL_GG
    assert fator_i2(gg, 4, T["tdisp"])[0] == 2.1
    assert fator_i2(gg, 10, T["tdisp"])[0] == 1.9
    assert fator_i2(gg, 16, T["tdisp"])[0] == 1.6
    assert fator_i2(TipoDispositivo.DISJUNTOR_NBR_NM_60898, 16, T["tdisp"])[0] == 1.45


def test_sobrecarga_condicao_1_e_regulagem():
    r = verificar_sobrecarga(corrente_projeto_a=25, corrente_nominal_a=20, capacidade_a=18,
                             dispositivo=TipoDispositivo.DISJUNTOR_NBR_NM_60898, tdisp=T["tdisp"])
    assert len(r.erros) == 3                    # I_b > I_n, I_n > I_z e I_2 > 1,45 I_z
    ir = verificar_sobrecarga(corrente_projeto_a=157, corrente_nominal_a=250, capacidade_a=200.88,
                              corrente_regulagem_a=180, dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2,
                              tdisp=T["tdisp"])
    assert ir.aprovado and ir.valor == pytest.approx(1.3 * 180) and ir.memoria["corrente_ajuste"] == "I_r"


# =================================================================== curto-circuito (A.7)

def test_k_reproduzido_pela_equacao():
    cc = T["cc"]
    assert fator_k(*temperaturas_fase(Isolacao.EPR_XLPE, 185, cc), cc) == pytest.approx(143, abs=0.2)
    assert fator_k(*temperaturas_fase(Isolacao.PVC, 185, cc), cc) == pytest.approx(115, abs=0.2)
    assert fator_k(*temperaturas_fase(Isolacao.PVC, 400, cc), cc) == pytest.approx(103, abs=0.3)
    assert fator_k(*temperaturas_pe(Isolacao.EPR_XLPE, 95, False, cc), cc) == pytest.approx(176, abs=0.2)
    assert fator_k(*temperaturas_pe(Isolacao.EPR_XLPE, 95, True, cc), cc) == pytest.approx(143, abs=0.2)


def test_secao_adiabatica_caso_A11_com_10_ka():
    assert secao_adiabatica(10_000, 0.2, 143) == pytest.approx(31.3, abs=0.05)


def test_transformador_112_5_kva():
    fonte, avisos = fonte_transformador(TRAFO, SIS)
    assert fonte.x_fase_ohm == pytest.approx(0.0172, abs=1e-4) and not fonte.angulo_conhecido
    assert len(avisos) == 2
    fonte_pcu, _ = fonte_transformador(TRAFO_PCU, SIS)
    assert fonte_pcu.r_fase_ohm == pytest.approx(1500 * 220 ** 2 / 112_500 ** 2)
    assert math.hypot(fonte_pcu.r_fase_ohm, fonte_pcu.x_fase_ohm) == pytest.approx(fonte.x_fase_ohm)
    with pytest.raises(ErroEntrada):
        fonte_transformador(Transformador(potencia_kva=112.5, impedancia_pct=1, perdas_cobre_w=5000), SIS)


def test_icc_terminais_do_trafo_7_4_ka():
    """Divergência 3: o trafo do caso limita a I_cc a ≈ 7,4 kA, não 10 kA."""
    fonte, _ = fonte_transformador(TRAFO, SIS)
    c = condutores(alimentador_11_1(), secao_fase=185, secao_neutro=95, secao_pe=95, tab=TAB)
    i = correntes_curto(fonte, SIS, 150, c)
    assert i["Icc3_inicio_a"] == pytest.approx(7381, abs=2)
    assert i["Ift_inicio_a"] == pytest.approx(i["Icc3_inicio_a"], rel=1e-3)   # 127 V ≈ 220/√3


def test_soma_vetorial_contra_soma_de_modulos():
    fonte_pcu, _ = fonte_transformador(TRAFO_PCU, SIS)
    fonte, _ = fonte_transformador(TRAFO, SIS)
    c = condutores(alimentador_11_1(), secao_fase=185, secao_neutro=95, secao_pe=95, tab=TAB)
    vetorial = correntes_curto(fonte_pcu, SIS, 150, c)
    modulos = correntes_curto(fonte, SIS, 150, c)
    assert vetorial["Ift_fim_a"] == pytest.approx(1649, abs=2)      # A.11/A.10: ≈ 1.651 / 1.621 A
    assert modulos["Ift_fim_a"] == pytest.approx(1575, abs=2)       # limite inferior sem P_cu
    assert modulos["Ift_fim_a"] < vetorial["Ift_fim_a"]
    assert vetorial["Icc_min_tipo"] in ("fase-neutro", "fase-terra")


def test_curto_A11_com_tempo_informado():
    fonte, _ = fonte_transformador(TRAFO, SIS)
    alim = alimentador_11_1().model_copy(update={"tempo_atuacao_s": 0.2})
    fase, pe = verificar_curto_circuito(alim, sistema=SIS, fonte=fonte, polos=3, secao_fase=185, secao_neutro=95,
                                        secao_pe=95, corrente_nominal_a=200, cc=T["cc"], tdisp=T["tdisp"], tab=TAB,
                                        secoes=SECOES)
    assert fase.verificado and fase.aprovado
    assert fase.valor == pytest.approx(7381 * math.sqrt(0.2) / 143.08, rel=1e-3)   # ≈ 23,1 mm²
    assert fase.memoria["S_min_comercial_mm2"] == 25
    assert pe.verificado and pe.aprovado and pe.memoria["k"] == pytest.approx(143.08, abs=0.05)
    # caixa moldada sem ajuste do magnético: atuação na I_cc mínima não verificada
    assert any("caixa moldada" in t for t in textos(fase, Nivel.INFO))


def test_curto_sem_icc_nao_verificado():
    fase, pe = verificar_curto_circuito(alimentador_11_1(), sistema=SIS, fonte=None, polos=3, secao_fase=185,
                                        secao_neutro=95, secao_pe=95, corrente_nominal_a=200, cc=T["cc"],
                                        tdisp=T["tdisp"], tab=TAB, secoes=SECOES)
    assert not fase.verificado and not pe.verificado and fase.valor is None
    assert "não verificado" in fase.avisos[0].texto


def test_curto_sem_tempo_e_sem_pe():
    fonte, _ = fonte_transformador(TRAFO, SIS)
    fase, pe = verificar_curto_circuito(alimentador_11_1(), sistema=SIS, fonte=fonte, polos=3, secao_fase=185,
                                        secao_neutro=95, secao_pe=None, corrente_nominal_a=200, cc=T["cc"],
                                        tdisp=T["tdisp"], tab=TAB, secoes=SECOES)
    assert not fase.verificado and any("tempo de atuação" in t for t in textos(fase, Nivel.INFO))
    assert not pe.verificado


def test_realimentacao_curva_termica():
    """A.7.4: I_cc mínima abaixo do magnético garantido (curva D) → térmica refeita com t = 5 s → seção maior."""
    fonte, _ = fonte_transformador(TRAFO, SIS)
    c = circ(curva=CurvaDisparo.D)
    fase, pe = verificar_curto_circuito(c, sistema=SIS, fonte=fonte, polos=1, secao_fase=2.5, secao_neutro=2.5,
                                        secao_pe=2.5, corrente_nominal_a=20, cc=T["cc"], tdisp=T["tdisp"], tab=TAB,
                                        secoes=SECOES)
    i_min = fase.memoria["I_cc_min_a"]
    assert i_min == pytest.approx(231, abs=1) and i_min < 400
    assert fase.valor == pytest.approx(i_min * math.sqrt(5) / 115.0, rel=1e-2)
    assert not fase.aprovado and fase.erros and fase.memoria["S_min_comercial_mm2"] == 6
    assert any("curva térmica" in t for t in textos(fase, Nivel.AVISO))
    assert fase.memoria["correntes"]["Icc_min_tipo"] in ("fase-neutro", "fase-terra")   # monofásico: sem bifásica
    curva_c = verificar_curto_circuito(circ(), sistema=SIS, fonte=fonte, polos=1, secao_fase=2.5, secao_neutro=2.5,
                                       secao_pe=2.5, corrente_nominal_a=20, cc=T["cc"], tdisp=T["tdisp"], tab=TAB,
                                       secoes=SECOES)[0]
    assert not curva_c.verificado            # atua no magnético; sem tempo informado não há o que verificar


def test_disparo_magnetico():
    assert disparo_magnetico(circ(curva=CurvaDisparo.B), 20, T["tdisp"])[0] == 100
    assert disparo_magnetico(circ(curva=CurvaDisparo.C), 20, T["tdisp"])[0] == 200
    mccb = alimentador_11_1()
    assert disparo_magnetico(mccb, 200, T["tdisp"])[0] is None
    assert disparo_magnetico(mccb.model_copy(update={"disparo_magnetico_multiplo": 5}), 200, T["tdisp"])[0] == 1000
    gg = circ(dispositivo=TipoDispositivo.FUSIVEL_GG, curva=None)
    assert disparo_magnetico(gg, 20, T["tdisp"])[0] is None


def test_fontes_da_linha():
    alim = alimentador_11_1()
    assert fonte_da_linha(alim, SIS)[0] is None
    assert fonte_da_linha(alim, SIS, TRAFO)[0].origem.startswith("transformador")
    com_icc = alim.model_copy(update={"icc_presumida_ka": 10})
    f, _ = fonte_da_linha(com_icc, SIS, TRAFO)
    assert f.x_fase_ohm == pytest.approx(220 / (math.sqrt(3) * 10_000)) and not f.angulo_conhecido
    com_z = alim.model_copy(update={"impedancia_montante_ohm": (0.01, 0.02)})
    f, _ = fonte_da_linha(com_z, SIS, TRAFO)
    assert (f.r_laco_ohm, f.x_laco_ohm, f.angulo_conhecido) == (0.01, 0.02, True)
    assert fonte_icc_presumida(10, SIS)[0].r_fase_ohm == 0


def test_fonte_acumula_trecho():
    f = ImpedanciaFonte(0.01, 0.02, 0.01, 0.02, True, "trafo")
    g = f.somar_trecho(0.005, 0.003, 0.012, 0.006, "alimentador QD-01")
    assert (g.r_fase_ohm, g.r_laco_ohm) == (pytest.approx(0.015), pytest.approx(0.022))
    assert g.origem == "trafo + alimentador QD-01"


def test_pe_nao_enfeixado_usa_temperatura_ambiente():
    c = condutores(alimentador_11_1().model_copy(update={"pe_enfeixado": False}), secao_fase=185,
                   secao_neutro=None, secao_pe=95, tab=TAB)
    assert c.memoria["theta_pe_c"] == 30 and c.r_neutro is None
    assert c.r_pe == pytest.approx(0.193 * (1 + 0.00393 * 10))


# =================================================================== choques (A.8, 5.1.2.2.4)

def test_tabela_25():
    assert tempo_seccionamento(127, SituacaoChoque.SITUACAO_1, True, T["t25"])[0] == 0.8
    assert tempo_seccionamento(220, SituacaoChoque.SITUACAO_2, True, T["t25"])[0] == 0.2
    assert tempo_seccionamento(127, SituacaoChoque.SITUACAO_1, False, T["t25"])[0] == 5
    with pytest.raises(ErroEntrada):
        tempo_seccionamento(230, SituacaoChoque.SITUACAO_1, True, T["t25"])


def _choque(linha, fonte, secao_fase=2.5, secao_pe=2.5, i_n=20, terminal=True, esquema=EsquemaAterramento.TN_S):
    return protecao_choque(linha, sistema=SIS, esquema=esquema, fonte=fonte, secao_fase=secao_fase, secao_pe=secao_pe,
                           corrente_nominal_a=i_n, terminal=terminal, situacao=SituacaoChoque.SITUACAO_1, t25=T["t25"],
                           tdisp=T["tdisp"], tab=TAB)


def test_choque_terminal_curva_c_aprova_e_curva_d_reprova():
    fonte, _ = fonte_transformador(TRAFO, SIS)
    ok = _choque(circ(), fonte)
    assert ok.aprovado and ok.verificado and ok.valor == pytest.approx(231, abs=1)
    assert ok.memoria["tempo_maximo_s"] == 0.8
    d = _choque(circ(curva=CurvaDisparo.D), fonte)
    assert not d.aprovado and "curva" in d.erros[0].sugestao and "(B)" in str(d.erros[0])


def test_choque_sem_fonte_usa_metodo_convencional():
    r = _choque(circ(), None)
    assert r.memoria["metodo"].startswith("convencional")
    assert r.valor == pytest.approx(0.8 * 127 / (0.030 * 2 * 7.41 * 1.1965), rel=1e-3)
    assert any("laço de falta parcial" in t for t in textos(r, Nivel.INFO))
    assert not r.aprovado      # 191 A < 200 A: o método convencional é mais severo neste caso


def test_choque_alimentador_A11():
    fonte, _ = fonte_transformador(TRAFO_PCU, SIS)
    alim = alimentador_11_1()
    sem_ajuste = _choque(alim, fonte, secao_fase=185, secao_pe=95, i_n=200, terminal=False)
    assert sem_ajuste.valor == pytest.approx(1649, abs=2) and not sem_ajuste.verificado
    assert any("no máximo" in t for t in textos(sem_ajuste, Nivel.INFO))
    em_5 = _choque(alim.model_copy(update={"disparo_magnetico_multiplo": 5}), fonte, secao_fase=185, secao_pe=95,
                   i_n=200, terminal=False)
    assert em_5.aprovado and not em_5.avisos
    em_10 = _choque(alim.model_copy(update={"disparo_magnetico_multiplo": 10}), fonte, secao_fase=185, secao_pe=95,
                    i_n=200, terminal=False)
    assert em_10.aprovado and textos(em_10, Nivel.AVISO)     # distribuição: AVISO, conferir curva térmica (5 s)


def test_choque_fusivel_e_esquemas_fora_do_escopo():
    fonte, _ = fonte_transformador(TRAFO, SIS)
    gg = _choque(circ(dispositivo=TipoDispositivo.FUSIVEL_GG, curva=None), fonte)
    assert not gg.verificado and any("funde" in t for t in textos(gg, Nivel.INFO))
    tt = _choque(circ(), fonte, esquema=EsquemaAterramento.TT)
    assert not tt.verificado and tt.valor is None
    sem_pe = _choque(circ(), fonte, secao_pe=None)
    assert not sem_pe.verificado


def test_laco_soma_de_modulos_sem_angulo():
    fonte, _ = fonte_transformador(TRAFO, SIS)
    laco = laco_de_falta(circ(), sistema=SIS, fonte=fonte, secao_fase=2.5, secao_pe=2.5, tab=TAB,
                         fracao_convencional=0.8)
    assert "soma de módulos" in laco["metodo"]
    assert laco["Z_s_ohm"] == pytest.approx(0.017209 + math.hypot(laco["R_cabo_ohm"], laco["X_cabo_ohm"]), rel=1e-4)
