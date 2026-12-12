"""Fase 6 — neutro (Tabela 48), PE (Tabela 58), eletroduto (6.2.11.1.6/7); caso 11.5 e defeito 8.3."""

import pytest

from quadros.io.tabelas import secoes_comerciais, serie_protecao, tabelas_ampacidade, tabelas_criterios
from quadros.modelos import (ArranjoCabos, Circuito, ConfiguracaoProjeto, MetodoReferencia, TipoDispositivo)
from quadros.nucleo.ampacidade import dimensionar_ampacidade
from quadros.nucleo.eletroduto import (cabos_do_circuito, diametro_cabo, ocupacao, raio_curvatura, taxa_maxima,
                                       trecho_e_curvas)
from quadros.nucleo.neutro_pe import secao_neutro, secao_pe
from quadros.nucleo.potencia import calcular_circuito
from quadros.nucleo.protecao import selecionar_corrente_nominal
from quadros.nucleo.resultado import Nivel
from testes.cenarios import TUG, alimentador_11_1, carga, quadro_40_circuitos

T = tabelas_criterios()
SECOES = secoes_comerciais()
CFG = ConfiguracaoProjeto()


def circ(**kw):
    base = dict(numero=1, descricao="x", polos=3, fases=["A", "B", "C"], tem_neutro=True, cargas=[carga(**TUG)],
                comprimento_m=20, metodo_referencia=MetodoReferencia.B1)
    base.update(kw)
    return Circuito(**base)


def neutro(linha, fase, polos=3, tem_neutro=True, **kw):
    return secao_neutro(linha, secao_fase=fase, polos=polos, tem_neutro=tem_neutro, t48=T["t48"], t46=T["t46"], **kw)


def textos(r, nivel):
    return [m.texto for m in r.avisos if m.nivel == nivel]


# =================================================================== neutro

def test_neutro_caso_11_1():
    r = neutro(alimentador_11_1(), 185)
    assert r.valor == 95 and r.tabela == "Tabela 48"
    assert any("premissas declaradas" in t for t in textos(r, Nivel.INFO))


@pytest.mark.parametrize("fase,esperado", [(16, 16), (25, 25), (35, 25), (120, 70), (400, 185), (500, 500)])
def test_neutro_trifasico_tabela_48(fase, esperado):
    assert neutro(circ(), fase).valor == esperado


def test_neutro_monofasico_e_bifasico_igual_a_fase():
    assert neutro(circ(polos=1, fases=["A"]), 50, polos=1).valor == 50
    assert neutro(circ(polos=2, fases=["A", "B"]), 50, polos=2).valor == 50
    alto = neutro(circ(polos=2, fases=["A", "B"], tdh_terceira_harmonica_pct=40), 50, polos=2)
    assert alto.valor == 50 and textos(alto, Nivel.AVISO)


def test_neutro_com_harmonicas_nao_reduz():
    assert neutro(circ(tdh_terceira_harmonica_pct=20), 120).valor == 120
    r = neutro(circ(tdh_terceira_harmonica_pct=40), 120)
    assert r.valor == 120 and "I_N" in r.memoria["regra"]


def test_neutro_sem_permissao_de_reducao_e_sem_neutro():
    assert neutro(circ(permitir_neutro_reduzido=False), 120).valor == 120
    r = neutro(circ(tem_neutro=False), 120, tem_neutro=False)
    assert r.valor is None and r.aprovado


def test_neutro_imposto():
    erro = neutro(circ(tdh_terceira_harmonica_pct=20), 120, secao_imposta_mm2=70)
    assert not erro.aprovado and "TDH" in erro.erros[0].texto            # roteiro 9: ERRO neutro reduzido com TDH > 15%
    pequeno = neutro(circ(), 120, secao_imposta_mm2=50)
    assert not pequeno.aprovado and pequeno.valor == 50
    ok = neutro(circ(), 120, secao_imposta_mm2=95)
    assert ok.aprovado and ok.valor == 95


# =================================================================== PE

@pytest.mark.parametrize("fase,esperado", [(2.5, 2.5), (16, 16), (25, 16), (35, 16), (50, 25), (120, 70), (185, 95)])
def test_pe_tabela_58(fase, esperado):
    assert secao_pe(circ(), secao_fase=fase, t58=T["t58"], secoes=SECOES).valor == esperado


def test_pe_empate_e_curto():
    r = secao_pe(circ(), secao_fase=120, t58=T["t58"], secoes=SECOES)
    assert any("equidistante" in t for t in textos(r, Nivel.INFO))
    curto = secao_pe(circ(), secao_fase=185, t58=T["t58"], secoes=SECOES, secao_minima_curto_mm2=110)
    assert curto.valor == 120 and curto.memoria["criterio_dominante"].startswith("equação")
    assert textos(curto, Nivel.AVISO)
    folgado = secao_pe(circ(), secao_fase=185, t58=T["t58"], secoes=SECOES, secao_minima_curto_mm2=31.3)
    assert folgado.valor == 95 and not textos(folgado, Nivel.AVISO)
    impossivel = secao_pe(circ(), secao_fase=185, t58=T["t58"], secoes=SECOES, secao_minima_curto_mm2=700)
    assert not impossivel.aprovado


def test_pe_fora_do_conduto():
    sem_info = secao_pe(circ(pe_enfeixado=False), secao_fase=1.5, t58=T["t58"], secoes=SECOES)
    assert sem_info.valor == 4 and textos(sem_info, Nivel.INFO)
    protegido = secao_pe(circ(pe_enfeixado=False, pe_protecao_mecanica=True), secao_fase=1.5, t58=T["t58"],
                         secoes=SECOES)
    assert protegido.valor == 2.5
    sem = secao_pe(circ(pe_enfeixado=False, pe_protecao_mecanica=False), secao_fase=1.5, t58=T["t58"], secoes=SECOES)
    assert sem.valor == 4


# =================================================================== defeito 8.3

def test_defeito_8_3_cada_circuito_tem_neutro_e_pe_proprios():
    q = quadro_40_circuitos()
    tab = tabelas_ampacidade()
    serie, fonte = serie_protecao(TipoDispositivo.DISJUNTOR_NBR_NM_60898)
    resultado = {}
    for c in q.circuitos:
        _, corr = calcular_circuito(c, q.sistema_tensao, tolerancia_tensao_pct=5)
        i_n = selecionar_corrente_nominal(corr.valor, c.dispositivo, serie, fonte).valor
        fase = dimensionar_ampacidade(c, polos=c.polos, tem_neutro=c.tem_neutro, corrente_projeto_a=corr.valor,
                                      corrente_nominal_a=i_n, config=CFG, tab=tab).valor
        n = neutro(c, fase, polos=c.polos, tem_neutro=c.tem_neutro).valor
        pe = secao_pe(c, secao_fase=fase, t58=T["t58"], secoes=SECOES).valor
        resultado[c.numero] = (fase, n, pe)
    fase40, n40, pe40 = resultado[40]
    assert n40 == fase40 and pe40 == fase40                         # monofásico ≤ 16 mm²
    assert resultado[38][1] is None                                 # motor 3F sem neutro
    assert len({r[0] for r in resultado.values()}) > 1              # há seções diferentes no quadro…
    for numero, (fase, n, pe) in resultado.items():                 # …e cada neutro/PE segue a sua fase
        assert pe == float(T["t58"]["pe_por_fase_mm2"][format(fase, "g")]), numero
        if n is not None:
            assert n == fase, numero


# =================================================================== eletroduto — caso 11.5

DIAMETROS_ROTEIRO = {"185": 23.5, "95": 17.5}


def _cabos_11_5(diametros=None):
    alim = alimentador_11_1().model_copy(update={"diametro_externo_cabos_mm": diametros})
    return cabos_do_circuito(alim, polos=3, secao_fase=185, secao_neutro=95, secao_pe=95, catalogo=T["diametros"])


def test_caso_11_5_sensivel_ao_diametro_interno_real():
    cabos, faltando = _cabos_11_5(DIAMETROS_ROTEIRO)
    assert not faltando and sum(c["quantidade"] for c in cabos) == 5
    r750 = ocupacao(cabos, 75.0, regras=T["eletroduto"], config=CFG)
    assert r750.memoria["area_cabos_mm2"] == pytest.approx(1782.3, abs=0.1)
    assert r750.memoria["area_interna_mm2"] == pytest.approx(4417.9, abs=0.1)
    assert r750.valor == pytest.approx(40.34, abs=0.01)
    assert not r750.aprovado and r750.erros
    r754 = ocupacao(cabos, 75.4, regras=T["eletroduto"], config=CFG)
    assert r754.valor == pytest.approx(39.91, abs=0.02) and r754.aprovado


def test_caso_11_5_com_o_catalogo_da_planilha():
    """Divergência 1: com Ø 23,4 / 17,0 mm da planilha o mesmo eletroduto passa (39,5%)."""
    cabos, faltando = _cabos_11_5()
    assert not faltando and cabos[0]["diametro_mm"] == 23.4
    r = ocupacao(cabos, 75.0, regras=T["eletroduto"], config=CFG)
    assert r.valor == pytest.approx(39.48, abs=0.01) and r.aprovado


def test_ocupacao_sem_dados_nao_verificada():
    cabos, _ = _cabos_11_5()
    sem_diametro_interno = ocupacao(cabos, None, regras=T["eletroduto"], config=CFG)
    assert not sem_diametro_interno.verificado and "diâmetro interno" in sem_diametro_interno.avisos[0].texto
    pvc = circ()                                                    # PVC 450/750: sem catálogo de diâmetros
    cabos, faltando = cabos_do_circuito(pvc, polos=3, secao_fase=2.5, secao_neutro=2.5, secao_pe=2.5,
                                        catalogo=T["diametros"])
    assert faltando
    r = ocupacao(cabos, 20.0, regras=T["eletroduto"], config=CFG, faltando=faltando)
    assert not r.verificado
    multipolar = alimentador_11_1().model_copy(update={"arranjo": ArranjoCabos.MULTIPOLAR})
    assert diametro_cabo(multipolar, 185, T["diametros"])[0] is None


def test_taxa_de_projeto_e_taxas_normativas():
    assert [taxa_maxima(n, T["eletroduto"]) for n in (1, 2, 3, 7)] == [53, 31, 40, 40]
    cabos, _ = _cabos_11_5()
    r = ocupacao(cabos, 75.0, regras=T["eletroduto"], config=ConfiguracaoProjeto(taxa_ocupacao_projeto_pct=20))
    assert r.aprovado and any("critério de projeto" in t for t in textos(r, Nivel.AVISO))


def test_pe_nao_enfeixado_fica_fora_do_eletroduto():
    alim = alimentador_11_1().model_copy(update={"pe_enfeixado": False})
    cabos, _ = cabos_do_circuito(alim, polos=3, secao_fase=185, secao_neutro=95, secao_pe=95, catalogo=T["diametros"])
    assert sum(c["quantidade"] for c in cabos) == 4


def test_paralelo_multiplica_condutores():
    alim = alimentador_11_1().model_copy(update={"condutores_paralelo": 2, "arranjo_simetrico_confirmado": True})
    cabos, _ = cabos_do_circuito(alim, polos=3, secao_fase=95, secao_neutro=50, secao_pe=50, catalogo=T["diametros"])
    assert sum(c["quantidade"] for c in cabos) == 10


# =================================================================== trechos, curvas e raio

def test_trechos_e_curvas():
    def verif(**kw):
        return trecho_e_curvas(circ(**kw), T["eletroduto"])
    assert not verif().verificado
    assert verif(eletroduto_trecho_max_m=15, eletroduto_curvas_90=0).aprovado
    r = verif(eletroduto_trecho_max_m=12, eletroduto_curvas_90=2)
    assert not r.aprovado and r.valor == 9 and "1 tamanho" in r.erros[0].sugestao
    assert verif(eletroduto_trecho_max_m=24, eletroduto_curvas_90=2, eletroduto_area_externa=True).aprovado
    quatro = verif(eletroduto_trecho_max_m=2, eletroduto_curvas_90=4)
    assert not quatro.aprovado and "4 curvas" in quatro.erros[0].texto
    longe = verif(eletroduto_trecho_max_m=28, eletroduto_curvas_90=0)
    assert "3 tamanho(s)" in longe.erros[0].sugestao


def test_raio_de_curvatura():
    cabos, _ = _cabos_11_5()
    alim = alimentador_11_1()
    sem = raio_curvatura(alim, cabos, T["eletroduto"])
    assert sem.valor == pytest.approx(12 * 23.4) and not sem.verificado
    assert "raio de curvatura não informado" in sem.avisos[0].texto
    pequeno = raio_curvatura(alim.model_copy(update={"raio_curvatura_disponivel_mm": 200}), cabos, T["eletroduto"])
    assert textos(pequeno, Nivel.AVISO) and pequeno.aprovado
    ok = raio_curvatura(alim.model_copy(update={"raio_curvatura_disponivel_mm": 300}), cabos, T["eletroduto"])
    assert ok.verificado and not ok.avisos
    nada = raio_curvatura(circ(), [{"diametro_mm": None}], T["eletroduto"])
    assert not nada.verificado
