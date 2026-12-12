"""Validação número a número contra a planilha (roteiro, Fase 9).

Importa o quadro, calcula com o programa e compara cada valor que a planilha calculou, explicando cada
divergência pelo item da seção 8 do roteiro.

A planilha pode não trazer todos os dados de todos os circuitos (a rev12 não traz método nem comprimento dos
circuitos 2 e 3). O programa não presume: compara o que não depende do dado que falta (potência, corrente,
disjuntor, fases) e marca o resto 'não comparável'. Incoerências da planilha (ex.: SUBTERRÂNEA com método B1)
precisam de uma resolução explícita, num JSON que vai para o relatório.

O encadeamento repete o de `calcular_projeto` para um quadro (demanda → alimentador → circuitos), porque o
projeto completo não monta enquanto houver circuito sem dado; com o quadro completo, o resultado é o mesmo
(há teste para isso).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from quadros.io.importar_quadro import (BLOQUEANTE, ErroImportacao, Importacao, Pendencia, campos_faltando,
                                        completar_linha, importar_quadro, layout, sem_comentarios)
from quadros.io.tabelas import serie_protecao, tabelas_calculo
from quadros.modelos import (Alimentador, Carga, Circuito, ConfiguracaoProjeto, OrigemInstalacao, Quadro,
                             TipoCarga, TipoDispositivo)
from quadros.nucleo.curto_circuito import fonte_da_linha
from quadros.nucleo.dimensionamento import Contexto, ResultadoLinha, Tabelas, dimensionar_linha
from quadros.nucleo.potencia import Potencias, composicao_vetorial, corrente_projeto, potencia_carga, tensao_referencia
from quadros.nucleo.protecao import selecionar_corrente_nominal
from quadros.nucleo.quadro import CargaCircuito, balanceamento, corrente_alimentador, demanda_quadro
from quadros.nucleo.queda_tensao import dimensionar_queda, fator_circuito, limite_queda
from quadros.nucleo.resultado import ResultadoCriterio
from quadros.relatorio.comum import num

IGUAL = "igual"
DIVERGE = "diverge"
ERRO_PLANILHA = "erro na planilha"
SO_PROGRAMA = "só no programa"
NAO_COMPARAVEL = "não comparável"
SITUACOES = (IGUAL, DIVERGE, ERRO_PLANILHA, SO_PROGRAMA, NAO_COMPARAVEL)


@dataclass
class Comparacao:
    onde: str
    grandeza: str
    celula: str | None
    planilha: Any
    programa: Any
    unidade: str
    situacao: str
    explicacao: str = ""
    itens: tuple[str, ...] = ()


@dataclass
class LinhaValidada:
    numero: int
    dados: dict[str, Any]
    instalada: Potencias
    projeto: Potencias
    corrente: ResultadoCriterio | None
    protecao: ResultadoCriterio | None
    circuito: Circuito | None
    faltando: list[str]
    erro_modelo: str | None = None
    resultado: ResultadoLinha | None = None


@dataclass
class Validacao:
    importacao: Importacao
    resolucoes: dict[str, Any]
    linhas: dict[int, LinhaValidada]
    demanda: ResultadoCriterio
    balanceamento: ResultadoCriterio
    corrente_alimentador: dict[str, float]
    alimentador: ResultadoLinha | None
    comparacoes: list[Comparacao] = field(default_factory=list)
    observacoes: list[str] = field(default_factory=list)

    def contagem(self) -> dict[str, int]:
        return {s: sum(1 for c in self.comparacoes if c.situacao == s) for s in SITUACOES}


# ---------------------------------------------------------------------- utilidades

def _numero(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _erro(v: Any) -> bool:
    return isinstance(v, str) and v.startswith("#")


def _comparar(planilha: Any, programa: float | None, *, tol_abs: float = 1e-6, tol_rel: float = 1e-4) -> str:
    p = _numero(planilha)
    if _erro(planilha):
        return ERRO_PLANILHA
    if p is None and programa is None:
        return NAO_COMPARAVEL
    if p is None:
        return SO_PROGRAMA
    if programa is None:
        return NAO_COMPARAVEL
    return IGUAL if abs(p - programa) <= max(tol_abs, tol_rel * max(abs(p), abs(programa))) else DIVERGE


def _fatores(res: ResultadoLinha | None) -> dict[str, Any] | None:
    amp = res.criterios.get("dimensionamento_ampacidade") if res else None
    return amp.memoria if amp else None


# ---------------------------------------------------------------------- cálculo

def _linhas(imp: Importacao, resol: dict[str, Any]) -> dict[int, LinhaValidada]:
    sistema = imp.sistema
    comp_circ = {str(k): v for k, v in resol.get("circuitos", {}).items()}
    linhas = {}
    for li in imp.circuitos:
        dados = completar_linha(li, comp_circ.get(str(li.numero)))
        cargas = [Carga(**c) for c in dados.get("cargas") or []]
        fd = dados.get("fator_demanda", 1.0)
        inst = composicao_vetorial(potencia_carga(c) for c in cargas)
        proj = inst.escalar(fd)
        polos = dados.get("polos")
        corr = corrente_projeto(proj.aparente_va, polos, sistema) if polos and cargas else None
        prot = None
        if corr is not None:
            disp = TipoDispositivo(dados.get("dispositivo", TipoDispositivo.DISJUNTOR_NBR_NM_60898.value))
            serie, fonte = serie_protecao(disp)
            prot = selecionar_corrente_nominal(corr.valor, disp, serie, fonte)
        faltam = campos_faltando(li, dados)
        circuito, erro = None, None
        if not faltam:
            try:
                circuito = Circuito(**dados)
            except ValidationError as e:
                erro = "; ".join(x["msg"] for x in e.errors())
        linhas[li.numero] = LinhaValidada(li.numero, dados, inst, proj, corr, prot, circuito, faltam, erro)
    return linhas


def validar_planilha(caminho: str | Path, resolucoes: dict[str, Any] | None = None, *,
                     tab: Tabelas | None = None) -> Validacao:
    imp = importar_quadro(caminho)
    resol = resolucoes or {}
    if imp.sistema is None:
        raise ErroImportacao([p for p in imp.bloqueantes if p.campo == "sistema_tensao"])
    tab = tab or tabelas_calculo()
    proj = resol.get("projeto", {})
    cfg = ConfiguracaoProjeto(**sem_comentarios(proj.get("configuracao")))
    origem = OrigemInstalacao(proj["origem_instalacao"]) if proj.get("origem_instalacao") else None
    sistema = imp.sistema

    linhas = _linhas(imp, resol)
    cargas_q = [CargaCircuito(n, tuple(l.dados["fases"]), l.projeto,
                              reserva_sem_carga=bool(l.dados.get("reserva")) and l.projeto.aparente_va == 0)
                for n, l in linhas.items() if l.dados.get("fases")]

    observacoes: list[str] = []
    alim_dados = {**imp.alimentador, **sem_comentarios(resol.get("alimentador"))}
    try:
        alimentador = Alimentador(**alim_dados)
    except ValidationError as e:
        alimentador = None
        observacoes.append("alimentador não montado: " + "; ".join(x["msg"] for x in e.errors()))
    if alimentador is None:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "alimentador", o) for o in observacoes])
    quadro = Quadro(identificacao=imp.identificacao, sistema_tensao=sistema, alimentador=alimentador,
                    **{**imp.quadro, **sem_comentarios(resol.get("quadro"))})
    dem = demanda_quadro(quadro, cargas_q, sistema)
    bal = balanceamento(cargas_q, cfg)
    correntes = {}
    for modo in ("fase_mais_carregada", "equilibrada"):
        correntes[modo], _ = corrente_alimentador(dem, bal, sistema, cfg.model_copy(update={"corrente_alimentador": modo}))
    i_alim = correntes[cfg.corrente_alimentador]

    res_alim = None
    if origem is None:
        observacoes.append("origem da instalação não informada: alimentador e circuitos não dimensionados")
    else:
        fonte, msgs = fonte_da_linha(alimentador, sistema, None)
        ctx = Contexto(sistema, quadro.esquema_aterramento, origem, fonte, quadro.queda_acumulada_montante_pct or 0.0,
                       alimentador.comprimento_m)
        tem_neutro = any(l.dados.get("tem_neutro", True) for l in linhas.values())
        res_alim = dimensionar_linha(
            alimentador, identificacao=f"{imp.identificacao}-ALIM", descricao=f"alimentador de {imp.identificacao}",
            polos=3, tem_neutro=tem_neutro, tipos_carga=[TipoCarga.QUADRO], corrente_projeto_a=i_alim,
            fator_potencia=dem.memoria["FP"], terminal=False, contexto=ctx, config=cfg, tab=tab,
            queda_admissivel_pct=min(alimentador.queda_admissivel_pct, cfg.queda_max_alimentador_pct))
        res_alim.mensagens_extra.extend(msgs)
        queda_barra = (quadro.queda_acumulada_montante_pct or 0.0) + (res_alim.queda_trecho_pct or 0.0)
        ctx_t = Contexto(sistema, quadro.esquema_aterramento, origem, res_alim.fonte_no_fim, queda_barra,
                         alimentador.comprimento_m)
        for l in linhas.values():
            c = l.circuito
            if c is None or l.corrente is None or l.corrente.valor == 0:
                continue
            l.resultado = dimensionar_linha(
                c, identificacao=str(c.numero), descricao=c.descricao, polos=c.polos, tem_neutro=c.tem_neutro,
                tipos_carga=[k.tipo for k in c.cargas], corrente_projeto_a=l.corrente.valor,
                fator_potencia=l.instalada.fator_potencia, terminal=True, contexto=ctx_t, config=cfg, tab=tab,
                queda_admissivel_pct=min(c.queda_admissivel_pct, cfg.queda_max_circuito_pct))

    val = Validacao(imp, resol, linhas, dem, bal, correntes, res_alim, observacoes=observacoes)
    val.comparacoes = _comparacoes(val, cfg, origem, tab)
    return val


# ---------------------------------------------------------------------- comparações

def _queda_no_limite_da_planilha(c: Circuito, corrente_a: float, fp: float, limite_pct: float,
                                 origem: OrigemInstalacao, cfg: ConfiguracaoProjeto, tab: Tabelas,
                                 sistema) -> float | None:
    """Seção pela fórmula completa com o limite que a planilha usou (isola o efeito da fórmula, 8.7)."""
    lim = limite_queda(limite_pct, terminal=False, queda_montante_pct=0.0, origem=origem,
                       comprimento_linha_principal_m=c.comprimento_m, tlim=tab.limites_queda)
    r = dimensionar_queda(c, corrente_a=corrente_a, polos=c.polos, sistema=sistema, fator_potencia=fp, limite=lim,
                          config=cfg, tab=tab.condutor, secoes=tab.secoes)
    return r.valor


def _secao_planilha_ampacidade(i_n: float, coluna: str, isolacao: str) -> float | None:
    """Reproduz BP: a menor seção da tabela da planilha com capacidade ≥ I_n, sem fator de correção."""
    from quadros.io.tabelas import PASTA_PLANILHA, ler_json
    nome = "tabela_36_ampacidade_pvc" if isolacao == "PVC" else "tabela_37_ampacidade_epr_xlpe"
    bruto = ler_json(PASTA_PLANILHA / f"{nome}.json")
    for secao, cols in sorted(bruto["valores"].items(), key=lambda kv: float(kv[0])):
        cap = cols.get(coluna)
        if isinstance(cap, (int, float)) and cap >= i_n:
            return float(secao)
    return None


def _comparacoes(val: Validacao, cfg: ConfiguracaoProjeto, origem: OrigemInstalacao | None,
                 tab: Tabelas) -> list[Comparacao]:
    imp = val.importacao
    sistema = imp.sistema
    form = layout()["formulas_planilha"]
    out: list[Comparacao] = []

    motivo_padrao: dict[str, str] = {}

    def add(onde, grandeza, chave, campo, programa, unidade, explicacao="", itens=(), *, tol_abs=1e-6,
            tol_rel=1e-4, situacao=None, planilha=None):
        v = imp.calculados.get(chave, {}).get(campo) if planilha is None else planilha
        if v in (None, "") and programa is None:
            return      # nada calculado nos dois lados (linha sem carga ou fase não marcada)
        cel = imp.celulas.get(chave, {}).get(campo)
        s = situacao or _comparar(v, programa, tol_abs=tol_abs, tol_rel=tol_rel)
        if s == NAO_COMPARAVEL and motivo_padrao.get(chave):
            explicacao, itens = motivo_padrao[chave], ()
        if not itens and s in (DIVERGE, ERRO_PLANILHA) and motivo_padrao.get(chave) and motivo_padrao[chave] in explicacao:
            itens = ("falta",)
        out.append(Comparacao(onde, grandeza, cel, v, programa, unidade, s, explicacao, tuple(itens)))

    for n, l in sorted(val.linhas.items()):
        k, onde = str(n), f"Circuito {n}"
        v = imp.calculados.get(k, {})
        d = l.dados
        polos = d.get("polos")
        sem_carga = not d.get("cargas")
        falta_txt = (f"faltam na planilha: {', '.join(l.faltando)}" if l.faltando else "")
        motivo_padrao[k] = falta_txt
        inst, projp = l.instalada, l.projeto

        # potências
        add(onde, "Potência ativa", k, "total_w", inst.ativa_w if not sem_carga else None, "W",
            "a planilha soma W e VA na mesma coluna (QUADROS em VA entra como W); igual porque o FP dessas cargas "
            "é 1" if any(c["tipo"] == "tue" for c in d.get("cargas", [])) else "")
        add(onde, "Fator de potência", k, "fator_potencia", inst.fator_potencia if not sem_carga else None, "",
            "mesmo FP porque a importação usa o FP por grupo de colunas da própria planilha (premissa): a grade não "
            "identifica o equipamento. O programa aceita o FP de cada carga e compõe P e Q (8.6)", ("8.6",))
        add(onde, "Potência aparente", k, "total_va", inst.aparente_va if not sem_carga else None, "VA",
            "a planilha arredonda S para VA inteiro (AR = ROUND(AP/AQ, 0))", tol_abs=0.5)

        # tensão e corrente
        v_ref = tensao_referencia(polos, sistema)[0] if polos else None
        add(onde, "Tensão", k, "tensao", v_ref if not sem_carga else None, "V")
        i_b = l.corrente.valor if l.corrente else None
        div = form["divisor_corrente_por_polos"].get(str(polos)) if polos else None
        expl, itens = [], []
        if polos and div is not None:
            _, vr = fator_circuito(polos, sistema)
            div_prog = vr * (math.sqrt(3) if polos == 3 else 1.0)
            desvio = 100 * (div_prog / div - 1)
            itens.append("8.4")
            if abs(desvio) < 0.1:
                expl.append(f"a planilha divide por {div} fixo; o programa por {num(div_prog, 2)} "
                            f"({'√3 × ' if polos == 3 else ''}{num(vr, 0)} V do sistema {sistema.value}): diferença "
                            f"de {num(abs(desvio), 3)}% neste sistema, mas em outro sistema o divisor fixo erra a "
                            "corrente (8.4)")
            else:
                expl.append(f"a planilha divide por {div} fixo ({form['celula_divisor_corrente']}); o programa por "
                            f"{num(div_prog, 2)} do sistema {sistema.value}: a corrente da planilha sai "
                            f"{num(abs(desvio), 1)}% {'maior' if desvio > 0 else 'menor'} (8.4)")
        expl.append("a planilha arredonda a corrente para 0,1 A")
        if d.get("fator_demanda", 1.0) != 1.0:
            expl.append("a planilha não aplica o FD do circuito em BF (só em BG); o programa aplica em I_b")
        add(onde, "Corrente de projeto I_b", k, "corrente", i_b, "A", "; ".join(expl), itens, tol_abs=0.051)
        add(onde, "Polos", k, "polos", float(polos) if polos else None, "")

        # disjuntor
        i_n = l.protecao.valor if l.protecao else None
        expl_d = []
        bi = _numero(v.get("disjuntor"))
        if bi is not None and i_n is not None and bi > i_n:
            tipos = {c["tipo"] for c in d.get("cargas", [])}
            pisos = form["pisos_disjuntor_a"]
            piso = max((pisos[t] for t in tipos if t in pisos), default=None)
            if piso is not None and bi == piso:
                expl_d.append(f"piso de {piso} A por tipo de carga na planilha ({form['celula_pisos_disjuntor']}); "
                              "no programa o piso é opcional (configuração), desligado por padrão, porque pode "
                              "deixar I_n > I_z (8.9)")
        expl_d.append("disjuntor em caixa moldada pela série da aba DISJUNTORES" if
                      d.get("dispositivo") == TipoDispositivo.DISJUNTOR_IEC_60947_2.value else "")
        add(onde, "Disjuntor I_n", k, "disjuntor", i_n, "A", "; ".join(x for x in expl_d if x),
            ("8.9",) if expl_d and "piso" in expl_d[0] else ())

        # fases
        for f in ("A", "B", "C"):
            campo = f"equilibrio_{f}"
            marcada = f in (d.get("fases") or [])
            prog = projp.aparente_va / len(d["fases"]) if marcada and not sem_carga else None
            plan = v.get(campo)
            if _erro(plan):
                expl_f = ("fase marcada com circuito sem potência: a planilha divide texto vazio e dá #VALOR!, que "
                          "contamina o total da fase; o programa conta 0")
            else:
                expl_f = ""
            add(onde, f"Carga na fase {f}", k, campo, prog, "VA", expl_f, ("planilha",) if expl_f else (), tol_abs=0.5)

        # o que depende da linha completa
        res = l.resultado
        motivo_nc = falta_txt or (f"circuito não montado: {l.erro_modelo}" if l.erro_modelo else
                                  "sem origem da instalação" if origem is None else "")
        fat = _fatores(res)
        fca = fat["fatores"]["FCA"]["valor"] if fat else None
        fct = fat["fatores"]["FCT"]["valor"] if fat else None
        expl_fca = ("referência deslizante: INDEX(AGRUPAMENTO!C{0}:N{1}, …) sem '$' sai da tabela a partir da linha "
                    "6 (8.2)".format(*_faixa_deslizante(v, imp, k, "fca")) if _erro(v.get("fca")) else "")
        add(onde, "Fator de agrupamento FCA", k, "fca", fca, "", expl_fca or (motivo_nc if fca is None else ""),
            ("8.2",) if expl_fca else ())
        expl_fct = ""
        if _erro(v.get("fct")):
            expl_fct = "referência deslizante em TEMPERATURA!B:C sem '$' (8.2)"
        elif fct is not None and _numero(v.get("fct")) is not None and abs(fct - _numero(v.get("fct"))) > 1e-6:
            res_sub = val.resolucoes.get("circuitos", {}).get(k, {}).get("linha_subterranea")
            if res_sub is not None:
                expl_fct = (f"a planilha leu a temperatura na tabela de linhas subterrâneas (tipo de linha "
                            f"SUBTERRÂNEA) com o método {d.get('metodo_referencia')}; com a incoerência resolvida "
                            f"(linha_subterranea = {str(res_sub).lower()}), o programa usa a Tabela 40 para "
                            f"{'solo' if res_sub else 'ar ambiente'} a {num(d.get('temperatura_ambiente_c'), 0)} °C")
        add(onde, "Fator de temperatura FCT", k, "fct", fct, "", expl_fct or (motivo_nc if fct is None else ""),
            ("8.2",) if "8.2" in expl_fct else ("entrada",) if expl_fct else ())

        i_tab = fat["I_tabela_a"] if fat else None
        expl_bg = ("a planilha corrige a corrente de projeto (BG = I_b × FD / (FCT × FCA)) e depois não usa o valor "
                   "na escolha da seção (8.1); o programa corrige I_n: I_tabela = I_n / (FCT × FCA × FCN) e entra "
                   "com ela na tabela (8.1, 8.5)") if i_tab is not None else motivo_nc
        add(onde, "Corrente corrigida / I_tabela", k, "corrente_corrigida", i_tab, "A", expl_bg,
            ("8.1", "8.5") if i_tab is not None else ())

        secoes_reais = (res.exigencias if res else {})
        s_amp = secoes_reais.get("capacidade_de_conducao")
        expl_bp = motivo_nc
        if fat:
            plan_bp = _secao_planilha_ampacidade(i_n, fat["coluna"], d.get("isolacao", "PVC")) if i_n else None
            expl_bp = (f"a planilha procura I_n = {num(i_n, 0)} A sem correção na coluna {fat['coluna']} "
                       f"(reproduzido: {num(plan_bp, 0) if plan_bp else '—'} mm²); o programa procura I_tabela = "
                       f"{num(i_tab, 1)} A (8.1)")
            if s_amp is None:
                expl_bp += (f" e nenhuma seção comercial até {num(tab.secoes[-1], 0)} mm² atende (regra 6 do roteiro: "
                            "a planilha vai a 1000 mm², que não é seção comercial usual): ERRO com sugestão de "
                            "condutores em paralelo")
        situ_bp = None
        if _erro(v.get("secao_sobrecorrente")) or (isinstance(v.get("secao_sobrecorrente"), str)
                                                    and v.get("secao_sobrecorrente")):
            situ_bp = ERRO_PLANILHA
            expl_bp = (f"'{v.get('secao_sobrecorrente')}': o método de instalação está vazio, a busca não acha "
                       f"coluna. {expl_bp}")
        elif fat and s_amp is None and _numero(v.get("secao_sobrecorrente")) is not None:
            situ_bp = DIVERGE
        add(onde, "Seção por capacidade de condução", k, "secao_sobrecorrente",
            SEM_SECAO if fat and s_amp is None else s_amp, "mm²", expl_bp,
            ("8.1",) if fat else (), situacao=situ_bp)

        # queda de tensão
        q_res = res.criterios.get("dimensionamento_queda") if res else None
        bu = _numero(v.get("secao_queda_calculada"))
        if bu is not None and res is not None:
            bg = _numero(v.get("corrente_corrigida")) or 0.0
            k_c, vr = fator_circuito(polos, sistema)
            rho = form["resistividade_circuitos_ohm_mm2_m"]
            queda_plan = d.get("queda_admissivel_pct")
            reproduzido = 100 * k_c * d["comprimento_m"] * bg * rho / (queda_plan * _numero(v.get("tensao")))
            add(onde, "Seção calculada pela queda (fórmula da planilha)", k, "secao_queda_calculada", reproduzido,
                "mm²", f"o programa reproduz a fórmula da planilha: s = 100 × k × L × I_corrigida × ρ / (ΔV% × V), "
                       f"ρ = 1/58 a 20 °C, sem reatância nem cos φ, com a corrente corrigida (BG) e o limite de "
                       f"{num(queda_plan, 0)}% da coluna QUEDA ADMISSÍVEL (8.7)", ("8.7",), tol_rel=1e-6)
        s_queda = secoes_reais.get("queda_de_tensao")
        expl_q = motivo_nc
        if q_res is not None:
            lim = q_res.memoria["limite"]
            queda_plan = d.get("queda_admissivel_pct")
            origem_lim = lim["origem"]
            if origem_lim == "critério de projeto" and queda_plan and lim["projeto_pct"] < queda_plan:
                origem_lim = (f"critério de projeto: o menor entre os {num(queda_plan, 0)}% da coluna QUEDA ADMISSÍVEL "
                              f"e a premissa de {num(cfg.queda_max_circuito_pct, 0)}% para circuitos do roteiro 7")
            partes = [f"o programa usa a fórmula completa (R_ca na temperatura de operação, X_L, cos φ e sen φ) e "
                      f"o limite que vale, {num(lim['valor_pct'], 2)}% ({origem_lim})"]
            if queda_plan and abs(queda_plan - lim["valor_pct"]) > 1e-9:
                i_queda = l.corrente.valor if cfg.corrente_queda == "projeto" else i_n
                s_lim_plan = _queda_no_limite_da_planilha(l.circuito, i_queda, l.instalada.fator_potencia,
                                                          queda_plan, origem, cfg, tab, sistema)
                partes.append(f"com o mesmo limite da planilha ({num(queda_plan, 0)}%), a fórmula completa daria "
                              f"{num(s_lim_plan, 0) if s_lim_plan else 'nenhuma seção'} mm²")
                if l.circuito is not None and lim.get("terminal"):
                    partes.append("a planilha aceita mais que 4% num circuito terminal; a NBR 5410 (6.2.7.2) não")
            expl_q = "; ".join(partes)
        add(onde, "Seção por queda de tensão", k, "secao_queda",
            SEM_SECAO if q_res is not None and s_queda is None else s_queda, "mm²", expl_q,
            ("8.7",) if q_res is not None else (),
            situacao=_situacao_sem_secao(v.get("secao_queda")) if q_res is not None and s_queda is None else None)

        s_adot = res.secao_fase if res else None
        expl_br = motivo_nc
        if res is not None:
            expl_br = (f"critério dominante no programa: {res.dominante or '—'}" if s_adot else
                       "o programa não adota seção: há ERRO no dimensionamento (ver mensagens)")
        if _erro(v.get("secao_circuito")):
            expl_br = ("#NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês "
                       f"(8.9). {expl_br}")
        add(onde, "Seção adotada", k, "secao_circuito", s_adot if s_adot or res is None else SEM_SECAO, "mm²", expl_br,
            ("8.9",) if _erro(v.get("secao_circuito")) else (),
            situacao=_situacao_sem_secao(v.get("secao_circuito")) if res is not None and not s_adot else None)
        cabos = res.descricao_cabos if res and s_adot else None
        plan_cabos = v.get("cabos")
        situ_cabos = (IGUAL if plan_cabos == cabos else SO_PROGRAMA if plan_cabos in (None, "") and cabos
                      else NAO_COMPARAVEL if cabos is None and plan_cabos in (None, "") else DIVERGE)
        add(onde, "Descrição dos cabos", k, "cabos", cabos, "",
            "a coluna S depende da seção adotada (#NOME?) e fica vazia; mesmo calculada, a planilha escreve sempre "
            "'3F#' e tira neutro e terra da seção do circuito 1 ($BR$5) para todos os circuitos (8.3, 8.9)",
            ("8.3", "8.9"), situacao=situ_cabos)

    _comparacoes_quadro(val, out, add)
    return out


SEM_SECAO = "nenhuma seção comercial atende"


def _situacao_sem_secao(planilha: Any) -> str:
    return ERRO_PLANILHA if _erro(planilha) else SO_PROGRAMA if planilha in (None, "") else DIVERGE


def _faixa_deslizante(v, imp: Importacao, chave: str, campo: str) -> tuple[int, int]:
    cel = imp.celulas.get(chave, {}).get(campo, "A5")
    linha = int("".join(ch for ch in cel if ch.isdigit()))
    return linha - 2, linha + 2


def _comparacoes_quadro(val: Validacao, out: list[Comparacao], add) -> None:
    imp = val.importacao
    dem, bal = val.demanda, val.balanceamento
    t, onde = "TOTAL", "Quadro (linha TOTAL)"
    add(onde, "Potência ativa total", t, "total_w", dem.memoria["P_instalada_w"], "W")
    add(onde, "Potência aparente total", t, "total_va", dem.memoria["S_instalada_va"], "VA",
        "o programa soma P e Q (soma vetorial); igual à soma aritmética da planilha quando todos os FP são iguais",
        tol_abs=0.5)
    add(onde, "Fator de potência do quadro", t, "fator_potencia", dem.memoria["FP"], "")
    por_fase = bal.memoria["S_por_fase_va"]
    for f in ("A", "B", "C"):
        plan = imp.calculados[t].get(f"equilibrio_{f}")
        add(onde, f"Carga total na fase {f}", t, f"equilibrio_{f}", por_fase[f], "VA",
            "o #VALOR! de um circuito sem potência na fase contamina a soma (SUM propaga o erro)" if _erro(plan) else
            "", ("planilha",) if _erro(plan) else (), tol_abs=0.5)
    add(onde, "Polos do alimentador", t, "polos", 3.0, "",
        "a linha TOTAL marca as fases do alimentador à mão; o programa calcula o alimentador do quadro sempre "
        "trifásico, com a corrente da fase mais carregada", ("modelo",))
    alim = val.alimentador
    fat = _fatores(alim)
    for campo, chave_f, nome in (("fca", "FCA", "Fator de agrupamento FCA (alimentador)"),
                                 ("fct", "FCT", "Fator de temperatura FCT (alimentador)")):
        add(onde, nome, t, campo, fat["fatores"][chave_f]["valor"] if fat else None, "",
            "referência deslizante: na linha 105 o intervalo da aba de fatores já saiu da tabela (8.2)"
            if _erro(imp.calculados[t].get(campo)) else "", ("8.2",) if _erro(imp.calculados[t].get(campo)) else ())
    i_alim = val.corrente_alimentador
    add(onde, "Corrente do alimentador", t, "corrente", i_alim["fase_mais_carregada"], "A",
        f"#N/D: BF105 soma AR105:BE105, intervalo que contém os #N/D de BA105 e BD105 (8.2). O programa usa a fase "
        f"mais carregada ({num(i_alim['fase_mais_carregada'], 1)} A); pela soma equilibrada S/(√3·V), como a "
        f"planilha pretendia, seria {num(i_alim['equilibrada'], 1)} A", ("8.2",))
    add(onde, "Disjuntor geral", t, "disjuntor", alim.protecao.valor if alim and alim.protecao else None, "A",
        "#N/D herdado da corrente do alimentador (8.2)" if _erro(imp.calculados[t].get("disjuntor")) else "",
        ("8.2",) if _erro(imp.calculados[t].get("disjuntor")) else ())

    r, onde = "RODAPE", "Quadro (rodapé)"
    add(onde, "Carga reserva", r, "carga_reserva", dem.memoria["S_reserva_va"], "VA")
    add(onde, "Carga demandada", r, "carga_demandada", dem.valor, "VA",
        "a planilha soma S aritmeticamente; o programa compõe P e Q", tol_abs=0.5)
    add(onde, "Desvio entre fases", r, "desvio_fases", bal.valor, "%",
        "a célula do desvio está vazia na planilha e nenhum limite é verificado (8.9); o programa calcula e compara "
        f"com a meta de projeto ({num(bal.memoria['meta_projeto_pct'], 0)}%)", ("8.9",))
    sem = alim is not None and alim.secao_fase is None
    add(onde, "Seção do alimentador", r, "secao_alimentador", SEM_SECAO if sem else alim.secao_fase if alim else None,
        "mm²", "a célula não tem fórmula na planilha" + (
            f"; no programa, I_b = {num(alim.corrente_projeto_a, 1)} A não cabe num condutor único até 630 mm²: "
            "ERRO com sugestão de condutores em paralelo" if sem else ""),
        situacao=_situacao_sem_secao(imp.calculados[r].get("secao_alimentador")) if sem else None)
    add(onde, "Disjuntor geral (rodapé)", r, "disjuntor_geral", alim.protecao.valor if alim and alim.protecao else None,
        "A", "#N/D herdado da corrente do alimentador (8.2)" if _erro(imp.calculados[r].get("disjuntor_geral")) else "",
        ("8.2",) if _erro(imp.calculados[r].get("disjuntor_geral")) else ())
    add(onde, "Queda de tensão do alimentador", r, "queda_calculada",
        "não calculada (sem seção)" if sem else alim.queda_trecho_pct if alim else None, "%",
        "a célula fica vazia: a fórmula escondida (BJ108, ρ = 1/56, sem reatância) cai no IFERROR por causa do #N/D "
        "da corrente (8.2, 8.7)", ("8.2", "8.7"))


__all__ = ["Comparacao", "DIVERGE", "ERRO_PLANILHA", "IGUAL", "NAO_COMPARAVEL", "SITUACOES", "SO_PROGRAMA",
           "Validacao", "validar_planilha"]
