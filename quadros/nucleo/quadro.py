"""Quadro — demanda, balanceamento de fases e barramento (roteiro 6.10 e 6.11; Anexo A, A.2.4).

- Demanda: S_demandada = (S_instalada + S_reserva) × FD_geral / F_diversidade, com S_instalada pela soma
  vetorial das potências de projeto dos circuitos (P e Q, já com o FD de cada circuito).
- Balanceamento: avalia a distribuição informada e sugere outra pelo algoritmo guloso (monofásicos em ordem
  decrescente na fase menos carregada; bi e trifásicos ficam nas fases marcadas). Não altera a entrada.
- Barramento: menor barra do catálogo cuja capacidade atende a corrente do disjuntor geral.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from quadros.modelos import Circuito, ConfiguracaoProjeto, Quadro, SistemaTensao
from quadros.nucleo.potencia import Potencias
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio

ITEM_DEMANDA = "Anexo A, A.2.4 (critério de projeto)"
FASES = ("A", "B", "C")


@dataclass(frozen=True)
class CargaCircuito:
    """O que o quadro precisa de cada circuito: número, fases marcadas e potência de projeto."""
    numero: int
    fases: tuple[str, ...]
    potencia: Potencias
    reserva_sem_carga: bool = False


def demanda_quadro(quadro: Quadro, cargas: Sequence[CargaCircuito], sistema: SistemaTensao) -> ResultadoCriterio:
    """Valor = S demandada (VA). A reserva entra com o FP resultante do quadro (premissa registrada)."""
    instalada = sum((c.potencia for c in cargas), Potencias(0.0, 0.0))
    n_reserva = sum(1 for c in cargas if c.reserva_sem_carga)
    fp = instalada.fator_potencia if instalada.aparente_va > 0 else 1.0
    s_reserva = quadro.reserva_va_total if quadro.reserva_va_total is not None else (
        n_reserva * quadro.reserva_va_por_circuito)
    reserva = Potencias.de_aparente(s_reserva, fp)
    total = instalada + reserva
    fator = quadro.fator_demanda_geral / quadro.fator_diversidade
    demandada = total.escalar(fator)
    avisos = []
    if quadro.reserva_va_total is not None:
        avisos.append(Mensagem(Nivel.INFO, f"carga reserva global de {quadro.reserva_va_total:g} VA informada para o "
                                           f"quadro, somada com o FP do quadro ({fp:.3f})", "roteiro 6.11"))
    elif n_reserva:
        avisos.append(Mensagem(Nivel.INFO, f"{n_reserva} circuito(s) reserva × {quadro.reserva_va_por_circuito:g} VA "
                                           f"somados com o FP do quadro ({fp:.3f})", "roteiro 6.11"))
    memoria = {
        "P_instalada_w": instalada.ativa_w, "Q_instalada_var": instalada.reativa_var,
        "S_instalada_va": instalada.aparente_va, "n_reservas": n_reserva, "S_reserva_va": reserva.aparente_va,
        "fator_demanda_geral": quadro.fator_demanda_geral, "fator_diversidade": quadro.fator_diversidade,
        "P_demandada_w": demandada.ativa_w, "Q_demandada_var": demandada.reativa_var,
        "S_demandada_va": demandada.aparente_va, "FP": demandada.fator_potencia,
        "I_equilibrada_a": demandada.aparente_va / (math.sqrt(3) * sistema.tensao_linha),
        "formula": "S_dem = (S_inst ⊕ S_res) × FD_geral / F_div ; I = S_dem / (√3 × V_linha)",
    }
    return ResultadoCriterio(demandada.aparente_va, "demanda_do_quadro", ITEM_DEMANDA, None, memoria, True,
                             tuple(avisos))


def cargas_por_fase(cargas: Sequence[CargaCircuito], atribuicao: dict[int, tuple[str, ...]] | None = None
                    ) -> dict[str, float]:
    """S (VA) por fase; circuito de n polos reparte S/n em cada fase marcada."""
    por_fase = dict.fromkeys(FASES, 0.0)
    for c in cargas:
        fases = (atribuicao or {}).get(c.numero, c.fases)
        for f in fases:
            por_fase[f] += c.potencia.aparente_va / len(fases)
    return por_fase


def desequilibrio_pct(por_fase: dict[str, float]) -> float | None:
    """100 × (S_max − S_min) / S_min (roteiro 6.10). None se alguma fase está vazia."""
    s_min, s_max = min(por_fase.values()), max(por_fase.values())
    return None if s_min <= 0 else 100 * (s_max - s_min) / s_min


def sugestao_gulosa(cargas: Sequence[CargaCircuito]) -> dict[int, tuple[str, ...]]:
    fixas = [c for c in cargas if len(c.fases) > 1]
    acumulado = cargas_por_fase(fixas)
    atribuicao = {c.numero: c.fases for c in fixas}
    for c in sorted((c for c in cargas if len(c.fases) == 1 and c.potencia.aparente_va > 0), key=lambda c: (-c.potencia.aparente_va, c.numero)):
        fase = min(FASES, key=lambda f: (acumulado[f], f))
        acumulado[fase] += c.potencia.aparente_va
        atribuicao[c.numero] = (fase,)
    return atribuicao


def balanceamento(cargas: Sequence[CargaCircuito], config: ConfiguracaoProjeto) -> ResultadoCriterio:
    """Valor = desequilíbrio (%) da distribuição informada."""
    atual = cargas_por_fase(cargas)
    deseq = desequilibrio_pct(atual)
    sugestao = sugestao_gulosa(cargas)
    por_fase_sugerida = cargas_por_fase(cargas, sugestao)
    deseq_sugerido = desequilibrio_pct(por_fase_sugerida)
    fases_atuais = {c.numero: c.fases for c in cargas}
    mudancas = {n: f[0] for n, f in sugestao.items() if len(f) == 1 and fases_atuais[n] != f}
    avisos: list[Mensagem] = []
    meta = config.desequilibrio_max_pct
    if deseq is None:
        avisos.append(Mensagem(Nivel.AVISO, "há fase sem carga: desequilíbrio indefinido"))
    elif deseq > meta:
        texto = f"desequilíbrio de {deseq:.1f}% acima da meta de projeto de {meta:g}%"
        if mudancas and deseq_sugerido is not None and deseq_sugerido < deseq:
            texto += (f"; redistribuindo {len(mudancas)} circuito(s) monofásico(s) cai para {deseq_sugerido:.1f}% "
                      f"(circuitos → fase: {', '.join(f'{n}→{f}' for n, f in sorted(mudancas.items()))})")
        avisos.append(Mensagem(Nivel.AVISO, texto))
    memoria = {"S_por_fase_va": atual, "desequilibrio_pct": deseq, "meta_projeto_pct": meta,
               "sugestao": {n: list(f) for n, f in sugestao.items()}, "S_por_fase_sugerida_va": por_fase_sugerida,
               "desequilibrio_sugerido_pct": deseq_sugerido, "mudancas_sugeridas": mudancas,
               "formula": "desequilíbrio = 100 × (S_max − S_min) / S_min"}
    return ResultadoCriterio(deseq, "balanceamento_de_fases", "roteiro 6.10 (critério de projeto)", None, memoria,
                             True, tuple(avisos))


def corrente_alimentador(demanda: ResultadoCriterio, fases: ResultadoCriterio, sistema: SistemaTensao,
                         config: ConfiguracaoProjeto) -> tuple[float, dict[str, Any]]:
    """I_b do alimentador. A fase mais carregada leva o fator de demanda/diversidade do quadro."""
    i_eq = demanda.memoria["I_equilibrada_a"]
    s_inst = demanda.memoria["S_instalada_va"]
    fator = demanda.memoria["fator_demanda_geral"] / demanda.memoria["fator_diversidade"]
    s_max = max(fases.memoria["S_por_fase_va"].values())
    # a reserva é repartida igualmente entre as fases
    s_res_fase = demanda.memoria["S_reserva_va"] / 3
    i_fase = (s_max + s_res_fase) * fator / sistema.tensao_fase
    escolha = i_eq if config.corrente_alimentador == "equilibrada" else max(i_eq, i_fase)
    return escolha, {"I_equilibrada_a": i_eq, "I_fase_mais_carregada_a": i_fase, "criterio": config.corrente_alimentador,
                     "S_instalada_va": s_inst}


def selecionar_barramento(corrente_a: float, barramentos: dict[str, Any], configuracao: str) -> ResultadoCriterio:
    """Menor capacidade do catálogo ≥ corrente (A). Valor = capacidade (A); dimensão na memória."""
    suspeitas = {s["linha"] for s in barramentos["suspeitos"]}
    candidatos = sorted((it for it in barramentos["itens"] if it["capacidade_a"][configuracao] >= corrente_a),
                        key=lambda it: (it["capacidade_a"][configuracao], it["linha_planilha"]))
    fonte = f"{barramentos['titulo']} — catálogo ({barramentos['fonte']['planilha']})"
    if not candidatos:
        return ResultadoCriterio(None, "barramento", fonte, None, {"corrente_a": corrente_a, "configuracao": configuracao},
                                 False, (Mensagem(Nivel.ERRO, f"nenhuma barra '{configuracao}' do catálogo conduz "
                                                              f"{corrente_a:g} A",
                                                  sugestao="mais barras por fase (configuração do barramento) ou "
                                                           "barramento de catálogo do fabricante"),))
    escolhida = candidatos[0]
    avisos = [Mensagem(Nivel.INFO, "capacidade de catálogo sem fabricante identificado: confirme com o montador do "
                                   "quadro (ensaio de elevação de temperatura, NBR IEC 61439)")]
    if escolhida["linha_planilha"] in suspeitas:
        avisos.append(Mensagem(Nivel.AVISO, f"barra {escolhida['dimensao_mm']} mm vem de linha suspeita da tabela "
                                            f"(linha {escolhida['linha_planilha']} da planilha): confira o valor"))
    memoria = {"corrente_a": corrente_a, "configuracao": configuracao, "dimensao_mm": escolhida["dimensao_mm"],
               "dimensao_pol": escolhida["dimensao_pol"], "capacidade_a": escolhida["capacidade_a"][configuracao]}
    return ResultadoCriterio(escolhida["capacidade_a"][configuracao], "barramento", fonte, None, memoria, True,
                             tuple(avisos))


def carga_do_circuito(circuito: Circuito, potencia: Potencias) -> CargaCircuito:
    return CargaCircuito(circuito.numero, tuple(circuito.fases), potencia,
                         reserva_sem_carga=circuito.reserva and potencia.aparente_va == 0)
