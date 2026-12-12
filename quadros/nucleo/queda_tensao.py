"""Queda de tensão (Fase 4) — NBR 5410:2004, 6.2.7; Anexo A, A.4.3 e A.5.

- Fórmula de primeira ordem com reatância (A.5.2):  ΔV = k × I × L × (R_ca·cos φ + X_L·sen φ),
  k = 2 (1 ou 2 polos) ou √3 (3 polos); V_ref = fase (1 polo) ou linha (2 e 3 polos).
- Forma exata (A.5.1) calculada para conferência e guardada na memória.
- Seção por iteração sobre as seções comerciais, nunca por fórmula fechada (A.5.4).
- Limite que vale = o menor entre o critério de projeto e os limites normativos (4% no circuito terminal;
  limite total da origem menos a queda a montante, com a suplementação de linhas longas só no normativo).
- Fórmula simplificada das planilhas (A.5.6) só como comparação, com AVISO se divergir mais de uma seção.
- Piso reativo (A.4.3): queda que nenhuma seção vence; AVISO quando se aproxima do limite.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from quadros.modelos import ConfiguracaoProjeto, LinhaEletrica, OrigemInstalacao, Projeto, SistemaTensao
from quadros.nucleo.condutor import (TabelasCondutor, impedancia, temperatura_operacao, temperatura_real)
from quadros.nucleo.potencia import tensao_referencia
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_QUEDA = "NBR 5410:2004, 6.2.7 e Anexo A, A.5"


# ----------------------------------------------------------------------------------- limites

@dataclass(frozen=True)
class LimiteQueda:
    valor_pct: float                 # o que vale para este trecho
    origem: str                      # qual limite governa
    projeto_pct: float
    normativo_pct: float             # min(terminal 4%, total disponível)
    limite_total_pct: float          # limite da origem + suplementação
    suplementacao_pct: float
    queda_montante_pct: float
    terminal: bool

    def como_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def suplementacao(origem: OrigemInstalacao, comprimento_linha_principal_m: float, tlim: dict[str, Any]) -> float:
    """Nota 3 de 6.2.7.1: +0,005% por metro acima de 100 m, até +0,5%, nos casos A, B e D."""
    sup = tlim["suplementacao_linhas_longas"]
    if origem.value not in sup["origens_aplicaveis"] or comprimento_linha_principal_m <= sup["comprimento_minimo_m"]:
        return 0.0
    return min(sup["acrescimo_pct_por_metro"] * (comprimento_linha_principal_m - sup["comprimento_minimo_m"]),
               sup["acrescimo_maximo_pct"])


def limite_queda(criterio_projeto_pct: float, *, terminal: bool, queda_montante_pct: float,
                 origem: OrigemInstalacao, comprimento_linha_principal_m: float,
                 tlim: dict[str, Any]) -> LimiteQueda:
    sup = suplementacao(origem, comprimento_linha_principal_m, tlim)
    limite_total = tlim["limite_total_por_origem"][origem.value]["limite"] + sup
    disponivel = limite_total - queda_montante_pct
    normativo, origem_norma = disponivel, (f"normativo: {limite_total:g}% desde a origem ({origem.value}) "
                                           f"menos {queda_montante_pct:.3g}% a montante")
    if terminal and tlim["limite_circuito_terminal"] < normativo:
        normativo, origem_norma = tlim["limite_circuito_terminal"], "normativo: 4% no circuito terminal (6.2.7.2)"
    if criterio_projeto_pct <= normativo:
        valor, quem = criterio_projeto_pct, "critério de projeto"
    else:
        valor, quem = normativo, origem_norma
    return LimiteQueda(valor, quem, criterio_projeto_pct, normativo, limite_total, sup, queda_montante_pct, terminal)


# ----------------------------------------------------------------------------------- cálculo

def fator_circuito(polos: int, sistema: SistemaTensao) -> tuple[float, float]:
    """(k, V_ref): k = 2 para 1 e 2 polos, √3 para 3 polos."""
    tensao, _ = tensao_referencia(polos, sistema)
    return (math.sqrt(3) if polos == 3 else 2.0), tensao


def queda_exata(k: float, tensao_ref: float, corrente_a: float, r_ohm: float, x_ohm: float, cos_phi: float,
                sen_phi: float) -> float:
    """A.5.1 com V₂ = tensão nominal na carga. r_ohm e x_ohm já multiplicados pelo comprimento (por condutor)."""
    if k == 2.0:
        v2, r, x, escala = tensao_ref, 2 * r_ohm, 2 * x_ohm, 1.0
    else:
        v2, r, x, escala = tensao_ref / math.sqrt(3), r_ohm, x_ohm, math.sqrt(3)
    v1 = math.hypot(v2 + corrente_a * (r * cos_phi + x * sen_phi), corrente_a * (x * cos_phi - r * sen_phi))
    return escala * (v1 - v2)


def _temperatura(linha: LinhaEletrica, config: ConfiguracaoProjeto, tab: TabelasCondutor, corrente_a: float,
                 capacidade_a: float | None) -> tuple[float, list[Mensagem], str]:
    theta_op = temperatura_operacao(linha.isolacao, tab.temperaturas)
    if not config.usar_temperatura_real_na_queda:
        return theta_op, [], f"θ_op da isolação ({theta_op:g} °C, Tabela 35) — conservador"
    if capacidade_a is None:
        return theta_op, [Mensagem(Nivel.INFO, "temperatura real pedida, mas I_z não informada: usada θ_op")], \
            f"θ_op ({theta_op:g} °C) por falta de I_z"
    theta = temperatura_real(linha.temperatura_ambiente_c, theta_op, corrente_a, capacidade_a)
    return theta, [Mensagem(Nivel.AVISO, f"queda calculada com temperatura real {theta:.1f} °C (A.3.2): o "
                                         "resultado deixa de ser conservador")], \
        f"θ_real = θ_amb + (θ_op − θ_amb)(I/I_z)² = {theta:.2f} °C"


def calcular_queda(linha: LinhaEletrica, secao_mm2: float, *, corrente_a: float, polos: int, sistema: SistemaTensao,
                   fator_potencia: float, theta_c: float, tab: TabelasCondutor) -> dict[str, Any]:
    """ΔV e ΔV% de uma seção; devolve todos os intermediários."""
    k, v_ref = fator_circuito(polos, sistema)
    z = impedancia(linha, secao_mm2, theta_c, tab)
    cos_phi = fator_potencia
    sen_phi = math.sin(math.acos(cos_phi))
    l_km = linha.comprimento_m / 1000
    coef = z.resistencia_ohm_km * cos_phi + z.reatancia_ohm_km * sen_phi
    dv = k * corrente_a * l_km * coef
    exata = queda_exata(k, v_ref, corrente_a, z.resistencia_ohm_km * l_km, z.reatancia_ohm_km * l_km, cos_phi, sen_phi)
    return {"secao_mm2": secao_mm2, **z.memoria, "k": k, "V_ref": v_ref, "I_a": corrente_a, "L_km": l_km,
            "cos_phi": cos_phi, "sen_phi": sen_phi, "coeficiente_ohm_km": coef, "dV_v": dv, "dV_pct": 100 * dv / v_ref,
            "dV_exata_v": exata, "dV_exata_pct": 100 * exata / v_ref,
            "parcela_reativa_pct": 100 * z.reatancia_ohm_km * sen_phi / coef if coef > 0 else None,
            "_avisos": z.avisos}


def piso_reativo_pct(linha: LinhaEletrica, *, corrente_a: float, polos: int, sistema: SistemaTensao,
                     fator_potencia: float, x_ohm_km: float) -> float:
    """ΔV_mín = k × I × L × X_L × sen φ (A.4.3), em % de V_ref; X_L já dividido por n_paralelo."""
    k, v_ref = fator_circuito(polos, sistema)
    sen_phi = math.sin(math.acos(fator_potencia))
    return 100 * k * corrente_a * linha.comprimento_m / 1000 * x_ohm_km * sen_phi / v_ref


def secao_simplificada(*, k: float, corrente_a: float, comprimento_m: float, resistividade: float,
                       fator_potencia: float, tensao_v: float, queda_pct: float) -> float:
    """s = k × I × L × ρ × cos φ / (V × ΔV%)  — a fórmula das planilhas (A.5.6), só para comparação."""
    return k * corrente_a * comprimento_m * resistividade * fator_potencia / (tensao_v * queda_pct / 100)


def _avaliar(dv_pct: float, limite: LimiteQueda) -> tuple[bool, list[Mensagem]]:
    if dv_pct > limite.normativo_pct:
        return False, [Mensagem(Nivel.ERRO, f"ΔV = {dv_pct:.2f}% > {limite.normativo_pct:.2f}% "
                                            f"({_rotulo_normativo(limite)})", ITEM_QUEDA,
                                sugestao="seção maior, trecho mais curto ou menos queda a montante")]
    if dv_pct > limite.projeto_pct:
        return True, [Mensagem(Nivel.AVISO, f"ΔV = {dv_pct:.2f}% acima do critério de projeto de "
                                            f"{limite.projeto_pct:g}%, dentro do limite normativo de "
                                            f"{limite.normativo_pct:.2f}%")]
    return True, []


def _rotulo_normativo(limite: LimiteQueda) -> str:
    if limite.terminal and limite.normativo_pct == 4:
        return "limite de 4% do circuito terminal"
    return f"limite total de {limite.limite_total_pct:g}% menos {limite.queda_montante_pct:.3g}% a montante"


def _sem_margem(dv_pct: float, limite: LimiteQueda, config: ConfiguracaoProjeto) -> list[Mensagem]:
    faixa = 1 - config.margem_queda_aviso_pct / 100
    if faixa * limite.valor_pct <= dv_pct <= limite.valor_pct:
        return [Mensagem(Nivel.AVISO, f"ΔV = {dv_pct:.2f}% entre {100 * faixa:.0f}% e 100% do limite de "
                                      f"{limite.valor_pct:.2f}%: sem margem para expansão")]
    return []


def queda_tensao(linha: LinhaEletrica, secao_mm2: float, *, corrente_a: float, polos: int, sistema: SistemaTensao,
                 fator_potencia: float, limite: LimiteQueda, config: ConfiguracaoProjeto, tab: TabelasCondutor,
                 capacidade_a: float | None = None) -> ResultadoCriterio:
    """Verifica a queda de uma seção dada. Valor = ΔV% do trecho."""
    theta, avisos, origem_theta = _temperatura(linha, config, tab, corrente_a, capacidade_a)
    q = calcular_queda(linha, secao_mm2, corrente_a=corrente_a, polos=polos, sistema=sistema,
                       fator_potencia=fator_potencia, theta_c=theta, tab=tab)
    avisos += list(q.pop("_avisos"))
    aprovado, av = _avaliar(q["dV_pct"], limite)
    avisos += av + _sem_margem(q["dV_pct"], limite, config)
    memoria = {**q, "origem_theta": origem_theta, "limite": limite.como_dict(),
               "formula": "ΔV = k × I × L × (R_ca·cos φ + X_L·sen φ) ; ΔV% = 100 ΔV / V_ref"}
    return ResultadoCriterio(q["dV_pct"], "queda_de_tensao", ITEM_QUEDA, None, memoria, aprovado, tuple(avisos))


def dimensionar_queda(linha: LinhaEletrica, *, corrente_a: float, polos: int, sistema: SistemaTensao,
                      fator_potencia: float, limite: LimiteQueda, config: ConfiguracaoProjeto, tab: TabelasCondutor,
                      secoes: list[float], capacidade_a: float | None = None) -> ResultadoCriterio:
    """Menor seção comercial com ΔV% ≤ limite que vale (A.5.4). Valor = seção (mm²) ou None."""
    theta, avisos, origem_theta = _temperatura(linha, config, tab, corrente_a, capacidade_a)
    k, v_ref = fator_circuito(polos, sistema)
    iteracao: list[dict[str, Any]] = []
    adotada: dict[str, Any] | None = None
    for s in secoes:
        q = calcular_queda(linha, s, corrente_a=corrente_a, polos=polos, sistema=sistema,
                           fator_potencia=fator_potencia, theta_c=theta, tab=tab)
        aviso_secao = q.pop("_avisos")
        q["aprova"] = q["dV_pct"] <= limite.valor_pct
        iteracao.append(q)
        if q["aprova"]:
            adotada = q
            avisos += list(aviso_secao)
            break

    x_eq = iteracao[-1]["X_equivalente_ohm_km"]
    piso = piso_reativo_pct(linha, corrente_a=corrente_a, polos=polos, sistema=sistema,
                            fator_potencia=fator_potencia, x_ohm_km=x_eq)
    trr = tab.resistencia_reatancia
    s_simpl = (secao_simplificada(k=k, corrente_a=corrente_a, comprimento_m=linha.comprimento_m,
                                  resistividade=trr["resistividade_cobre_20c_ohm_mm2_m"], fator_potencia=fator_potencia,
                                  tensao_v=v_ref, queda_pct=limite.valor_pct)
               if limite.valor_pct > 0 else None)
    comercial_simpl = next((s for s in secoes if s_simpl is not None and s >= s_simpl), None)
    memoria: dict[str, Any] = {
        "iteracao": iteracao, "limite": limite.como_dict(), "origem_theta": origem_theta, "theta_c": theta,
        "piso_reativo_pct": piso, "secao_simplificada_mm2": s_simpl, "secao_simplificada_comercial_mm2": comercial_simpl,
        "formula": "ΔV = k × I × L × (R_ca·cos φ + X_L·sen φ) ; iteração da menor seção comercial para cima",
        "formula_simplificada": "s = k × I × L × ρ₂₀ × cos φ / (V × ΔV%)  (planilhas; só comparação)",
    }
    if piso > config.piso_reativo_aviso_fracao * limite.valor_pct:
        avisos.append(Mensagem(Nivel.AVISO, f"piso reativo de {piso:.2f}% (parcela que nenhuma seção vence) já é "
                                            f"{100 * piso / limite.valor_pct:.0f}% do limite: aumentar a seção tem "
                                            "retorno decrescente — avalie elevar a tensão, encurtar o trecho ou "
                                            "corrigir o fator de potência", "Anexo A, A.4.3"))

    if adotada is None:
        if piso >= limite.valor_pct:
            texto = (f"nenhuma seção atende: o piso reativo ({piso:.2f}%) já supera o limite de {limite.valor_pct:.2f}%; "
                     "aumentar a seção não resolve")
            sugestao = "eleve a tensão, encurte o trecho ou corrija o FP"
        else:
            texto = f"nenhuma seção até {secoes[-1]:g} mm² atende o limite de {limite.valor_pct:.2f}%"
            sugestao = "condutores em paralelo ou trecho mais curto"
        avisos.append(Mensagem(Nivel.ERRO, texto, ITEM_QUEDA, sugestao=sugestao))
        return ResultadoCriterio(None, "queda_de_tensao", ITEM_QUEDA, None, memoria, False, tuple(avisos))

    secao = adotada["secao_mm2"]
    memoria.update({"secao_mm2": secao, "dV_pct": adotada["dV_pct"], "dV_v": adotada["dV_v"],
                    "dV_exata_pct": adotada["dV_exata_pct"]})
    avisos += _sem_margem(adotada["dV_pct"], limite, config)
    if len(iteracao) > 1:
        anterior = iteracao[-2]
        excesso = anterior["dV_pct"] - limite.valor_pct
        if excesso <= limite.valor_pct * config.margem_queda_aviso_pct / 100:
            avisos.append(Mensagem(Nivel.AVISO, f"sem margem na escolha: {anterior['secao_mm2']:g} mm² reprova por apenas "
                                                f"{excesso:.2f} ponto ({anterior['dV_pct']:.2f}% contra "
                                                f"{limite.valor_pct:.2f}%); pequenas variações de comprimento, FP ou "
                                                "carga mudam a seção"))
    if comercial_simpl is not None:
        diferenca = secoes.index(secao) - secoes.index(comercial_simpl)
        memoria["diferenca_secoes_simplificada"] = diferenca
        if abs(diferenca) > 1:
            avisos.append(Mensagem(Nivel.AVISO, f"a fórmula simplificada das planilhas daria {comercial_simpl:g} mm² "
                                                f"({s_simpl:.1f} mm² calculados), {abs(diferenca)} seções comerciais "
                                                f"abaixo dos {secao:g} mm² da fórmula completa", "Anexo A, A.5.6"))
    if limite.origem != "critério de projeto":
        avisos.append(Mensagem(Nivel.INFO, f"limite governado pelo {limite.origem} ({limite.valor_pct:.2f}%), mais "
                                           f"restritivo que o critério de projeto de {limite.projeto_pct:g}%"))
    return ResultadoCriterio(secao, "queda_de_tensao", ITEM_QUEDA, None, memoria, True, tuple(avisos))


# ----------------------------------------------------------------------------------- queda acumulada

def verificar_queda_acumulada(queda_trecho_pct: float, *, terminal: bool, queda_montante_pct: float,
                              origem: OrigemInstalacao, comprimento_linha_principal_m: float,
                              tlim: dict[str, Any]) -> ResultadoCriterio:
    """Total desde a origem ≤ limite da origem (+ suplementação) e, no terminal, trecho ≤ 4% (A.5.8).

    As duas verificações são independentes. Valor = queda acumulada (%).
    """
    sup = suplementacao(origem, comprimento_linha_principal_m, tlim)
    limite_total = tlim["limite_total_por_origem"][origem.value]["limite"] + sup
    total = queda_montante_pct + queda_trecho_pct
    avisos: list[Mensagem] = []
    if total > limite_total:
        avisos.append(Mensagem(Nivel.ERRO, f"queda acumulada {total:.2f}% > {limite_total:g}% (origem "
                                           f"{origem.value}{', com suplementação' if sup else ''})",
                               "NBR 5410:2004, 6.2.7.1",
                               sugestao="reduza a queda deste trecho (seção maior, trecho mais curto) ou a dos "
                                        "alimentadores a montante"))
    if terminal and queda_trecho_pct > tlim["limite_circuito_terminal"]:
        avisos.append(Mensagem(Nivel.ERRO, f"queda no circuito terminal {queda_trecho_pct:.2f}% > "
                                           f"{tlim['limite_circuito_terminal']}%", "NBR 5410:2004, 6.2.7.2",
                               sugestao="seção maior ou trecho mais curto"))
    memoria = {"queda_montante_pct": queda_montante_pct, "queda_trecho_pct": queda_trecho_pct, "queda_total_pct": total,
               "limite_origem_pct": tlim["limite_total_por_origem"][origem.value]["limite"], "suplementacao_pct": sup,
               "limite_total_pct": limite_total, "comprimento_linha_principal_m": comprimento_linha_principal_m,
               "terminal": terminal, "limite_terminal_pct": tlim["limite_circuito_terminal"] if terminal else None}
    return ResultadoCriterio(total, "queda_de_tensao_acumulada", "NBR 5410:2004, 6.2.7.1 e 6.2.7.2", None, memoria,
                             not avisos, tuple(avisos))


@dataclass(frozen=True)
class QuedaNoQuadro:
    queda_acumulada_pct: float          # nos terminais do quadro (fim do alimentador)
    comprimento_linha_principal_m: float  # soma dos alimentadores da origem até o quadro
    caminho: tuple[str, ...]


def quedas_nos_quadros(projeto: Projeto, queda_alimentador_pct: dict[str, float]) -> dict[str, QuedaNoQuadro]:
    """Propaga a queda pela árvore de quadros, da origem para jusante (A.5.8)."""
    resultado: dict[str, QuedaNoQuadro] = {}
    for ident in reversed(projeto.ordem_de_calculo()):   # raízes primeiro
        q = projeto.quadro(ident)
        trecho = queda_alimentador_pct[ident]
        if q.quadro_montante is None:
            base, comprimento, caminho = q.queda_acumulada_montante_pct or 0.0, 0.0, ()
        else:
            m = resultado[q.quadro_montante]
            base, comprimento, caminho = m.queda_acumulada_pct, m.comprimento_linha_principal_m, m.caminho
        resultado[ident] = QuedaNoQuadro(base + trecho, comprimento + q.alimentador.comprimento_m, caminho + (ident,))
    return resultado
