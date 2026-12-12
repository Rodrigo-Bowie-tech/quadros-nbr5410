"""Curto-circuito — NBR 5410:2004, 5.3.5 e 6.4.3.1.2; Anexo A, A.7.

- Equação adiabática com K e β (IEC 60949), não a tabela de k (A.7.1–A.7.2).
- Corrente de curto pela soma vetorial das impedâncias (A.7.3): fonte (transformador, impedância a
  montante ou I_cc presumida) + cabo.
- Quando só o módulo da impedância da fonte é conhecido (sem perdas no cobre do trafo, ou I_cc presumida),
  o programa não presume o ângulo: usa o caso desfavorável de cada verificação — fonte puramente reativa
  para a I_cc máxima, soma de módulos para a I_cc mínima.
- Duas verificações (A.7.4): solicitação térmica com a I_cc máxima no início do trecho e atuação da
  proteção com a I_cc mínima no fim. Se a mínima não alcança o disparo magnético garantido, a proteção cai
  na curva térmica: o programa refaz a térmica com t = 5 s (limite de 5.3.5.5.2) — realimentação automática.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from quadros.modelos import CurvaDisparo, Isolacao, LinhaEletrica, SistemaTensao, TipoDispositivo, Transformador
from quadros.nucleo.condutor import TabelasCondutor, reatancia, resistencia_ca, temperatura_operacao
from quadros.nucleo.resultado import ErroEntrada, Mensagem, Nivel, ResultadoCriterio

ITEM_CURTO = "NBR 5410:2004, 5.3.5.5.2 (I²t ≤ k²S²)"
ITEM_CURTO_PE = "NBR 5410:2004, 6.4.3.1.2"


# ----------------------------------------------------------------------------------- fonte

@dataclass(frozen=True)
class ImpedanciaFonte:
    """Impedância a montante do início do trecho, por fase (curto trifásico) e de laço (fase-neutro/terra), em Ω."""
    r_fase_ohm: float
    x_fase_ohm: float
    r_laco_ohm: float
    x_laco_ohm: float
    angulo_conhecido: bool
    origem: str

    def somar_trecho(self, r_fase: float, x_fase: float, r_laco: float, x_laco: float, descricao: str
                     ) -> "ImpedanciaFonte":
        """Fonte no fim de um trecho (para o quadro a jusante). Valores do trecho em Ω (já × comprimento)."""
        return replace(self, r_fase_ohm=self.r_fase_ohm + r_fase, x_fase_ohm=self.x_fase_ohm + x_fase,
                       r_laco_ohm=self.r_laco_ohm + r_laco, x_laco_ohm=self.x_laco_ohm + x_laco,
                       origem=f"{self.origem} + {descricao}")


def fonte_transformador(trafo: Transformador, sistema: SistemaTensao) -> tuple[ImpedanciaFonte, list[Mensagem]]:
    """|Z_t| = Z% × V² / S ; R_t = P_cu × V² / S² ; X_t = √(Z_t² − R_t²)  (A.7.3). Rede de MT infinita."""
    v = sistema.tensao_linha
    s_va = trafo.potencia_kva * 1000
    z = trafo.impedancia_pct / 100 * v ** 2 / s_va
    avisos = [Mensagem(Nivel.INFO, "impedância da rede de média tensão desprezada (fonte infinita a montante do "
                                   "transformador): conservador para a I_cc máxima")]
    if trafo.perdas_cobre_w is None:
        avisos.append(Mensagem(Nivel.INFO, "perdas no cobre do transformador não informadas: só |Z_t| é conhecida; "
                                           "usados os casos desfavoráveis (reativa pura para a I_cc máxima, soma de "
                                           "módulos para a mínima)"))
        return ImpedanciaFonte(0.0, z, 0.0, z, False, f"transformador {trafo.potencia_kva:g} kVA, Z = "
                                                      f"{trafo.impedancia_pct:g}% (só |Z|)"), avisos
    r = trafo.perdas_cobre_w * v ** 2 / s_va ** 2
    if r >= z:
        raise ErroEntrada(f"perdas no cobre ({trafo.perdas_cobre_w:g} W) incompatíveis com Z = {trafo.impedancia_pct:g}%")
    x = math.sqrt(z ** 2 - r ** 2)
    return ImpedanciaFonte(r, x, r, x, True, f"transformador {trafo.potencia_kva:g} kVA, Z = {trafo.impedancia_pct:g}%, "
                                             f"P_cu = {trafo.perdas_cobre_w:g} W"), avisos


def fonte_icc_presumida(icc_ka: float, sistema: SistemaTensao) -> tuple[ImpedanciaFonte, list[Mensagem]]:
    z = sistema.tensao_linha / (math.sqrt(3) * icc_ka * 1000)
    return (ImpedanciaFonte(0.0, z, 0.0, z, False, f"I_cc presumida de {icc_ka:g} kA no início do trecho"),
            [Mensagem(Nivel.INFO, f"I_cc presumida de {icc_ka:g} kA informada: só o módulo da impedância da fonte é "
                                  "conhecido; laço fase-terra a montante tomado igual à impedância de fase")])


def fonte_da_linha(linha: LinhaEletrica, sistema: SistemaTensao, transformador: Transformador | None = None
                   ) -> tuple[ImpedanciaFonte | None, list[Mensagem]]:
    """Prioridade: impedância a montante informada > I_cc presumida > transformador do projeto > desconhecida."""
    z_m = getattr(linha, "impedancia_montante_ohm", None)
    if z_m is not None:
        r, x = z_m
        return (ImpedanciaFonte(r, x, r, x, True, "impedância a montante informada"),
                [Mensagem(Nivel.INFO, "impedância a montante informada usada também no laço fase-terra")])
    icc = getattr(linha, "icc_presumida_ka", None)
    if icc is not None:
        return fonte_icc_presumida(icc, sistema)
    if transformador is not None:
        return fonte_transformador(transformador, sistema)
    return None, [Mensagem(Nivel.INFO, "I_cc não informada (sem transformador, I_cc presumida ou impedância a "
                                       "montante): curto-circuito não verificado")]


def _modulo(r_fonte: float, x_fonte: float, r: float, x: float, angulo_conhecido: bool, para_minimo: bool) -> float:
    if angulo_conhecido or not para_minimo:
        return math.hypot(r_fonte + r, x_fonte + x)
    return math.hypot(r_fonte, x_fonte) + math.hypot(r, x)


# ----------------------------------------------------------------------------------- correntes

@dataclass(frozen=True)
class Condutores:
    """R e X (Ω/km, já divididos pelo paralelo) de fase, neutro e PE, nas temperaturas de cálculo."""
    r_fase: float
    x_fase: float
    r_neutro: float | None
    r_pe: float | None
    x_retorno: float
    memoria: dict[str, Any]


def condutores(linha: LinhaEletrica, *, secao_fase: float, secao_neutro: float | None, secao_pe: float | None,
               tab: TabelasCondutor, temperatura_pe_c: float | None = None) -> Condutores:
    """Fase e neutro na θ_op da isolação; PE na θ_op se enfeixado, senão na temperatura ambiente (A.8)."""
    trr = tab.resistencia_reatancia
    theta = temperatura_operacao(linha.isolacao, tab.temperaturas)
    n = linha.condutores_paralelo
    r_f, _, _ = resistencia_ca(secao_fase, theta, trr)
    x, origem_x, _ = reatancia(linha, trr)
    r_n = resistencia_ca(secao_neutro, theta, trr)[0] / n if secao_neutro else None
    theta_pe = temperatura_pe_c if temperatura_pe_c is not None else (
        theta if linha.pe_enfeixado else linha.temperatura_ambiente_c)
    r_pe = resistencia_ca(secao_pe, theta_pe, trr)[0] / n if secao_pe else None
    memoria = {"theta_fase_c": theta, "theta_pe_c": theta_pe, "R_fase_ohm_km": r_f / n, "R_neutro_ohm_km": r_n,
               "R_pe_ohm_km": r_pe, "X_ohm_km": x / n, "origem_X": origem_x, "condutores_paralelo": n}
    return Condutores(r_f / n, x / n, r_n, r_pe, x / n, memoria)


def correntes_curto(fonte: ImpedanciaFonte, sistema: SistemaTensao, comprimento_m: float, c: Condutores,
                    polos: int = 3) -> dict[str, Any]:
    """I_cc trifásica no início (máxima) e no fim; bifásica, fase-neutro e fase-terra no fim (mínimas)."""
    l_km = comprimento_m / 1000
    v_l, v_f = sistema.tensao_linha, sistema.tensao_fase
    ang = fonte.angulo_conhecido
    z3_ini = _modulo(fonte.r_fase_ohm, fonte.x_fase_ohm, 0, 0, ang, False)
    z3_fim = _modulo(fonte.r_fase_ohm, fonte.x_fase_ohm, l_km * c.r_fase, l_km * c.x_fase, ang, True)
    res: dict[str, Any] = {"Icc3_inicio_a": v_l / (math.sqrt(3) * z3_ini), "Icc3_fim_a": v_l / (math.sqrt(3) * z3_fim)}
    res["Icc2_fim_a"] = math.sqrt(3) / 2 * res["Icc3_fim_a"]
    res["Ift_inicio_a"] = v_f / _modulo(fonte.r_laco_ohm, fonte.x_laco_ohm, 0, 0, ang, False)
    minimas = {"bifásica": res["Icc2_fim_a"]} if polos >= 2 else {}
    for nome, r_ret in (("fase-neutro", c.r_neutro), ("fase-terra", c.r_pe)):
        chave = "Ifn_fim_a" if nome == "fase-neutro" else "Ift_fim_a"
        if r_ret is None:
            res[chave] = None
            continue
        z = _modulo(fonte.r_laco_ohm, fonte.x_laco_ohm, l_km * (c.r_fase + r_ret), l_km * (c.x_fase + c.x_retorno),
                    ang, True)
        res[chave] = v_f / z
        minimas[nome] = res[chave]
    tipo = min(minimas, key=minimas.get) if minimas else None
    res.update({"Icc_min_a": minimas.get(tipo), "Icc_min_tipo": tipo, "Icc_max_a": res["Icc3_inicio_a"],
                "fonte": fonte.origem, "angulo_fonte_conhecido": ang})
    return res


# ----------------------------------------------------------------------------------- fator k

def fator_k(theta_i: float, theta_f: float, cc: dict[str, Any], material: str = "cobre") -> float:
    """k = K √ln[(θ_f + β)/(θ_i + β)]  (A.7.2)."""
    m = cc["constantes_material"][material]
    return m["K"] * math.sqrt(math.log((theta_f + m["beta_c"]) / (theta_i + m["beta_c"])))


def _chave_isolacao(isolacao: Isolacao, secao: float, cc: dict[str, Any]) -> str:
    if isolacao == Isolacao.EPR_XLPE:
        return "EPR/XLPE"
    return "PVC_ate_300" if secao <= 300 else "PVC_acima_300"


def temperaturas_fase(isolacao: Isolacao, secao: float, cc: dict[str, Any]) -> tuple[float, float]:
    t = cc["temperaturas_c"][_chave_isolacao(isolacao, secao, cc)]
    return t["inicial_fase"], t["final"]


def temperaturas_pe(isolacao: Isolacao, secao_pe: float, enfeixado: bool, cc: dict[str, Any]) -> tuple[float, float]:
    """PE enfeixado: θ_i = θ_op (Tabela 55); isolado, não enfeixado: θ_i = 30 °C (Tabela 53)."""
    theta_i, theta_f = temperaturas_fase(isolacao, secao_pe, cc)
    if not enfeixado:
        theta_i = cc["temperaturas_c"]["pe_isolado_nao_enfeixado_inicial"]
    return theta_i, theta_f


def secao_adiabatica(corrente_a: float, tempo_s: float, k: float) -> float:
    """S = I √t / k  (mm²)."""
    return corrente_a * math.sqrt(tempo_s) / k


# ----------------------------------------------------------------------------------- disparo magnético

def disparo_magnetico(linha: LinhaEletrica, corrente_nominal_a: float, tdisp: dict[str, Any]
                      ) -> tuple[float | None, str]:
    """Corrente que garante o disparo instantâneo (A), ou None se depende de curva/ajuste não informado."""
    if linha.dispositivo == TipoDispositivo.DISJUNTOR_NBR_NM_60898:
        curva = linha.curva or CurvaDisparo.C
        faixa = tdisp["dispositivos"][linha.dispositivo.value]["curvas_disparo_magnetico"][curva.value]
        return faixa[1] * corrente_nominal_a, f"curva {curva.value}: {faixa[0]} a {faixa[1]} × I_n (garantido em {faixa[1]} × I_n)"
    if linha.dispositivo == TipoDispositivo.DISJUNTOR_IEC_60947_2:
        if linha.disparo_magnetico_multiplo is None:
            return None, "disjuntor em caixa moldada sem ajuste do disparo magnético informado"
        return (linha.disparo_magnetico_multiplo * corrente_nominal_a,
                f"ajuste do disparo magnético em {linha.disparo_magnetico_multiplo:g} × I_n")
    return None, "fusível gG: atuação depende da curva tempo-corrente do fabricante"


# ----------------------------------------------------------------------------------- verificação

def _verificacao_termica(*, condutor: str, item: str, secao: float | None, k: float, i_max: float | None,
                         i_min: float | None, tempo_s: float | None, i_mag: float | None, origem_mag: str,
                         tempo_maximo: float, comercial) -> ResultadoCriterio:
    avisos: list[Mensagem] = []
    exigencias: list[tuple[float, str]] = []
    memoria: dict[str, Any] = {"condutor": condutor, "k": k, "I_cc_max_a": i_max, "I_cc_min_a": i_min,
                               "tempo_informado_s": tempo_s, "I_magnetico_garantido_a": i_mag,
                               "disparo": origem_mag, "secao_mm2": secao, "formula": "S ≥ I √t / k"}
    if tempo_s is not None and i_max is not None:
        s1 = secao_adiabatica(i_max, tempo_s, k)
        exigencias.append((s1, f"I_cc máx {i_max:.0f} A em {tempo_s:g} s"))
        memoria["S_min_Icc_max_mm2"] = s1
    else:
        avisos.append(Mensagem(Nivel.INFO, f"{condutor}: tempo de atuação da proteção para a I_cc máxima não informado "
                                           "— solicitação térmica com a I_cc máxima não verificada"))
    if i_mag is None:
        avisos.append(Mensagem(Nivel.INFO, f"{condutor}: {origem_mag} — atuação para a I_cc mínima não verificada"))
    elif i_min is not None and i_min < i_mag:
        s2 = secao_adiabatica(i_min, tempo_maximo, k)
        exigencias.append((s2, f"I_cc mín {i_min:.0f} A na curva térmica, t = {tempo_maximo:g} s"))
        memoria["S_min_curva_termica_mm2"] = s2
        avisos.append(Mensagem(Nivel.AVISO, f"{condutor}: I_cc mínima no fim do trecho ({i_min:.0f} A) não alcança o "
                                            f"disparo magnético garantido ({i_mag:.0f} A, {origem_mag}): a proteção "
                                            f"atua na curva térmica; verificação térmica refeita com t = "
                                            f"{tempo_maximo:g} s", "Anexo A, A.7.4"))
    if not exigencias:
        return ResultadoCriterio(None, f"curto_circuito_{condutor}", item, None, memoria, True, tuple(avisos),
                                 verificado=False)
    s_min, motivo = max(exigencias)
    memoria.update({"S_min_mm2": s_min, "motivo": motivo, "S_min_comercial_mm2": comercial(s_min)})
    aprovado = secao is None or secao >= s_min
    if not aprovado:
        prox = comercial(s_min)
        alvo = f"{prox:g} mm²" if prox is not None else f"≥ {s_min:.1f} mm²"
        avisos.append(Mensagem(Nivel.ERRO, f"{condutor}: seção {secao:g} mm² < {s_min:.1f} mm² exigidos pelo curto "
                                           f"({motivo})", item,
                               sugestao=f"{'PE' if condutor == 'pe' else 'seção'} de {alvo} ou dispositivo que atue "
                                        "mais rápido (menor tempo de interrupção ou limitador de corrente)"))
    return ResultadoCriterio(s_min, f"curto_circuito_{condutor}", item, None, memoria, aprovado, tuple(avisos))


def verificar_curto_circuito(linha: LinhaEletrica, *, sistema: SistemaTensao, fonte: ImpedanciaFonte | None,
                             polos: int, secao_fase: float, secao_neutro: float | None, secao_pe: float | None,
                             corrente_nominal_a: float, cc: dict[str, Any], tdisp: dict[str, Any],
                             tab: TabelasCondutor, secoes: list[float]) -> tuple[ResultadoCriterio, ResultadoCriterio]:
    """Solicitação térmica do condutor de fase e do PE (A.7.1, A.7.4, A.7.5). Valor = seção mínima exigida."""
    def comercial(s):
        return next((x for x in secoes if x >= s), None)

    if fonte is None:
        aviso = Mensagem(Nivel.INFO, "I_cc não informada: curto-circuito não verificado")
        nao = ResultadoCriterio(None, "curto_circuito_fase", ITEM_CURTO, None, {}, True, (aviso,), verificado=False)
        return nao, replace(nao, criterio="curto_circuito_pe", item_norma=ITEM_CURTO_PE)

    c = condutores(linha, secao_fase=secao_fase, secao_neutro=secao_neutro, secao_pe=secao_pe, tab=tab)
    correntes = correntes_curto(fonte, sistema, linha.comprimento_m, c, polos)
    i_mag, origem_mag = disparo_magnetico(linha, corrente_nominal_a, tdisp)
    t_max = cc["tempo_maximo_s"]

    ti, tf = temperaturas_fase(linha.isolacao, secao_fase, cc)
    k_f = fator_k(ti, tf, cc)
    fase = _verificacao_termica(condutor="fase", item=ITEM_CURTO, secao=secao_fase, k=k_f,
                                i_max=correntes["Icc_max_a"], i_min=correntes["Icc_min_a"],
                                tempo_s=linha.tempo_atuacao_s, i_mag=i_mag, origem_mag=origem_mag,
                                tempo_maximo=t_max, comercial=comercial)
    fase = replace(fase, memoria={**fase.memoria, "theta_i_c": ti, "theta_f_c": tf, "correntes": correntes,
                                  "condutores": c.memoria})

    if secao_pe is None:
        pe = ResultadoCriterio(None, "curto_circuito_pe", ITEM_CURTO_PE, None, {"correntes": correntes}, True,
                               (Mensagem(Nivel.INFO, "seção do PE não definida: solicitação térmica do PE não "
                                                     "verificada"),), verificado=False)
    else:
        ti_pe, tf_pe = temperaturas_pe(linha.isolacao, secao_pe, linha.pe_enfeixado, cc)
        k_pe = fator_k(ti_pe, tf_pe, cc)
        pe = _verificacao_termica(condutor="PE", item=ITEM_CURTO_PE, secao=secao_pe, k=k_pe,
                                  i_max=correntes["Ift_inicio_a"], i_min=correntes["Ift_fim_a"],
                                  tempo_s=linha.tempo_atuacao_s, i_mag=i_mag, origem_mag=origem_mag,
                                  tempo_maximo=t_max, comercial=comercial)
        pe = replace(pe, memoria={**pe.memoria, "theta_i_c": ti_pe, "theta_f_c": tf_pe, "pe_enfeixado": linha.pe_enfeixado,
                                  "correntes": correntes})
    return fase, pe
