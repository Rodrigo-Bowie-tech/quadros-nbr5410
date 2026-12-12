"""Fase 3 — ampacidade (NBR 5410 6.2.5; Anexo A, A.6; caso 11.1; defeitos 8.1 e 8.2)."""

import pytest

from quadros.io.tabelas import carregar, serie_protecao, tabelas_ampacidade
from quadros.modelos import (ArranjoCabos, Circuito, ConfiguracaoProjeto, Isolacao, MetodoReferencia,
                             SistemaTensao, TipoCarga, TipoDispositivo)
from quadros.nucleo.ampacidade import (capacidade_conducao, coluna_ampacidade, condutores_carregados,
                                       dimensionar_ampacidade, fator_agrupamento, fator_profundidade,
                                       fator_resistividade_solo, fator_temperatura, fatores_correcao,
                                       selecionar_secao)
from quadros.nucleo.potencia import calcular_circuito
from quadros.nucleo.protecao import piso_por_tipo, selecionar_corrente_nominal
from quadros.nucleo.resultado import ErroEntrada, Nivel
from testes.cenarios import TUG, alimentador_11_1, carga, quadro_40_circuitos

TAB = tabelas_ampacidade()
CFG = ConfiguracaoProjeto()
T46 = carregar("tabela_46_condutores_carregados")


def circ(**kw):
    base = dict(numero=1, descricao="teste", polos=1, fases=["A"], cargas=[carga(**TUG)], comprimento_m=10,
                metodo_referencia=MetodoReferencia.B1)
    base.update(kw)
    return Circuito(**base)


def niveis(resultado, nivel):
    return [m for m in resultado.avisos if m.nivel == nivel]


# ------------------------------------------------------------------- caso 11.1 / A.11

def test_caso_11_1_ampacidade():
    alim = alimentador_11_1()
    r = dimensionar_ampacidade(alim, polos=3, tem_neutro=True, corrente_projeto_a=157.17, corrente_nominal_a=200,
                               config=CFG, tab=TAB)
    m = r.memoria
    assert m["fatores"]["FCT"]["valor"] == 0.93
    assert m["fatores"]["FCA"]["valor"] == 0.90
    assert m["fatores"]["FCA"]["tabela"] == "Tabela 45"
    assert m["fatores"]["FCN"]["valor"] == 1.0 and m["fatores"]["FCP"]["valor"] == 1.0
    assert m["fatores"]["produto"] == pytest.approx(0.837)
    assert m["I_tabela_a"] == pytest.approx(238.95, abs=0.01)
    assert m["coluna"] == "D-3" and m["condutores_carregados"] == 3
    # Divergência do roteiro (11.1 e A.11 indicam 150 mm²): pela Tabela 37, D-3, o 120 mm² tem 240 A ≥ 239,0 A.
    assert r.valor == 120
    assert m["I_z_tab_a"] == 240
    assert m["I_z_a"] == pytest.approx(200.88)
    assert r.aprovado and not r.erros
    assert r.tabela == "Tabelas 37 e 39, coluna D-3"


def test_caso_11_1_seccao_150_tem_iz_226_8():
    """Valor que o roteiro cita para o 150 mm², conferido pela verificação com seção imposta."""
    r = dimensionar_ampacidade(alimentador_11_1(), polos=3, tem_neutro=True, corrente_projeto_a=157.17,
                               corrente_nominal_a=200, config=CFG, tab=TAB, secao_imposta_mm2=150)
    assert r.memoria["I_z_a"] == pytest.approx(226.8, abs=0.05)
    assert r.memoria["secao_origem"] == "imposta (verificação)"


def test_caso_11_1_resistividade_nao_informada_vira_premissa():
    r = dimensionar_ampacidade(alimentador_11_1(), polos=3, tem_neutro=True, corrente_projeto_a=157.17,
                               corrente_nominal_a=200, config=CFG, tab=TAB)
    assert any("resistividade" in m.texto for m in niveis(r, Nivel.INFO))


# ------------------------------------------------------------------- defeito 8.1

def test_defeito_8_1_fatores_entram_na_selecao():
    """I_n 32 A, B1-2 PVC, 5 circuitos (0,60) a 35 °C (0,94): a planilha pega 4 mm² (32 A sem corrigir)."""
    c = circ(circuitos_agrupados=5, temperatura_ambiente_c=35)
    r = dimensionar_ampacidade(c, polos=1, tem_neutro=True, corrente_projeto_a=30, corrente_nominal_a=32,
                               config=CFG, tab=TAB)
    assert r.memoria["fatores"]["produto"] == pytest.approx(0.94 * 0.60)
    assert r.memoria["I_tabela_a"] == pytest.approx(32 / 0.564)
    assert r.valor == 10   # 57 A ≥ 56,7 A
    # o que a planilha faz: entra com I_n = 32 A direto na tabela → 4 mm², que não suporta I_n
    secao_planilha, _ = selecionar_secao(32, "B1-2", TAB.ampacidade_pvc, [float(s) for s in TAB.secoes["secoes"]])
    assert secao_planilha == 4
    verif = dimensionar_ampacidade(c, polos=1, tem_neutro=True, corrente_projeto_a=30, corrente_nominal_a=32,
                                   config=CFG, tab=TAB, secao_imposta_mm2=secao_planilha)
    assert not verif.aprovado
    assert verif.memoria["I_z_a"] == pytest.approx(32 * 0.564)
    assert any("subdimensionado" in m.texto for m in verif.erros)


def test_usa_i_n_e_nao_i_b():
    c = circ()
    r = dimensionar_ampacidade(c, polos=1, tem_neutro=True, corrente_projeto_a=15, corrente_nominal_a=25,
                               config=CFG, tab=TAB)
    assert r.memoria["I_tabela_a"] == 25
    assert r.valor == 4   # B1-2 PVC: 2,5 → 24 A < 25 A


# ------------------------------------------------------------------- defeito 8.2

def _fca_planilha_deslizante(numero_circuito: int, referencia: int):
    """INDEX(AGRUPAMENTO!C{r-2}:N{r+2}, MATCH(ref, AGRUPAMENTO!B{r-2}:B{r+2}, 0)) na linha r = n + 4.

    A aba tem as referências 1 a 5 nas linhas 3 a 7; fora disso o MATCH não acha a chave (#N/D).
    """
    linha = numero_circuito + 4
    inicio, fim = linha - 2, linha + 2
    linha_da_referencia = referencia + 2
    return "ok" if inicio <= linha_da_referencia <= fim else "#N/D"


def test_defeito_8_2_circuito_40_recebe_fca_correto():
    q = quadro_40_circuitos()
    t42 = carregar("tabela_42_agrupamento")
    for c in q.circuitos:
        fca, _ = fator_agrupamento(c, TAB)
        esperado = t42["valores"]["1"]["fatores"][min(c.circuitos_agrupados, 8) - 1]
        assert fca.valor == esperado, c.numero
    c40 = q.circuitos[-1]
    assert c40.numero == 40 and c40.circuitos_agrupados == 5
    assert fator_agrupamento(c40, TAB)[0].valor == 0.60
    assert fator_temperatura(c40.temperatura_ambiente_c, c40.isolacao, False, TAB.temperatura).valor == 0.94
    assert _fca_planilha_deslizante(40, 1) == "#N/D"
    assert _fca_planilha_deslizante(1, 1) == "ok"


def test_quadro_40_circuitos_dimensiona_todos():
    q = quadro_40_circuitos()
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_NBR_NM_60898)
    for c in q.circuitos:
        _, corr = calcular_circuito(c, q.sistema_tensao, tolerancia_tensao_pct=5)
        prot = selecionar_corrente_nominal(corr.valor, c.dispositivo, serie, fonte)
        r = dimensionar_ampacidade(c, polos=c.polos, tem_neutro=c.tem_neutro, corrente_projeto_a=corr.valor,
                                   corrente_nominal_a=prot.valor, config=CFG, tab=TAB)
        assert r.aprovado, c.numero
        assert r.memoria["I_z_a"] >= prot.valor


# ------------------------------------------------------------------- condutores carregados (Tabela 46)

@pytest.mark.parametrize("polos,neutro,tdh,esperado,coluna,fcn", [
    (1, True, 0, 2, 2, 1.0),
    (2, False, 0, 2, 2, 1.0),
    (2, True, 0, 3, 3, 1.0),
    (3, False, 0, 3, 3, 1.0),
    (3, True, 15, 3, 3, 1.0),
    (3, True, 20, 4, 3, 0.86),
    (3, True, 40, 4, 3, 0.86),
    (3, False, 40, 3, 3, 1.0),
])
def test_condutores_carregados(polos, neutro, tdh, esperado, coluna, fcn):
    c = condutores_carregados(polos, neutro, tdh, 100, T46)
    assert (c.quantidade, c.coluna_tabela, c.fcn) == (esperado, coluna, fcn)


def test_tdh_20_e_40_A_6_2():
    c20 = condutores_carregados(3, True, 20, 100, T46)
    assert not c20.neutro_dimensiona
    c40 = condutores_carregados(3, True, 40, 100, T46)
    assert c40.neutro_dimensiona and c40.corrente_neutro_a == pytest.approx(120)
    assert any(m.nivel == Nivel.AVISO for m in c40.avisos)


def test_tdh_alto_faz_o_neutro_dimensionar_a_secao():
    c = circ(polos=3, fases=["A", "B", "C"], tem_neutro=True, tdh_terceira_harmonica_pct=40)
    r = dimensionar_ampacidade(c, polos=3, tem_neutro=True, corrente_projeto_a=50, corrente_nominal_a=50,
                               config=CFG, tab=TAB)
    assert r.memoria["corrente_referencia_a"] == pytest.approx(60)
    assert r.memoria["fatores"]["FCN"]["valor"] == 0.86
    assert r.memoria["I_tabela_a"] == pytest.approx(60 / 0.86)
    assert r.memoria["coluna"] == "B1-3"


def test_tdh_em_monofasico_so_informa():
    c = condutores_carregados(1, True, 30, 10, T46)
    assert c.quantidade == 2 and any(m.nivel == Nivel.INFO for m in c.avisos)


# ------------------------------------------------------------------- colunas

def test_colunas():
    assert coluna_ampacidade(MetodoReferencia.B1, 3, ArranjoCabos.TRIFOLIO) == "B1-3"
    assert coluna_ampacidade(MetodoReferencia.F, 3, ArranjoCabos.TRIFOLIO) == "F-3TRI"
    assert coluna_ampacidade(MetodoReferencia.F, 3, ArranjoCabos.JUSTAPOSTOS_PLANO) == "F-3JUST"
    assert coluna_ampacidade(MetodoReferencia.F, 2, ArranjoCabos.TRIFOLIO) == "F-2"
    assert coluna_ampacidade(MetodoReferencia.G, 3, ArranjoCabos.ESPACADOS_HORIZONTAL) == "G-3HOR"
    assert coluna_ampacidade(MetodoReferencia.G, 3, ArranjoCabos.ESPACADOS_VERTICAL) == "G-3VER"
    with pytest.raises(ErroEntrada):
        coluna_ampacidade(MetodoReferencia.G, 2, ArranjoCabos.ESPACADOS_VERTICAL)


def test_validacao_metodo_e_arranjo():
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="método E"):
        circ(metodo_referencia=MetodoReferencia.E, arranjo=ArranjoCabos.TRIFOLIO)
    with pytest.raises(ValidationError, match="método F"):
        circ(metodo_referencia=MetodoReferencia.F, arranjo=ArranjoCabos.MULTIPOLAR)
    with pytest.raises(ValidationError, match="diretamente_enterrado"):
        circ(diretamente_enterrado=True)


# ------------------------------------------------------------------- fatores

def test_fct_interpola_e_recusa_fora_da_faixa():
    assert fator_temperatura(32.5, Isolacao.PVC, False, TAB.temperatura).valor == pytest.approx(0.97)
    assert "interpolado" in fator_temperatura(32.5, Isolacao.PVC, False, TAB.temperatura).detalhe
    assert fator_temperatura(20, Isolacao.EPR_XLPE, True, TAB.temperatura).valor == 1.0
    with pytest.raises(ErroEntrada):
        fator_temperatura(65, Isolacao.PVC, False, TAB.temperatura)   # PVC não tabelado acima de 60 °C
    with pytest.raises(ErroEntrada):
        fator_temperatura(5, Isolacao.EPR_XLPE, False, TAB.temperatura)


def test_fca_tabela_42_faixas_e_extrapolacao():
    assert fator_agrupamento(circ(circuitos_agrupados=10), TAB)[0].valor == 0.50
    assert fator_agrupamento(circ(circuitos_agrupados=25), TAB)[0].valor == 0.38
    c = circ(metodo_referencia=MetodoReferencia.C, forma_agrupamento=2, circuitos_agrupados=14)
    fca, avisos = fator_agrupamento(c, TAB)
    assert fca.valor == 0.70 and any("em branco" in m.texto for m in avisos)


def test_fca_metodo_incompativel_com_a_forma():
    with pytest.raises(ErroEntrada):
        fator_agrupamento(circ(forma_agrupamento=4, circuitos_agrupados=3), TAB)   # ref 4 é E/F, não B1
    c = circ(metodo_referencia=MetodoReferencia.E, arranjo=ArranjoCabos.MULTIPOLAR, forma_agrupamento=4,
             circuitos_agrupados=3)
    assert fator_agrupamento(c, TAB)[0].valor == 0.82


def test_fca_enterrados():
    base = dict(metodo_referencia=MetodoReferencia.D, linha_subterranea=True, circuitos_agrupados=3)
    with pytest.raises(ErroEntrada):
        fator_agrupamento(circ(**base), TAB)                      # sem espaçamento: não presume
    assert fator_agrupamento(circ(**base, espacamento_dutos_m="nulo"), TAB)[0].valor == 0.75
    assert fator_agrupamento(circ(**base, espacamento_dutos_m="nulo", dutos_enterrados="um_condutor_por_duto"),
                             TAB)[0].valor == 0.70
    direto = dict(base, diretamente_enterrado=True)
    with pytest.raises(ErroEntrada):
        fator_agrupamento(circ(**direto), TAB)
    assert fator_agrupamento(circ(**direto, espacamento_cabos_enterrados="0.25"), TAB)[0].valor == 0.80
    with pytest.raises(ErroEntrada):
        fator_agrupamento(circ(**dict(direto, circuitos_agrupados=7), espacamento_cabos_enterrados="nula"), TAB)
    with pytest.raises(ErroEntrada):
        fator_agrupamento(circ(**dict(base, circuitos_agrupados=8), espacamento_dutos_m="nulo"), TAB)
    assert fator_agrupamento(circ(**dict(base, circuitos_agrupados=1)), TAB)[0].valor == 1.0


def test_fca_baixo_gera_aviso():
    c = circ(circuitos_agrupados=6)   # 0,57 < 0,6
    carregados = condutores_carregados(1, True, 0, 10, T46)
    f = fatores_correcao(c, carregados, CFG, TAB)
    assert any(m.nivel == Nivel.AVISO and "revisar o arranjo" in m.texto for m in f.avisos)


def test_resistividade_do_solo():
    assert fator_resistividade_solo(1.0, True, TAB.resistividade_solo)[0].valor == 1.18
    assert fator_resistividade_solo(1.25, True, TAB.resistividade_solo)[0].valor == pytest.approx(1.14)
    assert fator_resistividade_solo(3.0, False, TAB.resistividade_solo)[0].valor == 1.0
    with pytest.raises(ErroEntrada):
        fator_resistividade_solo(4.0, True, TAB.resistividade_solo)


def test_profundidade_criterio_de_projeto():
    enterrado = dict(metodo_referencia=MetodoReferencia.D, linha_subterranea=True)
    desligado, av = fator_profundidade(circ(**enterrado, profundidade_m=1.5), CFG, TAB.profundidade)
    assert desligado.valor == 1.0 and av and av[0].nivel == Nivel.INFO
    ligado = ConfiguracaoProjeto(aplicar_correcao_profundidade=True)
    for prof, esperado in [(0.8, 0.99), (1.5, 0.92), (2.0, 0.87), (0.6, 1.0)]:
        f, _ = fator_profundidade(circ(**enterrado, profundidade_m=prof), ligado, TAB.profundidade)
        assert f.valor == pytest.approx(esperado)
        assert f.natureza == "criterio_de_projeto"
    with pytest.raises(ErroEntrada):
        fator_profundidade(circ(**enterrado, profundidade_m=2.5), ligado, TAB.profundidade)
    assert fator_profundidade(circ(), ligado, TAB.profundidade)[0].valor == 1.0


# ------------------------------------------------------------------- seleção e verificação

def test_paralelo_divide_a_corrente():
    alim = alimentador_11_1().model_copy(update={"condutores_paralelo": 2, "arranjo_simetrico_confirmado": True})
    r = dimensionar_ampacidade(alim, polos=3, tem_neutro=True, corrente_projeto_a=157.17, corrente_nominal_a=200,
                               config=CFG, tab=TAB)
    assert r.memoria["I_tabela_a"] == pytest.approx(200 / (2 * 0.837))
    assert r.valor == 35     # D-3 EPR: 35 mm² → 122 A ≥ 119,5 A
    assert r.memoria["I_z_a"] == pytest.approx(2 * 122 * 0.837)


def test_nenhuma_secao_atende():
    c = circ(polos=3, fases=["A", "B", "C"], tem_neutro=False, circuitos_agrupados=20)
    r = dimensionar_ampacidade(c, polos=3, tem_neutro=False, corrente_projeto_a=600, corrente_nominal_a=630,
                               config=CFG, tab=TAB)
    assert r.valor is None and not r.aprovado and r.erros


def test_capacidade_conducao_seção_sem_valor():
    carregados = condutores_carregados(1, True, 0, 10, T46)
    f = fatores_correcao(circ(), carregados, CFG, TAB)
    tabela = {"tabela": "teste", "valores": {"1.5": {"B1-2": None}}}
    with pytest.raises(ErroEntrada):
        capacidade_conducao(1.5, "B1-2", tabela, f)


def test_epr_usa_tabela_37():
    c = circ(isolacao=Isolacao.EPR_XLPE)
    r = dimensionar_ampacidade(c, polos=1, tem_neutro=True, corrente_projeto_a=20, corrente_nominal_a=25,
                               config=CFG, tab=TAB)
    assert r.memoria["tabela_ampacidade"] == "Tabelas 37 e 39"
    assert r.valor == 2.5    # B1-2 EPR 2,5 mm² → 31 A


# ------------------------------------------------------------------- seleção da proteção

def test_selecao_da_corrente_nominal():
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_NBR_NM_60898)
    assert max(serie) == 125
    r = selecionar_corrente_nominal(14.94, TipoDispositivo.DISJUNTOR_NBR_NM_60898, serie, fonte)
    assert r.valor == 16 and r.aprovado
    assert selecionar_corrente_nominal(16, TipoDispositivo.DISJUNTOR_NBR_NM_60898, serie, fonte).valor == 16
    acima = selecionar_corrente_nominal(130, TipoDispositivo.DISJUNTOR_NBR_NM_60898, serie, fonte)
    assert acima.valor is None and acima.erros


def test_selecao_caixa_moldada_e_fusivel():
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_IEC_60947_2)
    assert selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte).valor == 175
    serie_gg, fonte_gg = serie_protecao(TipoDispositivo.FUSIVEL_GG)
    assert selecionar_corrente_nominal(157.17, TipoDispositivo.FUSIVEL_GG, serie_gg, fonte_gg).valor == 160
    assert "60269" in fonte_gg


def test_corrente_imposta():
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_IEC_60947_2)
    ok = selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte,
                                     corrente_imposta_a=200)
    assert ok.valor == 200 and ok.aprovado and ok.memoria["origem"] == "imposta pelo usuário"
    pequena = selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte,
                                          corrente_imposta_a=150)
    assert not pequena.aprovado and pequena.erros
    fora = selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte,
                                       corrente_imposta_a=210)
    assert any(m.nivel == Nivel.AVISO for m in fora.avisos)


def test_regulagem_ir():
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_IEC_60947_2)
    r = selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte,
                                    corrente_imposta_a=250, corrente_regulagem_a=150)
    assert not r.aprovado and "I_r" in r.erros[0].texto
    r2 = selecionar_corrente_nominal(157.17, TipoDispositivo.DISJUNTOR_IEC_60947_2, serie, fonte,
                                     corrente_regulagem_a=180)
    assert r2.valor == 200 and r2.aprovado


def test_piso_por_tipo_desligado_por_padrao():
    assert piso_por_tipo([TipoCarga.ILUMINACAO], CFG) is None
    ligado = ConfiguracaoProjeto(aplicar_piso_disjuntor_por_tipo=True)
    assert piso_por_tipo([TipoCarga.ILUMINACAO, TipoCarga.TUG], ligado) == 20
    assert piso_por_tipo([TipoCarga.MOTOR], ligado) is None


def test_piso_gera_aviso_e_aumenta_a_secao():
    """Defeito 8.9: piso de 16 A na iluminação; aqui a seção acompanha I_n em vez de violar I_n ≤ I_z."""
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_NBR_NM_60898)
    ligado = ConfiguracaoProjeto(aplicar_piso_disjuntor_por_tipo=True)
    piso = piso_por_tipo([TipoCarga.ILUMINACAO], ligado)
    r = selecionar_corrente_nominal(3.8, TipoDispositivo.DISJUNTOR_NBR_NM_60898, serie, fonte, piso_a=piso,
                                    folga_piso_aviso_pct=ligado.folga_piso_disjuntor_aviso_pct)
    assert r.valor == 16 and r.memoria["I_n_sem_piso_a"] == 6
    assert any(m.nivel == Nivel.AVISO and "piso" in m.texto for m in r.avisos)
    c = circ(polos=3, fases=["A", "B", "C"], tem_neutro=True, circuitos_agrupados=1)
    amp = dimensionar_ampacidade(c, polos=3, tem_neutro=True, corrente_projeto_a=3.8, corrente_nominal_a=16,
                                 config=ligado, tab=TAB)
    assert amp.valor == 2.5 and amp.memoria["I_z_a"] >= 16   # 1,5 mm² B1-3 PVC = 15,5 A < 16 A


def test_sistema_nao_interfere_na_ampacidade():
    """A seção depende de I_n e da instalação, não do sistema; a I_b de 220/380 é menor e pode baixar I_n."""
    c = circ(polos=3, fases=["A", "B", "C"], tem_neutro=False, cargas=[carga(**TUG, qtd=100)])
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_NBR_NM_60898)
    secoes = {}
    for s in (SistemaTensao.V127_220, SistemaTensao.V220_380):
        _, corr = calcular_circuito(c, s, tolerancia_tensao_pct=5)
        i_n = selecionar_corrente_nominal(corr.valor, c.dispositivo, serie, fonte).valor
        secoes[s] = dimensionar_ampacidade(c, polos=3, tem_neutro=False, corrente_projeto_a=corr.valor,
                                           corrente_nominal_a=i_n, config=CFG, tab=TAB).valor
    assert secoes[SistemaTensao.V127_220] > secoes[SistemaTensao.V220_380]
