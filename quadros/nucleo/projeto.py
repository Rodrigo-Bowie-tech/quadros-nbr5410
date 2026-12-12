"""Cálculo do projeto inteiro: árvore de quadros (Fase 7).

1. De jusante para a origem: potência de cada circuito (o que alimenta um quadro recebe a demanda dele),
   demanda e balanceamento de cada quadro.
2. Da origem para jusante: alimentador de cada quadro (os mesmos critérios dos circuitos, 0,6/1 kV), fonte e
   queda no barramento, barramento, e então os circuitos terminais.

O alimentador de um quadro a jusante e o circuito do quadro montante que o alimenta são a mesma linha física.
Os dados da linha vêm de `Quadro.alimentador`; o circuito do montante mostra o resultado desse alimentador.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from quadros.modelos import Projeto, Quadro, TipoCarga
from quadros.nucleo.curto_circuito import fonte_da_linha
from quadros.nucleo.dimensionamento import Contexto, ResultadoLinha, Tabelas, dimensionar_linha
from quadros.nucleo.potencia import Potencias, calcular_circuito, corrente_projeto, potencias_de_projeto
from quadros.nucleo.quadro import (balanceamento, carga_do_circuito, corrente_alimentador, demanda_quadro,
                                   selecionar_barramento)
from quadros.nucleo.resultado import Mensagem, Nivel, ResultadoCriterio


@dataclass
class ResultadoQuadro:
    identificacao: str
    demanda: ResultadoCriterio
    balanceamento: ResultadoCriterio
    potencias_circuitos: dict[int, ResultadoCriterio]
    corrente_alimentador_a: float
    corrente_memoria: dict
    alimentador: ResultadoLinha | None = None
    barramento: ResultadoCriterio | None = None
    circuitos: dict[int, ResultadoLinha] = field(default_factory=dict)
    queda_no_barramento_pct: float | None = None
    comprimento_principal_m: float = 0.0
    icc3_barramento_a: float | None = None
    mensagens_quadro: list[Mensagem] = field(default_factory=list)

    @property
    def mensagens(self) -> list[Mensagem]:
        return ([*self.demanda.avisos, *self.balanceamento.avisos, *(self.barramento.avisos if self.barramento else ()),
                 *self.mensagens_quadro])

    @property
    def status(self) -> str:
        linhas = [self.alimentador, *self.circuitos.values()]
        niveis = {m.nivel for m in self.mensagens} | {Nivel[r.status] for r in linhas if r and r.status != "OK"}
        return "ERRO" if Nivel.ERRO in niveis else "AVISO" if Nivel.AVISO in niveis else "OK"


@dataclass
class ResultadoProjeto:
    nome: str
    quadros: dict[str, ResultadoQuadro]
    ordem: list[str]

    @property
    def status(self) -> str:
        s = {q.status for q in self.quadros.values()}
        return "ERRO" if "ERRO" in s else "AVISO" if "AVISO" in s else "OK"


def _potencias_do_quadro(projeto: Projeto, q: Quadro, demandas: dict[str, Potencias]):
    cfg = projeto.configuracao
    potencias, correntes, cargas = {}, {}, []
    for c in q.circuitos:
        jusante = demandas.get(c.quadro_alimentado) if c.quadro_alimentado else None
        pot, corr = calcular_circuito(c, q.sistema_tensao, tolerancia_tensao_pct=cfg.tolerancia_tensao_carga_pct,
                                      potencia_quadro_jusante=jusante)
        potencias[c.numero], correntes[c.numero] = pot, corr
        cargas.append(carga_do_circuito(c, potencias_de_projeto(pot)))
    return potencias, correntes, cargas


def calcular_projeto(projeto: Projeto, tab: Tabelas) -> ResultadoProjeto:
    cfg = projeto.configuracao
    resultados: dict[str, ResultadoQuadro] = {}
    demandas: dict[str, Potencias] = {}
    correntes_circ: dict[str, dict] = {}

    # 1. jusante → origem
    for ident in projeto.ordem_de_calculo():
        q = projeto.quadro(ident)
        potencias, correntes, cargas = _potencias_do_quadro(projeto, q, demandas)
        dem = demanda_quadro(q, cargas, q.sistema_tensao)
        bal = balanceamento(cargas, cfg)
        demandas[ident] = Potencias(dem.memoria["P_demandada_w"], dem.memoria["Q_demandada_var"])
        i_alim, mem = corrente_alimentador(dem, bal, q.sistema_tensao, cfg)
        resultados[ident] = ResultadoQuadro(ident, dem, bal, potencias, i_alim, mem)
        correntes_circ[ident] = correntes

    # circuito do montante que alimenta cada quadro (para I_b, FD e polos do alimentador)
    alimentado_por = {c.quadro_alimentado: (q, c) for q in projeto.quadros for c in q.circuitos if c.quadro_alimentado}

    # 2. origem → jusante
    for ident in reversed(projeto.ordem_de_calculo()):
        q = projeto.quadro(ident)
        r = resultados[ident]
        alim = q.alimentador
        extra: list[Mensagem] = []
        if q.quadro_montante is None:
            fonte, msgs = fonte_da_linha(alim, q.sistema_tensao, projeto.transformador)
            queda_montante, comprimento_montante = q.queda_acumulada_montante_pct or 0.0, 0.0
            i_b, polos, tem_neutro = r.corrente_alimentador_a, 3, any(c.tem_neutro for c in q.circuitos)
        else:
            m = resultados[q.quadro_montante]
            q_m, circ_m = alimentado_por[ident]
            if alim.icc_presumida_ka is not None or alim.impedancia_montante_ohm is not None:
                fonte, msgs = fonte_da_linha(alim, q.sistema_tensao, None)
                msgs.append(Mensagem(Nivel.INFO, "fonte informada no alimentador usada no lugar da impedância "
                                                 f"propagada desde {q.quadro_montante}"))
            else:
                fonte = m.alimentador.fonte_no_fim if m.alimentador else None
                msgs = [] if fonte else [Mensagem(Nivel.INFO, f"impedância a montante de {q.quadro_montante} "
                                                              "desconhecida: curto-circuito não verificado")]
            queda_montante, comprimento_montante = m.queda_no_barramento_pct or 0.0, m.comprimento_principal_m
            polos, tem_neutro = circ_m.polos, circ_m.tem_neutro
            # trifásico: corrente do quadro (fase mais carregada) × FD do circuito do montante (se < 1, já avisado);
            # bi/monofásico: a corrente do próprio circuito do montante
            i_b = (r.corrente_alimentador_a * circ_m.fator_demanda if polos == 3
                   else correntes_circ[q_m.identificacao][circ_m.numero].valor)
            if abs(circ_m.comprimento_m - alim.comprimento_m) > 1e-9:
                extra.append(Mensagem(Nivel.AVISO, f"circuito {circ_m.numero} de {q_m.identificacao} tem "
                                                   f"{circ_m.comprimento_m:g} m e o alimentador de {ident} "
                                                   f"{alim.comprimento_m:g} m: usado o do alimentador"))
        ctx = Contexto(q.sistema_tensao, q.esquema_aterramento, projeto.origem_instalacao, fonte, queda_montante,
                       comprimento_montante + alim.comprimento_m)
        fp = r.demanda.memoria["FP"]
        res_alim = dimensionar_linha(
            alim, identificacao=f"{ident}-ALIM", descricao=f"alimentador de {ident}", polos=polos, tem_neutro=tem_neutro,
            tipos_carga=[TipoCarga.QUADRO], corrente_projeto_a=i_b, fator_potencia=fp, terminal=False, contexto=ctx,
            config=cfg, tab=tab, queda_admissivel_pct=min(alim.queda_admissivel_pct, cfg.queda_max_alimentador_pct))
        res_alim.mensagens_extra.extend(msgs + extra)
        r.alimentador = res_alim
        r.comprimento_principal_m = ctx.comprimento_principal_m
        r.queda_no_barramento_pct = queda_montante + (res_alim.queda_trecho_pct or 0.0)
        if res_alim.fonte_no_fim is not None:
            v = q.sistema_tensao.tensao_linha
            f_ = res_alim.fonte_no_fim
            r.icc3_barramento_a = v / (3 ** 0.5 * (f_.r_fase_ohm ** 2 + f_.x_fase_ohm ** 2) ** 0.5)
        i_bar = res_alim.protecao.valor if res_alim.protecao and res_alim.protecao.valor else i_b
        r.barramento = selecionar_barramento(i_bar, tab.barramentos, cfg.barramento_configuracao)
        r.mensagens_quadro.append(Mensagem(Nivel.INFO, "seletividade entre o disjuntor geral e os dos circuitos fora "
                                                       "do escopo desta versão"))

        ctx_terminal = Contexto(q.sistema_tensao, q.esquema_aterramento, projeto.origem_instalacao,
                                res_alim.fonte_no_fim, r.queda_no_barramento_pct, r.comprimento_principal_m)
        for c in q.circuitos:
            if c.quadro_alimentado:
                continue   # preenchido com o alimentador do quadro a jusante, abaixo
            corr = correntes_circ[ident][c.numero]
            pot = r.potencias_circuitos[c.numero]
            if corr.valor == 0:
                vazio = ResultadoLinha(str(c.numero), c.descricao, c.polos, c.tem_neutro, 0.0, 1.0)
                vazio.mensagens_extra.append(Mensagem(Nivel.INFO, "circuito reserva sem carga: não dimensionado"))
                r.circuitos[c.numero] = vazio
                continue
            res_c = dimensionar_linha(
                c, identificacao=str(c.numero), descricao=c.descricao, polos=c.polos, tem_neutro=c.tem_neutro,
                tipos_carga=[k.tipo for k in c.cargas], corrente_projeto_a=corr.valor,
                fator_potencia=pot.memoria["FP_resultante"], terminal=True, contexto=ctx_terminal, config=cfg,
                tab=tab, queda_admissivel_pct=min(c.queda_admissivel_pct, cfg.queda_max_circuito_pct))
            res_c.mensagens_extra.extend(pot.avisos)
            r.circuitos[c.numero] = res_c

    for jusante, (q_m, c) in alimentado_por.items():
        resultados[q_m.identificacao].circuitos[c.numero] = resultados[jusante].alimentador
    return ResultadoProjeto(projeto.nome, resultados, list(reversed(projeto.ordem_de_calculo())))


__all__ = ["ResultadoProjeto", "ResultadoQuadro", "calcular_projeto", "corrente_projeto"]
