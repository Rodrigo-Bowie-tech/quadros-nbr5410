"""Dimensionamento completo de uma linha (circuito terminal ou alimentador) — Fase 7.

Junta os critérios das Fases 3 a 6 e torna explícito o critério dominante (roteiro 13, regra 5):
1. proteção: I_n ≥ I_b;
2. seções exigidas: mínima (Tabela 47), ampacidade (com I_n), queda de tensão (limite que vale);
3. a partir da maior, sobe a seção enquanto o curto-circuito (térmica com realimentação) ou a proteção
   contra choques (circuito terminal em TN) exigirem — neutro e PE recalculados a cada passo;
4. verificações finais na seção adotada (inclusive sobrecarga e eletroduto) e margens (Anexo A, A.11).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from quadros.modelos import (ConfiguracaoProjeto, EsquemaAterramento, LinhaEletrica, OrigemInstalacao, SistemaTensao,
                             TipoCarga)
from quadros.nucleo.ampacidade import TabelasAmpacidade, dimensionar_ampacidade
from quadros.nucleo.condutor import TabelasCondutor
from quadros.nucleo.curto_circuito import ImpedanciaFonte, condutores, verificar_curto_circuito
from quadros.nucleo.eletroduto import cabos_do_circuito, ocupacao, raio_curvatura, trecho_e_curvas
from quadros.nucleo.neutro_pe import secao_neutro, secao_pe
from quadros.nucleo.protecao import piso_por_tipo, selecionar_corrente_nominal, serie_do_dispositivo
from quadros.nucleo.protecao_condutores import protecao_choque
from quadros.nucleo.queda_tensao import dimensionar_queda, limite_queda, queda_tensao, verificar_queda_acumulada
from quadros.nucleo.resultado import ErroEntrada, Mensagem, Nivel, ResultadoCriterio
from quadros.nucleo.secao_minima import secao_minima
from quadros.nucleo.sobrecarga import verificar_sobrecarga

ORDEM_DOMINANTE = ["capacidade_de_conducao", "queda_de_tensao", "curto_circuito", "protecao_choque", "secao_minima"]


@dataclass(frozen=True)
class Tabelas:
    ampacidade: TabelasAmpacidade
    condutor: TabelasCondutor
    criterios: dict[str, dict[str, Any]]
    limites_queda: dict[str, Any]
    disjuntores: dict[str, Any]
    barramentos: dict[str, Any]
    secoes: list[float]


@dataclass(frozen=True)
class Contexto:
    """O que a linha herda do ponto onde começa: sistema, esquema, fonte, queda e comprimento a montante."""
    sistema: SistemaTensao
    esquema: EsquemaAterramento
    origem: OrigemInstalacao
    fonte: ImpedanciaFonte | None
    queda_montante_pct: float
    comprimento_principal_m: float     # alimentadores da origem até o início desta linha


@dataclass
class ResultadoLinha:
    identificacao: str
    descricao: str
    polos: int
    tem_neutro: bool
    corrente_projeto_a: float
    fator_potencia: float
    protecao: ResultadoCriterio | None = None
    secao_fase: float | None = None
    secao_neutro: float | None = None
    secao_pe: float | None = None
    exigencias: dict[str, float | None] = field(default_factory=dict)
    dominante: str | None = None
    dominantes: list[str] = field(default_factory=list)
    criterios: dict[str, ResultadoCriterio] = field(default_factory=dict)
    margens: dict[str, Any] = field(default_factory=dict)
    mensagens_extra: list[Mensagem] = field(default_factory=list)
    queda_trecho_pct: float | None = None
    fonte_no_fim: ImpedanciaFonte | None = None
    condutores_paralelo: int = 1

    @property
    def mensagens(self) -> list[Mensagem]:
        vistas, saida = set(), []
        fontes = ([self.protecao] if self.protecao else []) + list(self.criterios.values())
        for m in [m for r in fontes for m in r.avisos] + self.mensagens_extra:
            if (m.nivel, m.texto) not in vistas:
                vistas.add((m.nivel, m.texto))
                saida.append(m)
        return saida

    @property
    def status(self) -> str:
        niveis = {m.nivel for m in self.mensagens}
        return "ERRO" if Nivel.ERRO in niveis else "AVISO" if Nivel.AVISO in niveis else "OK"

    @property
    def nao_verificados(self) -> list[str]:
        return [nome for nome, r in self.criterios.items() if not r.verificado]

    @property
    def descricao_cabos(self) -> str:
        return formatar_cabos(self.polos, self.secao_fase, self.secao_neutro, self.secao_pe, self.condutores_paralelo)


def _num(s: float) -> str:
    return format(s, "g").replace(".", ",")


def formatar_cabos(polos: int, fase: float | None, neutro: float | None, pe: float | None, paralelo: int = 1) -> str:
    """Roteiro 10.1: 3F#185mm²+N95mm²+T95mm² ; 2F#4mm²+T4mm² ; 1F#2,5mm²+N2,5mm²+T2,5mm²."""
    if fase is None:
        return "—"
    texto = f"{polos}F#{_num(fase)}mm²"
    if neutro:
        texto += f"+N{_num(neutro)}mm²"
    if pe:
        texto += f"+T{_num(pe)}mm²"
    return f"{paralelo}×({texto})" if paralelo > 1 else texto


def _comercial(secoes: list[float], s: float) -> float | None:
    return next((x for x in secoes if x >= s - 1e-9), None)


def _proxima(secoes: list[float], s: float) -> float | None:
    return next((x for x in secoes if x > s), None)


def dimensionar_linha(linha: LinhaEletrica, *, identificacao: str, descricao: str, polos: int, tem_neutro: bool,
                      tipos_carga: Iterable[TipoCarga], corrente_projeto_a: float, fator_potencia: float | None,
                      terminal: bool, contexto: Contexto, config: ConfiguracaoProjeto, tab: Tabelas,
                      queda_admissivel_pct: float) -> ResultadoLinha:
    fp = fator_potencia if fator_potencia is not None else 1.0
    tipos = list(tipos_carga)
    res = ResultadoLinha(identificacao, descricao, polos, tem_neutro, corrente_projeto_a, fp,
                         condutores_paralelo=linha.condutores_paralelo)
    crit = tab.criterios
    try:
        return _dimensionar(res, linha, tipos, terminal, contexto, config, tab, crit, queda_admissivel_pct)
    except ErroEntrada as e:
        res.mensagens_extra.append(Mensagem(Nivel.ERRO, f"dado de entrada: {e}",
                                            sugestao="corrija o dado indicado; o programa não presume valor fora "
                                                     "das tabelas"))
        return res


def _dimensionar(res: ResultadoLinha, linha: LinhaEletrica, tipos: list[TipoCarga], terminal: bool, ctx: Contexto,
                 config: ConfiguracaoProjeto, tab: Tabelas, crit: dict[str, Any], queda_pct: float) -> ResultadoLinha:
    secoes = tab.secoes
    i_b = res.corrente_projeto_a
    # 1. proteção
    serie, fonte_serie = serie_do_dispositivo(linha.dispositivo, tab.disjuntores, crit["tdisp"])
    res.protecao = selecionar_corrente_nominal(
        i_b, linha.dispositivo, serie, fonte_serie, corrente_imposta_a=linha.corrente_nominal_a,
        corrente_regulagem_a=linha.corrente_regulagem_a, piso_a=piso_por_tipo(tipos, config) if terminal else None,
        folga_piso_aviso_pct=config.folga_piso_disjuntor_aviso_pct)
    i_n = res.protecao.valor
    if i_n is None:
        return res

    # 2. seções exigidas pelos critérios que não dependem da seção adotada
    minima = secao_minima(tipos, crit["t47"])
    amp = dimensionar_ampacidade(linha, polos=res.polos, tem_neutro=res.tem_neutro, corrente_projeto_a=i_b,
                                 corrente_nominal_a=i_n, config=config, tab=tab.ampacidade)
    limite = limite_queda(queda_pct, terminal=terminal, queda_montante_pct=ctx.queda_montante_pct, origem=ctx.origem,
                          comprimento_linha_principal_m=ctx.comprimento_principal_m, tlim=tab.limites_queda)
    i_queda = i_b if config.corrente_queda == "projeto" else i_n
    queda = dimensionar_queda(linha, corrente_a=i_queda, polos=res.polos, sistema=ctx.sistema, fator_potencia=res.fator_potencia,
                              limite=limite, config=config, tab=tab.condutor, secoes=secoes)
    res.exigencias = {"secao_minima": minima.valor, "capacidade_de_conducao": amp.valor, "queda_de_tensao": queda.valor}
    res.criterios.update({"dimensionamento_ampacidade": amp, "dimensionamento_queda": queda})
    sem_solucao = [nome for nome, r in (("capacidade de condução", amp), ("queda de tensão", queda)) if r.valor is None]
    if sem_solucao:
        # nenhuma seção comercial atende: não se adota a menor das que sobraram, nem se verifica nela
        res.mensagens_extra.append(Mensagem(
            Nivel.ERRO, f"seção não adotada: nenhum condutor único até {secoes[-1]:g} mm² atende "
                        f"{' e '.join(sem_solucao)}; as demais verificações não foram feitas",
            sugestao=f"condutores em paralelo (informe condutores_paralelo e confirme o arranjo simétrico), "
                     f"outro método de instalação{' ou trecho mais curto' if queda.valor is None else ''}"))
        return res
    base = max(s for s in res.exigencias.values() if s is not None)
    s = base

    # 3. curto-circuito e choque: sobe a seção enquanto exigirem
    while True:
        neutro = secao_neutro(linha, secao_fase=s, polos=res.polos, tem_neutro=res.tem_neutro, t48=crit["t48"],
                              t46=crit["t46"])
        pe = secao_pe(linha, secao_fase=s, t58=crit["t58"], secoes=secoes)
        for _ in range(3):  # PE ↔ solicitação térmica do PE
            cc_fase, cc_pe = verificar_curto_circuito(
                linha, sistema=ctx.sistema, fonte=ctx.fonte, polos=res.polos, secao_fase=s, secao_neutro=neutro.valor,
                secao_pe=pe.valor, corrente_nominal_a=i_n, cc=crit["cc"], tdisp=crit["tdisp"], tab=tab.condutor,
                secoes=secoes)
            novo_pe = secao_pe(linha, secao_fase=s, t58=crit["t58"], secoes=secoes,
                               secao_minima_curto_mm2=cc_pe.valor if cc_pe.verificado else None)
            if novo_pe.valor == pe.valor:
                pe = novo_pe
                break
            pe = novo_pe
        choque = protecao_choque(linha, sistema=ctx.sistema, esquema=ctx.esquema, fonte=ctx.fonte, secao_fase=s,
                                 secao_pe=pe.valor, corrente_nominal_a=i_n, terminal=terminal,
                                 situacao=config.situacao_choque, t25=crit["t25"], tdisp=crit["tdisp"], tab=tab.condutor)
        exigida_curto = _comercial(secoes, cc_fase.valor) if cc_fase.verificado else None
        if exigida_curto is not None and exigida_curto > s:
            res.exigencias["curto_circuito"] = exigida_curto
            s = exigida_curto
            continue
        if choque.verificado and not choque.aprovado:
            proxima = _proxima(secoes, s)
            if proxima is not None:
                res.exigencias["protecao_choque"] = proxima
                s = proxima
                continue
        break
    res.exigencias.setdefault("curto_circuito", exigida_curto)
    res.secao_fase, res.secao_neutro, res.secao_pe = s, neutro.valor, pe.valor

    maior = max(v for v in res.exigencias.values() if v is not None)
    res.dominantes = [c for c in ORDEM_DOMINANTE if res.exigencias.get(c) == maior]
    res.dominante = res.dominantes[0]
    if s > base and res.dominante == "protecao_choque":
        res.mensagens_extra.append(Mensagem(
            Nivel.AVISO, f"seção elevada de {base:g} para {s:g} mm² só para seccionar a falta a tempo; alternativas: "
                         "dispositivo DR, curva de disparo mais baixa ou trecho mais curto", "NBR 5410:2004, 5.1.2.2.4"))
    elif s > base:
        res.mensagens_extra.append(Mensagem(Nivel.INFO, f"seção elevada de {base:g} para {s:g} mm² pela solicitação "
                                                        "térmica de curto-circuito", "NBR 5410:2004, 5.3.5"))
    # avisos sobre a escolha da seção só valem para o critério que governa; a verificação na seção adotada
    # (abaixo) reemite o que continuar pertinente
    for nome in ("dimensionamento_ampacidade", "dimensionamento_queda"):
        r = res.criterios[nome]
        if r.valor is not None and r.valor < s:
            res.criterios[nome] = replace(r, avisos=tuple(m for m in r.avisos if m.nivel != Nivel.AVISO))

    # 4. verificações na seção adotada
    amp_v = dimensionar_ampacidade(linha, polos=res.polos, tem_neutro=res.tem_neutro, corrente_projeto_a=i_b,
                                   corrente_nominal_a=i_n, config=config, tab=tab.ampacidade, secao_imposta_mm2=s)
    i_z = amp_v.memoria["I_z_a"]
    queda_v = queda_tensao(linha, s, corrente_a=i_queda, polos=res.polos, sistema=ctx.sistema,
                           fator_potencia=res.fator_potencia, limite=limite, config=config, tab=tab.condutor,
                           capacidade_a=i_z)
    res.queda_trecho_pct = queda_v.valor
    acumulada = verificar_queda_acumulada(queda_v.valor, terminal=terminal, queda_montante_pct=ctx.queda_montante_pct,
                                          origem=ctx.origem, comprimento_linha_principal_m=ctx.comprimento_principal_m,
                                          tlim=tab.limites_queda)
    sobrecarga = verificar_sobrecarga(corrente_projeto_a=i_b, corrente_nominal_a=i_n, capacidade_a=i_z,
                                      dispositivo=linha.dispositivo, tdisp=crit["tdisp"],
                                      corrente_regulagem_a=linha.corrente_regulagem_a)
    cabos, faltando = cabos_do_circuito(linha, polos=res.polos, secao_fase=s, secao_neutro=neutro.valor,
                                        secao_pe=pe.valor, catalogo=crit["diametros"])
    res.criterios.update({
        "secao_minima": secao_minima(tipos, crit["t47"], secao_adotada_mm2=s),
        "capacidade_de_conducao": amp_v,
        "sobrecarga": sobrecarga,
        "queda_de_tensao": queda_v,
        "queda_acumulada": acumulada,
        "curto_circuito_fase": cc_fase,
        "curto_circuito_pe": cc_pe,
        "protecao_choque": choque,
        "neutro": neutro,
        "condutor_de_protecao": pe,
        "ocupacao_eletroduto": ocupacao(cabos, linha.eletroduto_diametro_interno_mm, regras=crit["eletroduto"],
                                        config=config, faltando=faltando),
        "trecho_eletroduto": trecho_e_curvas(linha, crit["eletroduto"]),
        "raio_curvatura": raio_curvatura(linha, cabos, crit["eletroduto"]),
    })

    # margens (A.11): folga de ampacidade, folga de queda e corrente máxima no limite
    res.margens = {
        "ampacidade_pct": 100 * (i_z / i_n - 1), "I_z_a": i_z, "I_n_a": i_n,
        "queda_pct": queda_v.valor, "limite_queda_pct": limite.valor_pct,
        "folga_queda_pct_pontos": limite.valor_pct - queda_v.valor,
        "corrente_maxima_no_limite_a": i_queda * limite.valor_pct / queda_v.valor,   # ΔV é linear em I
        "criterio_dominante": res.dominante,
    }

    # fonte no fim da linha, para o quadro a jusante (A.7.3)
    if ctx.fonte is not None:
        c = condutores(linha, secao_fase=s, secao_neutro=neutro.valor, secao_pe=pe.valor, tab=tab.condutor)
        l_km = linha.comprimento_m / 1000
        r_ret = c.r_pe if c.r_pe is not None else c.r_fase
        res.fonte_no_fim = ctx.fonte.somar_trecho(l_km * c.r_fase, l_km * c.x_fase, l_km * (c.r_fase + r_ret),
                                                  l_km * (c.x_fase + c.x_retorno), res.identificacao)
    return res


__all__ = ["Contexto", "ResultadoLinha", "Tabelas", "dimensionar_linha", "formatar_cabos"]
