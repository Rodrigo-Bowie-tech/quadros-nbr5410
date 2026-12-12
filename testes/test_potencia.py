"""Fase 2 — potência, FP e corrente de projeto (Anexo A, A.2; casos 11.1 e 11.6)."""

import math

import pytest

from quadros.modelos import Circuito, MetodoReferencia, SistemaTensao, TipoCarga
from quadros.nucleo.potencia import (Potencias, calcular_circuito, composicao_vetorial, corrente_projeto,
                                     potencia_carga, potencia_circuito, potencias_de_projeto, tensao_referencia)
from quadros.nucleo.resultado import Nivel
from testes.cenarios import CHUVEIRO, FLUORESCENTE, LED, TUG, carga, quadro_40_circuitos

TOL = 5.0  # tolerância de tensão da carga (%), default da ConfiguracaoProjeto


def circ(cargas, polos=1, fases=("A",), **kw):
    base = dict(numero=1, descricao="teste", polos=polos, fases=list(fases), cargas=cargas, comprimento_m=10,
                metodo_referencia=MetodoReferencia.B1, tem_neutro=polos == 1)
    base.update(kw)
    return Circuito(**base)


# ----------------------------------------------------------------- corrente pelos três arranjos

@pytest.mark.parametrize("sistema", list(SistemaTensao))
@pytest.mark.parametrize("polos", [1, 2, 3])
def test_corrente_pelos_tres_arranjos_e_tres_sistemas(sistema, polos):
    s = 10_000.0
    r = corrente_projeto(s, polos, sistema)
    esperado = {1: s / sistema.tensao_fase, 2: s / sistema.tensao_linha,
                3: s / (math.sqrt(3) * sistema.tensao_linha)}[polos]
    assert r.valor == pytest.approx(esperado, rel=1e-12)
    assert r.memoria["tensao_v"] == (sistema.tensao_fase if polos == 1 else sistema.tensao_linha)
    assert r.item_norma and r.aprovado


def test_tensao_referencia():
    assert tensao_referencia(1, SistemaTensao.V220_380) == (220, "fase")
    assert tensao_referencia(2, SistemaTensao.V220_380) == (380, "linha")
    assert tensao_referencia(3, SistemaTensao.V254_440) == (440, "linha")


def test_caso_11_1_corrente_do_alimentador():
    """S_instalada 74.864 VA, FD 0,80 → 59.891 VA → I_b = 157,2 A em 127/220."""
    c = circ([carga("Quadro", TipoCarga.TUE, 74_864 * 0.92, 0.92)], polos=3, fases="ABC", tem_neutro=True,
             fator_demanda=0.80)
    pot, corr = calcular_circuito(c, SistemaTensao.V127_220, tolerancia_tensao_pct=TOL)
    assert pot.valor == pytest.approx(59_891.2, abs=0.01)
    assert corr.valor == pytest.approx(157.17, abs=0.01)
    assert round(corr.valor, 1) == 157.2


# ----------------------------------------------------------------- FP por composição vetorial

def test_fp_resultante_misto_fluorescente_led():
    """A.2.2: 10 × 80 W FP 0,52 + 10 × 36 W FP 0,94."""
    r = potencia_circuito(circ([carga(**FLUORESCENTE, qtd=10), carga(**LED, qtd=10)]), SistemaTensao.V127_220,
                          tolerancia_tensao_pct=TOL)
    m = r.memoria
    q = 800 * math.tan(math.acos(0.52)) + 360 * math.tan(math.acos(0.94))
    assert m["P_instalada_w"] == pytest.approx(1160)
    assert m["Q_instalada_var"] == pytest.approx(q)
    assert m["S_instalada_va"] == pytest.approx(math.hypot(1160, q))
    assert m["FP_resultante"] == pytest.approx(0.6260, abs=1e-4)
    # a soma aritmética de S superestima e fica só como comparação
    assert m["S_soma_aritmetica_va"] == pytest.approx(800 / 0.52 + 360 / 0.94)
    assert m["S_soma_aritmetica_va"] > m["S_instalada_va"]
    assert m["superestimativa_soma_aritmetica_pct"] == pytest.approx(3.7, abs=0.1)


def test_fp_de_cargas_iguais_e_o_proprio_fp():
    r = potencia_circuito(circ([carga(**FLUORESCENTE, qtd=6)]), SistemaTensao.V127_220, tolerancia_tensao_pct=TOL)
    assert r.memoria["FP_resultante"] == pytest.approx(0.52)
    assert r.valor == pytest.approx(480 / 0.52)


def test_composicao_vetorial_soma_p_e_q():
    total = composicao_vetorial([Potencias(1000, 0), Potencias(0, 1000)])
    assert total.aparente_va == pytest.approx(math.sqrt(2) * 1000)
    assert total.fator_potencia == pytest.approx(1 / math.sqrt(2))
    assert Potencias(0, 0).fator_potencia is None


def test_potencias_de_aparente():
    p = Potencias.de_aparente(1000, 0.8)
    assert (p.ativa_w, p.reativa_var) == (pytest.approx(800), pytest.approx(600))


# ----------------------------------------------------------------- motores e rendimento

def test_motor_A_2_3():
    """I_b = P_eixo / (√3 × V × FP × η); 10 cv (735,5 W/cv), η 0,88, FP 0,85, 380 V."""
    motor = carga("Motor 10 cv", TipoCarga.MOTOR, 7355, 0.85, eta=0.88)
    assert potencia_carga(motor).ativa_w == pytest.approx(7355 / 0.88)   # absorvida ≠ eixo
    c = circ([motor], polos=3, fases="ABC")
    _, corr = calcular_circuito(c, SistemaTensao.V220_380, tolerancia_tensao_pct=TOL)
    assert corr.valor == pytest.approx(7355 / (math.sqrt(3) * 380 * 0.85 * 0.88))
    assert corr.valor == pytest.approx(14.94, abs=0.01)


# ----------------------------------------------------------------- fator de demanda

def test_fator_de_demanda_aplicado_a_p_e_q():
    r = potencia_circuito(circ([carga(**TUG, qtd=10)], fator_demanda=0.5), SistemaTensao.V127_220,
                          tolerancia_tensao_pct=TOL)
    assert r.memoria["S_projeto_va"] == pytest.approx(0.5 * r.memoria["S_instalada_va"])
    assert r.memoria["P_projeto_w"] == pytest.approx(500)
    assert potencias_de_projeto(r).fator_potencia == pytest.approx(0.92)


def test_circuito_que_alimenta_quadro_usa_a_demanda_dele():
    c = circ([], polos=3, fases="ABC", quadro_alimentado="QD-01")
    jusante = Potencias.de_aparente(30_000, 0.9)
    r = potencia_circuito(c, SistemaTensao.V220_380, tolerancia_tensao_pct=TOL, potencia_quadro_jusante=jusante)
    assert r.valor == pytest.approx(30_000)
    assert r.memoria["FP_resultante"] == pytest.approx(0.9)
    sem = potencia_circuito(c, SistemaTensao.V220_380, tolerancia_tensao_pct=TOL)
    assert sem.valor == 0 and any(m.nivel == Nivel.INFO for m in sem.avisos)


def test_fd_duas_vezes_no_mesmo_grupo_gera_aviso():
    c = circ([], polos=3, fases="ABC", quadro_alimentado="QD-01", fator_demanda=0.8)
    r = potencia_circuito(c, SistemaTensao.V220_380, tolerancia_tensao_pct=TOL,
                          potencia_quadro_jusante=Potencias.de_aparente(30_000, 0.9))
    assert any(m.nivel == Nivel.AVISO and "duas vezes" in m.texto for m in r.avisos)


# ----------------------------------------------------------------- avisos e premissas

def test_fp_presumido_registrado_como_premissa():
    r = potencia_circuito(circ([carga(**TUG, qtd=4)]), SistemaTensao.V127_220, tolerancia_tensao_pct=TOL)
    assert any(m.nivel == Nivel.INFO and "FP presumido" in m.texto for m in r.avisos)


def test_tensao_da_carga_incompativel():
    chuveiro_220 = carga(**CHUVEIRO, tensao=220)
    mono = potencia_circuito(circ([chuveiro_220]), SistemaTensao.V127_220, tolerancia_tensao_pct=TOL)
    assert any(m.nivel == Nivel.AVISO and "127 V" in m.texto for m in mono.avisos)
    bi = potencia_circuito(circ([chuveiro_220], polos=2, fases="AB"), SistemaTensao.V127_220,
                           tolerancia_tensao_pct=TOL)
    assert not any(m.nivel == Nivel.AVISO for m in bi.avisos)
    mono_380 = potencia_circuito(circ([chuveiro_220]), SistemaTensao.V220_380, tolerancia_tensao_pct=TOL)
    assert not any(m.nivel == Nivel.AVISO for m in mono_380.avisos)


def test_bifasico_com_neutro_informa_premissa():
    r = potencia_circuito(circ([carga(**TUG)], polos=2, fases="AB", tem_neutro=True), SistemaTensao.V127_220,
                          tolerancia_tensao_pct=TOL)
    assert any("2F+N" in m.texto for m in r.avisos)


def test_sem_arredondamento_intermediario():
    r = potencia_circuito(circ([carga(**FLUORESCENTE, qtd=3)]), SistemaTensao.V127_220, tolerancia_tensao_pct=TOL)
    assert math.isclose(r.memoria["S_instalada_va"], 240 / 0.52, rel_tol=1e-14)


def test_mensagem_e_erros():
    from quadros.nucleo.resultado import Mensagem, ResultadoCriterio
    m = Mensagem(Nivel.ERRO, "I_n > I_z", "NBR 5410:2004, 5.3.4.1")
    assert str(m) == "ERRO: I_n > I_z [NBR 5410:2004, 5.3.4.1]"
    r = ResultadoCriterio(1, "x", "y", None, {}, False, (m, Mensagem(Nivel.INFO, "z")))
    assert r.erros == (m,)


# ----------------------------------------------------------------- caso 11.6 (parte da Fase 2)

def _resultados(quadro):
    return {c.numero: calcular_circuito(c, quadro.sistema_tensao, tolerancia_tensao_pct=TOL)
            for c in quadro.circuitos}


def test_quadro_40_circuitos_calcula_todos():
    q = quadro_40_circuitos()
    res = _resultados(q)
    assert len(res) == 40
    for n, (pot, corr) in res.items():
        assert corr.valor >= 0
        assert pot.memoria["S_projeto_va"] == pytest.approx(pot.valor)
    assert res[40][0].valor == 0   # reserva


def test_defeito_8_4_trifasico_em_220_380_usa_raiz3_vezes_380():
    q = quadro_40_circuitos(SistemaTensao.V220_380)
    motor = next(c for c in q.circuitos if c.polos == 3)
    pot, corr = calcular_circuito(motor, q.sistema_tensao, tolerancia_tensao_pct=TOL)
    assert corr.memoria["divisor"] == pytest.approx(math.sqrt(3) * 380)
    corrente_da_planilha = round(pot.valor, 0) / 381     # BF: divisor fixo 381 para 3 polos
    assert corrente_da_planilha / corr.valor == pytest.approx(math.sqrt(3) * 380 / 381, rel=1e-3)  # ≈ 1,73


def test_defeito_8_4_planilha_superestima_100pct_em_254_440():
    q = quadro_40_circuitos(SistemaTensao.V254_440)
    motor = next(c for c in q.circuitos if c.polos == 3)
    pot, corr = calcular_circuito(motor, q.sistema_tensao, tolerancia_tensao_pct=TOL)
    assert (pot.valor / 381) / corr.valor == pytest.approx(2.0, abs=0.01)


def test_defeito_8_6_fluorescente_recebe_fp_052():
    q = quadro_40_circuitos()
    fluor = [c for c in q.circuitos if c.descricao.startswith("Iluminação fluorescente")]
    assert len(fluor) == 5
    for c in fluor:
        pot, _ = calcular_circuito(c, q.sistema_tensao, tolerancia_tensao_pct=TOL)
        assert pot.memoria["FP_resultante"] == pytest.approx(0.52)
        # a planilha dava FP 1,00 a iluminação: corrente 48% menor que a real
        assert pot.memoria["P_instalada_w"] / pot.valor == pytest.approx(0.52)


def test_corrente_do_mesmo_quadro_cai_com_a_tensao_do_sistema():
    i = {s: _resultados(quadro_40_circuitos(s))[6][1].valor for s in SistemaTensao}
    assert i[SistemaTensao.V127_220] > i[SistemaTensao.V220_380] > i[SistemaTensao.V254_440]
