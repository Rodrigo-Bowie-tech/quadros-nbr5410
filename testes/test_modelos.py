"""Testes dos modelos de entrada (Fase 1): validação de forma e da árvore de quadros."""

import pytest
from pydantic import ValidationError

from quadros.modelos import (Alimentador, ArranjoCabos, Carga, Circuito, Isolacao, MetodoReferencia,
                             OrigemInstalacao, Projeto, Quadro, SistemaTensao, TensaoIsolamento, TipoCarga,
                             TipoDispositivo)


def alimentador(**kw):
    base = dict(comprimento_m=150, metodo_referencia=MetodoReferencia.D, linha_subterranea=True,
                circuitos_agrupados=2, espacamento_dutos_m="0.25")
    base.update(kw)
    return Alimentador(**base)


def circuito(numero=1, **kw):
    base = dict(numero=numero, descricao="Iluminação sala", polos=1, fases=["A"], comprimento_m=20,
                metodo_referencia=MetodoReferencia.B1,
                cargas=[Carga(descricao="LED", tipo=TipoCarga.ILUMINACAO, potencia_w=36, fator_potencia=0.94,
                              quantidade=10)])
    base.update(kw)
    return Circuito(**base)


def quadro(ident="QGBT", montante=None, circuitos=None, sistema=SistemaTensao.V127_220):
    return Quadro(identificacao=ident, sistema_tensao=sistema, alimentador=alimentador(),
                  quadro_montante=montante, circuitos=circuitos if circuitos is not None else [circuito()])


# ----------------------------------------------------------------- enumerações

@pytest.mark.parametrize("sistema,vf,vl", [(SistemaTensao.V127_220, 127, 220),
                                           (SistemaTensao.V220_380, 220, 380),
                                           (SistemaTensao.V254_440, 254, 440)])
def test_tensoes_do_sistema(sistema, vf, vl):
    assert (sistema.tensao_fase, sistema.tensao_linha) == (vf, vl)


# ----------------------------------------------------------------- carga e circuito

@pytest.mark.parametrize("campo,valor", [("fator_potencia", 0), ("fator_potencia", 1.2), ("rendimento", 1.5),
                                         ("potencia_w", -10), ("quantidade", 0)])
def test_carga_rejeita_valores_invalidos(campo, valor):
    dados = dict(descricao="x", tipo=TipoCarga.TUG, potencia_w=100)
    dados[campo] = valor
    with pytest.raises(ValidationError):
        Carga(**dados)


def test_circuito_valido_e_defaults_da_planilha():
    c = circuito()
    assert c.isolacao == Isolacao.PVC and c.tensao_isolamento == TensaoIsolamento.V450_750
    assert c.queda_admissivel_pct == 4.0 and c.condutores_paralelo == 1


def test_polos_e_fases_devem_bater():
    with pytest.raises(ValidationError, match="polo"):
        circuito(polos=3, fases=["A", "B"])


def test_fase_repetida():
    with pytest.raises(ValidationError, match="repetida"):
        circuito(polos=2, fases=["A", "A"], tem_neutro=False)


def test_monofasico_exige_neutro():
    with pytest.raises(ValidationError, match="neutro"):
        circuito(tem_neutro=False)


def test_paralelo_exige_confirmacao_de_simetria():
    with pytest.raises(ValidationError, match="simétrico"):
        circuito(condutores_paralelo=2)
    assert circuito(condutores_paralelo=2, arranjo_simetrico_confirmado=True).condutores_paralelo == 2


def test_metodo_d_e_subterraneo_andam_juntos():
    with pytest.raises(ValidationError, match="subterr"):
        circuito(metodo_referencia=MetodoReferencia.D)
    with pytest.raises(ValidationError, match="método de referência D"):
        circuito(linha_subterranea=True)


def test_metodo_g_exige_arranjo_espacado():
    with pytest.raises(ValidationError, match="espaçado"):
        circuito(metodo_referencia=MetodoReferencia.G, arranjo=ArranjoCabos.TRIFOLIO)


def test_regulagem_so_em_caixa_moldada():
    with pytest.raises(ValidationError, match="I_r"):
        circuito(corrente_regulagem_a=20)
    c = circuito(dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2, curva=None,
                 corrente_nominal_a=100, corrente_regulagem_a=80)
    assert c.corrente_regulagem_a == 80
    with pytest.raises(ValidationError, match="superar"):
        circuito(dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2, curva=None,
                 corrente_nominal_a=100, corrente_regulagem_a=120)


def test_circuito_sem_carga_precisa_ser_reserva():
    with pytest.raises(ValidationError, match="reserva"):
        circuito(cargas=[])
    assert circuito(cargas=[], reserva=True).reserva


def test_circuito_de_quadro_nao_leva_cargas_avulsas():
    with pytest.raises(ValidationError, match="jusante"):
        circuito(quadro_alimentado="QD-01")


def test_quadro_rejeita_circuito_repetido():
    with pytest.raises(ValidationError, match="repetido"):
        quadro(circuitos=[circuito(1), circuito(1)])


def test_alimentador_defaults_premissas_da_planilha():
    a = alimentador()
    assert a.isolacao == Isolacao.EPR_XLPE and a.tensao_isolamento == TensaoIsolamento.KV0_6_1
    assert a.queda_admissivel_pct == 2.0


# ----------------------------------------------------------------- árvore de quadros

def projeto_tres_niveis():
    alimenta_qd1 = circuito(10, descricao="Alimentação QD-01", polos=3, fases=["A", "B", "C"], cargas=[],
                            quadro_alimentado="QD-01")
    alimenta_qd2 = circuito(5, descricao="Alimentação QD-02", polos=3, fases=["A", "B", "C"], cargas=[],
                            quadro_alimentado="QD-02")
    return Projeto(nome="Teste", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO, quadros=[
        quadro("QD-02", montante="QD-01"),
        quadro("QGBT", circuitos=[circuito(1), alimenta_qd1]),
        quadro("QD-01", montante="QGBT", circuitos=[circuito(1), alimenta_qd2]),
    ])


def test_arvore_de_tres_niveis():
    p = projeto_tres_niveis()
    assert p.raizes() == ["QGBT"]
    assert p.ordem_de_calculo() == ["QD-02", "QD-01", "QGBT"]


def test_montante_inexistente():
    with pytest.raises(ValidationError, match="não existe"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.C_PONTO_ENTREGA_BT,
                quadros=[quadro("QD-01", montante="QGBT")])


def test_ciclo_detectado():
    a = quadro("A", montante="B", circuitos=[circuito(1, descricao="alim B", polos=3, fases=["A", "B", "C"],
                                                      cargas=[], quadro_alimentado="B")])
    b = quadro("B", montante="A", circuitos=[circuito(1, descricao="alim A", polos=3, fases=["A", "B", "C"],
                                                      cargas=[], quadro_alimentado="A")])
    with pytest.raises(ValidationError, match="ciclo"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO, quadros=[a, b])


def test_quadro_repetido():
    with pytest.raises(ValidationError, match="repetida"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO, quadros=[quadro(), quadro()])


def test_quadro_com_montante_mas_sem_circuito_que_o_alimente():
    with pytest.raises(ValidationError, match="nenhum circuito"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO,
                quadros=[quadro("QGBT"), quadro("QD-01", montante="QGBT")])


def test_circuito_aponta_quadro_com_outro_montante():
    alim = circuito(9, descricao="alim", polos=3, fases=["A", "B", "C"], cargas=[], quadro_alimentado="QD-01")
    with pytest.raises(ValidationError, match="quadro_montante"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO,
                quadros=[quadro("QGBT", circuitos=[circuito(1), alim]), quadro("QD-01")])


def test_sistema_de_tensao_diferente_sem_trafo():
    alim = circuito(9, descricao="alim", polos=3, fases=["A", "B", "C"], cargas=[], quadro_alimentado="QD-01")
    with pytest.raises(ValidationError, match="sistema"):
        Projeto(nome="x", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO,
                quadros=[quadro("QGBT", circuitos=[circuito(1), alim]),
                         quadro("QD-01", montante="QGBT", sistema=SistemaTensao.V220_380)])


def test_queda_montante_so_em_quadro_raiz():
    p = projeto_tres_niveis()
    dados = p.model_dump()
    dados["quadros"][0]["queda_acumulada_montante_pct"] = 1.0   # QD-02, interno
    with pytest.raises(ValidationError, match="calculada pelo programa"):
        Projeto.model_validate(dados)


def test_projeto_roda_ida_e_volta_em_json():
    p = projeto_tres_niveis()
    assert Projeto.model_validate_json(p.model_dump_json()) == p
