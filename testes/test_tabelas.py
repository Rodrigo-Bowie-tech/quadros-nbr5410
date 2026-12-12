"""Testes de carga e integridade das tabelas de `quadros/dados/` (Fase 1)."""

import math

import pytest

from quadros.io.tabelas import PASTA_PLANILHA, carregar, carregar_referencia, chave_secao, ler_json, listar_tabelas

AMPACIDADE = ["tabela_36_ampacidade_pvc", "tabela_37_ampacidade_epr_xlpe"]
CAMPOS_META = {"tabela", "titulo", "item_norma", "natureza", "fonte"}


# ----------------------------------------------------------------- metadados e carga

def test_todas_as_tabelas_carregam_e_tem_metadados():
    nomes = listar_tabelas()
    assert len(nomes) >= 26
    for nome in nomes:
        t = carregar(nome)
        faltando = CAMPOS_META - t.keys()
        assert not faltando, f"{nome}: faltam {faltando}"
        assert t["natureza"] in {"normativa", "catalogo", "criterio_de_projeto"}, nome


def test_as_onze_tabelas_da_secao_5_1_existem():
    esperadas = {"tabela_36_ampacidade_pvc", "tabela_37_ampacidade_epr_xlpe", "tabela_42_agrupamento",
                 "tabela_40_temperatura", "disjuntores", "tabela_48_neutro", "tabela_58_protecao",
                 "diametros_externos", "eletrodutos", "barramentos", "catalogo_equipamentos"}
    assert esperadas <= set(listar_tabelas())


def test_chave_secao():
    assert chave_secao(2.5) == "2.5"
    assert chave_secao(185.0) == "185"
    assert chave_secao("1 000") == "1000"
    assert chave_secao("0,75") == "0.75"


# ----------------------------------------------------------------- ampacidade

@pytest.mark.parametrize("nome", AMPACIDADE)
def test_ampacidade_estrutura(nome):
    t = carregar(nome)
    assert len(t["colunas"]) == 19
    assert len(t["secoes_mm2"]) == 24
    assert t["secoes_mm2"][0] == "0.5" and t["secoes_mm2"][-1] == "1000"
    for sec in t["secoes_mm2"]:
        assert set(t["valores"][sec]) == set(t["colunas"])


@pytest.mark.parametrize("nome", AMPACIDADE)
def test_ampacidade_cresce_com_a_secao(nome):
    """Uma coluna fora de ordem quebra qualquer busca (foi o que aconteceu na planilha)."""
    t = carregar(nome)
    for col in t["colunas"]:
        serie = [t["valores"][s][col] for s in t["secoes_mm2"]]
        assert all(b > a for a, b in zip(serie, serie[1:])), f"{nome} {col}: {serie}"


@pytest.mark.parametrize("nome", AMPACIDADE)
def test_ampacidade_igual_a_referencia_da_norma(nome):
    t = carregar(nome)
    pvc = t["isolacao"] == "PVC"
    ref = {**carregar_referencia("tabela_36" if pvc else "tabela_37")["valores"]}
    ref_efg = carregar_referencia("tabela_38" if pvc else "tabela_39")["valores"]
    for sec in t["secoes_mm2"]:
        assert t["valores"][sec] == {**ref[sec], **ref_efg[sec]}


@pytest.mark.parametrize("nome,sec,col,esperado", [
    ("tabela_37_ampacidade_epr_xlpe", "150", "D-3", 271),     # caso 11.1 do roteiro
    ("tabela_37_ampacidade_epr_xlpe", "185", "D-3", 304),
    ("tabela_37_ampacidade_epr_xlpe", "1000", "C-2", 1515),   # milhar com espaço no PDF
    ("tabela_37_ampacidade_epr_xlpe", "800", "B1-3", 1020),
    ("tabela_37_ampacidade_epr_xlpe", "400", "G-3HOR", 1085),
    ("tabela_36_ampacidade_pvc", "1.5", "B1-3", 15.5),        # roteiro 8.9
    ("tabela_36_ampacidade_pvc", "35", "B2-2", 111),          # planilha: 11
    ("tabela_36_ampacidade_pvc", "70", "D-2", 183),           # planilha: 193
    ("tabela_36_ampacidade_pvc", "630", "B1-2", 758),         # planilha: 458
    ("tabela_36_ampacidade_pvc", "1000", "F-3JUST", 1296),
])
def test_ampacidade_valores_pontuais(nome, sec, col, esperado):
    assert carregar(nome)["valores"][sec][col] == esperado


def test_correcoes_da_tabela_36_registradas():
    corr = carregar("tabela_36_ampacidade_pvc")["correcoes"]
    assert {(c["celula"], c["planilha"], c["norma"]) for c in corr} == {
        ("H14", 11, 111), ("L16", 193, 183), ("F25", 458, 758)}
    assert carregar("tabela_37_ampacidade_epr_xlpe")["correcoes"] == []


@pytest.mark.parametrize("nome", AMPACIDADE)
def test_correcoes_explicam_toda_diferenca_com_a_planilha(nome):
    """Rastreabilidade: tabela canônica = planilha + correções registradas, nada além."""
    bruto = ler_json(PASTA_PLANILHA / f"{nome}.json")
    t = carregar(nome)
    corrigidas = {(c["secao_mm2"], c["coluna"]) for c in t["correcoes"]}
    for sec, linha in bruto["valores"].items():
        for col, v in linha.items():
            if (sec, col) in corrigidas:
                assert v != t["valores"][sec][col]
            else:
                assert v == t["valores"][sec][col], (sec, col)


# ----------------------------------------------------------------- fatores de correção

def test_tabela_40_reproduz_roteiro_5_4():
    v = carregar("tabela_40_temperatura")["valores"]
    assert v["nao_subterranea"]["30"] == {"PVC": 1.0, "EPR/XLPE": 1.0}
    assert v["subterranea"]["20"] == {"PVC": 1.0, "EPR/XLPE": 1.0}
    assert v["subterranea"]["30"] == {"PVC": 0.89, "EPR/XLPE": 0.93}   # caso 11.1: FCT = 0,93
    assert v["nao_subterranea"]["45"] == {"PVC": 0.79, "EPR/XLPE": 0.87}
    assert v["nao_subterranea"]["80"] == {"PVC": None, "EPR/XLPE": 0.41}
    assert v["subterranea"]["80"] == {"PVC": None, "EPR/XLPE": 0.38}
    for bloco in v.values():
        temps = [float(t) for t in bloco]
        assert temps == sorted(temps) and temps[0] == 10 and temps[-1] == 80
        for iso in ("PVC", "EPR/XLPE"):
            serie = [p[iso] for p in bloco.values() if p[iso] is not None]
            assert all(b < a for a, b in zip(serie, serie[1:])), "fator deve cair com a temperatura"


def test_tabela_42_reproduz_roteiro_5_3():
    v = carregar("tabela_42_agrupamento")["valores"]
    assert v["1"]["fatores"] == [1.00, 0.80, 0.70, 0.65, 0.60, 0.57, 0.54, 0.52, 0.50, 0.45, 0.41, 0.38]
    assert v["3"]["fatores"][0] == 0.95
    assert v["5"]["fatores"][-1] == 0.78
    for linha in v.values():
        f = linha["fatores"]
        assert len(f) == 12 and all(b <= a for a, b in zip(f, f[1:]))


def test_tabela_42_extrapolacoes_marcadas():
    t = carregar("tabela_42_agrupamento")
    assert len(t["extrapolacoes"]) == 12  # refs 2 a 5 × 3 faixas acima de "9 a 11"
    assert {e["referencia"] for e in t["extrapolacoes"]} == {"2", "3", "4", "5"}


def test_tabela_45_reproduz_roteiro_5_5():
    t = carregar("tabela_45_agrupamento_dutos_enterrados")
    u = t["unipolares_um_condutor_por_duto"]
    assert t["espacamentos_m"] == ["nulo", "0.25", "0.5", "1.0"]
    assert u["2"] == [0.80, 0.90, 0.90, 0.95]   # caso 11.1: FCA = 0,90
    assert u["6"] == [0.60, 0.70, 0.80, 0.90]
    assert t["multipolares_um_cabo_por_duto"]["2"] == [0.85, 0.90, 0.95, 0.95]


def test_tabela_41_referencia_unitaria():
    assert carregar("tabela_41_resistividade_solo")["valores"]["2.5"] == 1.0


# ----------------------------------------------------------------- neutro e PE

def test_tabela_48_neutro():
    t = carregar("tabela_48_neutro")
    assert t["igual_a_fase_ate_mm2"] == 25
    assert t["reducao_permitida"] == {"35": 25, "50": 25, "70": 35, "95": 50, "120": 70, "150": 70,
                                      "185": 95, "240": 120, "300": 150, "400": 185}
    assert set(t["extensao_planilha_nao_normativa"]) == {"500", "630", "800", "1000"}


def test_tabela_58_protecao():
    pe = carregar("tabela_58_protecao")["pe_por_fase_mm2"]
    assert pe["16"] == 16 and pe["25"] == 16 and pe["35"] == 16
    assert pe["50"] == 25 and pe["95"] == 50 and pe["185"] == 95   # caso 11.1: PE 95
    assert pe["120"] == 70   # empate 50/70 → maior
    assert pe["150"] == 70 and pe["400"] == 185
    assert carregar("tabela_58_protecao")["correcoes"] == []


# ----------------------------------------------------------------- resistência e curto

def test_resistencia_classe_2():
    t = carregar("resistencia_reatancia")
    r = t["r_cc_20_ohm_km"]
    secoes = [float(s) for s in r]
    assert secoes == sorted(secoes)
    assert all(b < a for a, b in zip(r.values(), list(r.values())[1:]))
    assert r["185"] == 0.0991 and r["95"] == 0.193 and r["150"] == 0.124
    # Anexo A.3.1: o valor real supera ρ/s (encordoamento). Na IEC 60228 classe 2 o excesso vai de
    # 3% (630 mm²) a 12% (50 mm²) — o "5 a 8%" do anexo vale para a faixa de 120 a 240 mm².
    rho = t["resistividade_cobre_20c_ohm_mm2_m"]
    for s, valor in r.items():
        if float(s) >= 10:
            razao = valor / (rho / float(s) * 1000)
            assert 1.0 < razao < 1.13, (s, razao)
    # A.3.2 / A.10: 185 mm² a 90 °C → 0,1264 Ω/km
    alfa = t["alfa_cobre_20c"]
    assert math.isclose(r["185"] * (1 + alfa * (90 - 20)), 0.1264, abs_tol=5e-5)


def test_resistencia_cobre_todas_as_secoes_comerciais():
    r = carregar("resistencia_reatancia")["r_cc_20_ohm_km"]
    for s in carregar("secoes_comerciais")["secoes"]:
        assert chave_secao(s) in r


def test_reatancia_trifolio_por_dmg():
    """A.4.2: 185 mm² em trifólio, Ø 23,5 mm, r = 8,1 mm → X_L ≈ 0,10 Ω/km (dados do JSON)."""
    ind = carregar("resistencia_reatancia")["indutancia"]
    f = carregar("resistencia_reatancia")["frequencia_hz"]
    L = ind["interna_mh_km"] + ind["coeficiente_log_mh_km"] * math.log(23.5 / 8.1)
    assert math.isclose(2 * math.pi * f * L * 1e-3, 0.099, abs_tol=1e-3)


def _k(dados, material, theta_i, theta_f):
    c = dados["constantes_material"][material]
    return c["K"] * math.sqrt(math.log((theta_f + c["beta_c"]) / (theta_i + c["beta_c"])))


def test_k_da_norma_reproduzido_por_K_e_beta():
    """A.7.2: a equação com K e β deve reproduzir os k tabelados (±1)."""
    d = carregar("curto_circuito")
    t = d["temperaturas_c"]
    fase = d["k_tabelado"]["tabela_30_fase"]["cobre"]
    for iso in ("PVC_ate_300", "PVC_acima_300", "EPR/XLPE"):
        k = _k(d, "cobre", t[iso]["inicial_fase"], t[iso]["final"])
        assert abs(k - fase[iso]) <= 1, (iso, k)
    pe = d["k_tabelado"]["tabela_53_pe_isolado_nao_enfeixado"]["cobre"]
    for iso in ("PVC_ate_300", "PVC_acima_300", "EPR/XLPE"):
        k = _k(d, "cobre", t["pe_isolado_nao_enfeixado_inicial"], t[iso]["final"])
        assert abs(k - pe[iso]) <= 1, (iso, k)       # inclui o 176 do Anexo A
    k_nu = _k(d, "cobre", t["pe_nu_em_contato_com_cobertura_inicial"], t["pe_nu_cobertura_pvc_final"])
    assert abs(k_nu - d["k_tabelado"]["tabela_54_pe_nu_em_contato_com_cobertura"]["cobre"]["PVC"]) <= 1


def test_temperaturas_tabela_35_coerentes_com_curto():
    t35 = carregar("tabela_35_temperaturas")["valores"]
    cc = carregar("curto_circuito")["temperaturas_c"]
    assert t35["XLPE"]["curto_circuito"] == cc["EPR/XLPE"]["final"]
    assert t35["PVC_ate_300"]["servico_continuo"] == cc["PVC_ate_300"]["inicial_fase"]


# ----------------------------------------------------------------- catálogos

def test_disjuntores_serie_ordenada_e_tipada():
    s = carregar("disjuntores")["serie"]
    nominais = [d["nominal_a"] for d in s]
    assert nominais == sorted(set(nominais))
    assert len(nominais) == 29 and nominais[0] == 6 and nominais[-1] == 2000
    assert 200 in nominais   # caso A.11
    tipos = carregar("dispositivos_protecao")["dispositivos"]
    assert {d["tipo"] for d in s} <= set(tipos)


def test_dispositivos_i2():
    d = carregar("dispositivos_protecao")["dispositivos"]
    assert d["disjuntor_nbr_nm_60898"]["i2_sobre_in"] == 1.45
    assert d["disjuntor_iec_60947_2"]["i2_sobre_in"] == 1.30
    assert d["fusivel_gg"]["i2_sobre_in_por_faixa"][-1]["i2_sobre_in"] == 1.6


def test_diametros_externos():
    itens = carregar("diametros_externos")["itens"]
    assert len(itens) == 18
    diam = [v["diametro_externo_mm"] for v in itens.values()]
    assert all(b > a for a, b in zip(diam, diam[1:]))
    assert itens["185"]["diametro_externo_mm"] == 23.4   # roteiro usa 23,5: ver relatório


def test_eletrodutos_sem_zeros():
    t = carregar("eletrodutos")
    for sec, por_qtd in t["tamanho_nominal_por_secao"].items():
        assert 0 not in por_qtd.values()
        valores = [v for v in por_qtd.values() if v is not None]
        assert valores == sorted(valores), f"{sec}: mais cabos não pode exigir eletroduto menor"
    assert t["diametro_interno_mm"] is None   # pendência declarada


def test_catalogo_equipamentos_coerente():
    itens = carregar("catalogo_equipamentos")["itens"]
    assert len(itens) == 43
    for it in itens:
        assert math.isclose(it["potencia_va"], it["potencia_w"] / (it["fator_potencia"] * it["rendimento"]),
                            rel_tol=1e-6)
        assert it["polos"] in (1, 2, 3)
    fluor = [it for it in itens if "FLUORESCENTE" in it["descricao"]]
    assert fluor and all(it["fator_potencia"] == 0.52 and not it["fp_presumido"] for it in fluor)


def test_barramentos_suspeitos_listados():
    t = carregar("barramentos")
    assert len(t["itens"]) == 44
    assert {s["linha"] for s in t["suspeitos"]} >= {14, 38}


def test_momento_eletrico_confere_com_A_5_7():
    v = carregar("momento_eletrico_planilha")["valores_w_m"]
    assert v["1.5"]["127V@1%"] == 7016


# ----------------------------------------------------------------- limites e regras

def test_queda_tensao_limites():
    q = carregar("queda_tensao_limites")
    assert {k: v["limite"] for k, v in q["limite_total_por_origem"].items()} == {"A": 7, "B": 7, "C": 5, "D": 7}
    assert q["limite_circuito_terminal"] == 4
    s = q["suplementacao_linhas_longas"]
    assert s["acrescimo_pct_por_metro"] == 0.005 and s["acrescimo_maximo_pct"] == 0.5


def test_eletroduto_regras():
    r = carregar("eletroduto_regras")
    assert r["taxa_ocupacao_maxima_pct"] == {"1": 53, "2": 31, "3_ou_mais": 40}
    assert r["trecho_continuo_max_m"] == {"interno": 15, "externo": 30}


def test_tabela_25():
    linhas = carregar("tabela_25_tempos_seccionamento")["valores"]
    por_uo = {u: l for l in linhas for u in l["uo_v"]}
    assert por_uo[127]["situacao_1"] == 0.8
    assert por_uo[220]["situacao_1"] == 0.4


def test_secao_minima_tabela_47():
    t = carregar("tabela_47_secao_minima")["instalacoes_fixas_condutores_isolados"]
    assert t["iluminacao"]["cobre"] == 1.5 and t["forca"]["cobre"] == 2.5


def test_secoes_comerciais_cobertas_pelas_tabelas():
    secoes = carregar("secoes_comerciais")["secoes"]
    for nome in AMPACIDADE:
        assert all(chave_secao(s) in carregar(nome)["valores"] for s in secoes)
    assert all(chave_secao(s) in carregar("tabela_58_protecao")["pe_por_fase_mm2"] for s in secoes)
