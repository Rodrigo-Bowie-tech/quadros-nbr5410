"""Memória de cálculo de uma linha (roteiro 10.2), como blocos independentes do formato de saída.

Cada bloco traz fórmula, valores substituídos, resultado, item da norma e tabela, e o veredito.
Os números são formatados aqui (pt-BR) e só aqui: o núcleo guarda tudo sem arredondar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quadros.nucleo.dimensionamento import ResultadoLinha
from quadros.nucleo.resultado import Nivel, ResultadoCriterio
from quadros.relatorio.comum import NAO_VERIFICADO, criterio, nome_criterio, num, secao, veredito


@dataclass
class Bloco:
    titulo: str
    item_norma: str
    tabela: str | None
    formula: str
    valores: list[str]
    resultado: str
    veredito: str
    mensagens: list[str] = field(default_factory=list)


def _msgs(r: ResultadoCriterio | None) -> list[str]:
    return [str(m) for m in r.avisos] if r else []


def _bloco(titulo: str, r: ResultadoCriterio | None, formula: str, valores: list[str], resultado: str) -> Bloco:
    if r is not None and not r.verificado and veredito(r) == NAO_VERIFICADO:
        resultado = "não verificado — " + "; ".join(m.texto for m in r.avisos if m.nivel == Nivel.INFO)[:400]
    return Bloco(titulo, r.item_norma if r else "—", r.tabela if r else None, formula, valores, resultado,
                 veredito(r), _msgs(r))


def _protecao(res: ResultadoLinha) -> Bloco:
    r = res.protecao
    m = r.memoria
    valores = [f"I_b = {num(m['I_b_a'])} A", f"série: {m['fonte_serie']}",
               f"I_n = {num(r.valor, 0)} A ({m.get('origem', '—')})"]
    if m.get("piso_a"):
        valores.append(f"piso por tipo de carga (critério de projeto): {num(m['piso_a'], 0)} A")
    return _bloco("Corrente nominal da proteção", r, "I_b ≤ I_n (menor valor da série)", valores,
                  f"I_n = {num(r.valor, 0)} A" if r.valor else "nenhum valor da série atende")


def _secao_minima(res: ResultadoLinha) -> Bloco:
    r = res.criterios["secao_minima"]
    m = r.memoria
    return _bloco("1. Seção mínima", r, "S ≥ S_mín (Tabela 47)",
                  [f"classificação do circuito: {m['classificacao']}", f"S_mín = {secao(m['secao_minima_mm2'])} mm²",
                   f"S adotada = {secao(m.get('secao_adotada_mm2'))} mm²"],
                  f"exige {secao(r.valor)} mm²")


def _fatores(m: dict[str, Any]) -> list[str]:
    f = m["fatores"]
    linhas = [f"{nome} = {num(f[nome]['valor'], 3)} ({f[nome]['tabela']}: {f[nome]['detalhe']})"
              for nome in ("FCT", "FCA", "FCN", "FCR", "FCP")]
    return linhas + [f"produto dos fatores = {num(f['produto'], 4)}"]


def _ampacidade(res: ResultadoLinha) -> Bloco:
    sel, ver = res.criterios["dimensionamento_ampacidade"], res.criterios["capacidade_de_conducao"]
    m, v = sel.memoria, ver.memoria
    valores = [f"{m['condutores_carregados']} condutores carregados ({m['esquema_tabela_46']}), coluna {m['coluna']}",
               *_fatores(m),
               f"I_ref = {num(m['corrente_referencia_a'])} A ({m['origem_corrente_referencia']})",
               f"I_tabela = {num(m['corrente_referencia_a'])} / ({m['condutores_paralelo']} × "
               f"{num(m['fatores']['produto'], 4)}) = {num(m['I_tabela_a'])} A",
               f"seção pelo critério: {secao(sel.valor)} mm² (I_z,tab = {num(m['I_z_tab_a'], 0)} A ≥ I_tabela)",
               f"na seção adotada {secao(v['secao_mm2'])} mm²: I_z = {num(v['I_z_tab_a'], 0)} × "
               f"{num(v['fatores']['produto'], 4)} × {v['condutores_paralelo']} = {num(v['I_z_a'])} A"]
    return _bloco("2. Capacidade de condução de corrente", ver, m["formula"], valores,
                  f"exige {secao(sel.valor)} mm²; I_z = {num(v['I_z_a'])} A na seção adotada")


def _queda(res: ResultadoLinha) -> Bloco:
    sel, ver, acum = (res.criterios["dimensionamento_queda"], res.criterios["queda_de_tensao"],
                      res.criterios["queda_acumulada"])
    v, lim, a = ver.memoria, ver.memoria["limite"], acum.memoria
    valores = [f"R_cc,20 = {num(v['R_cc_20_ohm_km'], 4)} Ω/km ; θ = {num(v['theta_c'], 0)} °C → "
               f"R_cc,θ = {num(v['R_cc_theta_ohm_km'], 4)} Ω/km ; y_s = {num(v['y_s'], 4)} → "
               f"R_ca = {num(v['R_ca_ohm_km'], 4)} Ω/km",
               f"X_L = {num(v['X_L_ohm_km'], 4)} Ω/km ({v['origem_X_L']})",
               f"k = {num(v['k'], 3)} ; V = {num(v['V_ref'], 0)} V ; I = {num(v['I_a'])} A ; L = {num(v['L_km'], 3)} km ; "
               f"cos φ = {num(v['cos_phi'], 3)} ; sen φ = {num(v['sen_phi'], 3)}",
               f"ΔV = {num(v['k'], 3)} × {num(v['I_a'])} × {num(v['L_km'], 3)} × ({num(v['R_equivalente_ohm_km'], 4)} × "
               f"{num(v['cos_phi'], 3)} + {num(v['X_equivalente_ohm_km'], 4)} × {num(v['sen_phi'], 3)}) = "
               f"{num(v['dV_v'], 2)} V = {num(v['dV_pct'], 3)} %",
               f"limite que vale: {num(lim['valor_pct'], 2)} % ({lim['origem']}; projeto {num(lim['projeto_pct'], 2)} %, "
               f"normativo {num(lim['normativo_pct'], 2)} %)",
               f"seção pelo critério: {secao(sel.valor)} mm²"
               + (f" ; fórmula simplificada das planilhas: {secao(sel.memoria.get('secao_simplificada_comercial_mm2'))} mm²"
                  if sel.memoria.get("secao_simplificada_comercial_mm2") else ""),
               f"acumulada: {num(a['queda_montante_pct'], 2)} % a montante + {num(a['queda_trecho_pct'], 2)} % = "
               f"{num(a['queda_total_pct'], 2)} % ≤ {num(a['limite_total_pct'], 2)} %"
               + (f" ; trecho terminal ≤ {num(a['limite_terminal_pct'], 0)} %" if a.get("limite_terminal_pct") else "")]
    gravidade = {"OK": 0, NAO_VERIFICADO: 1, "AVISO": 2, "ERRO": 3}
    pior = max((ver, acum), key=lambda r: gravidade[veredito(r)])
    b = _bloco("3. Queda de tensão", pior, v["formula"], valores,
               f"ΔV = {num(v['dV_pct'], 3)} % no trecho ; {num(a['queda_total_pct'], 2)} % acumulada")
    b.mensagens = _msgs(sel) + [m for m in _msgs(ver) + _msgs(acum) if m not in _msgs(sel)]
    return b


def _curto(res: ResultadoLinha) -> list[Bloco]:
    blocos = []
    for chave, titulo in (("curto_circuito_fase", "4. Curto-circuito — fase"),
                          ("curto_circuito_pe", "4b. Curto-circuito — condutor de proteção")):
        r = res.criterios[chave]
        m = r.memoria
        if r.verificado:
            c = m["correntes"]
            valores = [f"fonte: {c['fonte']}",
                       f"I_cc3 início = {num(c['Icc3_inicio_a'], 0)} A ; I_cc mínima no fim = {num(c['Icc_min_a'], 0)} A "
                       f"({c['Icc_min_tipo']})",
                       f"k = {num(m['k'], 1)} (θ_i = {num(m['theta_i_c'], 0)} °C → θ_f = {num(m['theta_f_c'], 0)} °C)",
                       f"disparo: {m['disparo']}", f"{m['motivo']}",
                       f"S_mín = {num(m['S_min_mm2'], 2)} mm² → comercial {secao(m['S_min_comercial_mm2'])} mm² ; "
                       f"adotada {secao(m['secao_mm2'])} mm²"]
            resultado = f"exige {num(r.valor, 2)} mm²"
        else:
            valores, resultado = [], ""
        blocos.append(_bloco(titulo, r, "S ≥ I √t / k ; k = K √ln[(θ_f + β)/(θ_i + β)]", valores, resultado))
    return blocos


def _sobrecarga(res: ResultadoLinha) -> Bloco:
    r = res.criterios["sobrecarga"]
    m = r.memoria
    return _bloco("5. Sobrecarga", r, m["formula"],
                  [f"I_b = {num(m['I_b_a'])} A ≤ I_n = {num(m['I_n_a'], 0)} A ≤ I_z = {num(m['I_z_a'])} A",
                   f"I_2 = {num(m['fator_I2'], 2)} × {num(m['I_n_a'], 0)} = {num(m['I_2_a'], 1)} A ≤ 1,45 × I_z = "
                   f"{num(m['limite_I2_a'], 1)} A ({m['fonte_I2']})"],
                  f"I_2 = {num(r.valor, 1)} A")


def _choque(res: ResultadoLinha) -> Bloco:
    r = res.criterios["protecao_choque"]
    m = r.memoria
    valores = []
    if "I_falta_a" in m:
        if m.get("Z_s_ohm") is None:          # método convencional: impedância da fonte desconhecida
            frac = m.get("fracao_convencional", 0.8)
            valores = [f"método: {m['metodo']}",
                       f"R_cabo = L × (R_fase + R_PE) = {num(m['R_cabo_ohm'], 4)} Ω",
                       f"I_falta ≈ {num(frac, 2)} × U_o / R_cabo = {num(frac, 2)} × {num(m['U_o_v'], 0)} / "
                       f"{num(m['R_cabo_ohm'], 4)} = {num(m['I_falta_a'], 0)} A"]
        else:
            valores = [f"método: {m['metodo']}",
                       f"R_laço = {num(m['R_laco_ohm'], 4)} Ω ; X_laço = {num(m['X_laco_ohm'], 4)} Ω ; "
                       f"Z_s = {num(m['Z_s_ohm'], 4)} Ω",
                       f"I_falta = U_o / Z_s = {num(m['U_o_v'], 0)} / {num(m['Z_s_ohm'], 4)} = "
                       f"{num(m['I_falta_a'], 0)} A"]
        valores += [f"tempo máximo: {num(m.get('tempo_maximo_s'), 1)} s ({m.get('origem_tempo', '—')})",
                    f"I_a = {num(m.get('I_a_a'), 0)} A ({m.get('origem_I_a', '—')})"]
    return _bloco("6. Proteção contra choques (seccionamento automático)", r, m.get("formula", "Z_s × I_a ≤ U_o"),
                  valores, f"I_falta = {num(r.valor, 0)} A" if r.valor else "")


def _neutro_pe(res: ResultadoLinha) -> list[Bloco]:
    n, pe = res.criterios["neutro"], res.criterios["condutor_de_protecao"]
    bn = _bloco("Condutor neutro", n, "Tabela 48 e regras de harmônicas (6.2.6.2)",
                [f"fase {secao(n.memoria['secao_fase_mm2'])} mm² ; TDH₃ = {num(n.memoria.get('tdh3_pct'), 0)} %",
                 f"regra: {n.memoria['regra']}"], f"neutro {secao(n.valor)} mm²" if n.valor else "sem neutro")
    bp = _bloco("Condutor de proteção", pe, "Tabela 58 (6.4.3.1.3), mínimo fora do conduto (6.4.3.1.4) e "
                                            "solicitação térmica (6.4.3.1.2)",
                [f"{secao(e['secao_mm2'])} mm² — {e['origem']}" for e in pe.memoria["exigencias"]],
                f"PE {secao(pe.valor)} mm² ({pe.memoria['criterio_dominante']})")
    return [bn, bp]


def _eletroduto(res: ResultadoLinha) -> list[Bloco]:
    oc, tr, ra = (res.criterios[k] for k in ("ocupacao_eletroduto", "trecho_eletroduto", "raio_curvatura"))
    m = oc.memoria
    valores = [f"{c['quantidade']} × {secao(c['secao_mm2'])} mm² ({c['funcao']}) Ø {num(c['diametro_mm'], 1)} mm"
               for c in m.get("cabos", [])]
    if oc.verificado:
        valores.append(f"área dos cabos {num(m['area_cabos_mm2'], 1)} mm² ÷ área interna {num(m['area_interna_mm2'], 1)} "
                       f"mm² (Ø {num(m['diametro_interno_mm'], 1)} mm)")
    return [
        _bloco("Eletroduto — ocupação", oc, "ocupação = Σ n·π·Ø²/4 ÷ (π·Ø_int²/4) ≤ 53 / 31 / 40 %", valores,
               f"{num(oc.valor, 2)} % (máx. {num(m.get('taxa_normativa_pct'), 0)} %)" if oc.valor else ""),
        _bloco("Eletroduto — trechos e curvas", tr, "trecho ≤ 15 m (interno) ou 30 m (externo) − 3 m por curva de "
                                                    "90° ; ≤ 3 curvas",
               [f"trecho {num(tr.memoria['trecho_m'], 1)} m ; {tr.memoria['curvas_90']} curva(s)"] if tr.verificado else [],
               f"máximo {num(tr.valor, 1)} m" if tr.valor else ""),
        _bloco("Raio de curvatura", ra, "R ≥ 12 × Ø externo (critério de catálogo)", [],
               f"mínimo {num(ra.valor, 0)} mm" if ra.valor else ""),
    ]


def consolidacao(res: ResultadoLinha) -> list[str]:
    linhas = [f"{nome_criterio(k)}: {secao(v)} mm²" if v is not None else f"{nome_criterio(k)}: não determinou seção"
              for k, v in res.exigencias.items()]
    m = res.margens
    linhas += [f"critério dominante: {', '.join(nome_criterio(d) for d in res.dominantes)}",
               f"seção adotada: {res.descricao_cabos}",
               f"folga de ampacidade: I_z = {num(m['I_z_a'], 1)} A, {num(m['ampacidade_pct'], 1)} % acima de I_n",
               f"folga de queda: {num(m['folga_queda_pct_pontos'], 2)} ponto(s) percentual(is) até "
               f"{num(m['limite_queda_pct'], 2)} % ; corrente máxima no limite = "
               f"{num(m['corrente_maxima_no_limite_a'], 1)} A"]
    return linhas


def memoria_linha(res: ResultadoLinha) -> list[Bloco]:
    """Blocos da memória de uma linha. Linha sem seção (reserva, erro de entrada ou sem disjuntor): só o que houver."""
    blocos: list[Bloco] = []
    if res.protecao is not None:
        blocos.append(_protecao(res))
    if res.secao_fase is None:
        return blocos
    blocos += [_secao_minima(res), _ampacidade(res), _queda(res), *_curto(res), _sobrecarga(res), _choque(res),
               *_neutro_pe(res), *_eletroduto(res)]
    return blocos


__all__ = ["Bloco", "consolidacao", "criterio", "memoria_linha"]
