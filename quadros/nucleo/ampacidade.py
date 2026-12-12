"""Capacidade de condução de corrente (Fase 3) — NBR 5410:2004, 6.2.5; Anexo A, A.6.

Procedimento (roteiro 6.3):
1. condutores carregados pela Tabela 46 (com TDH₃ > 15% o trifásico com neutro passa a 4);
2. fatores FCT (Tabela 40), FCA (Tabela 42, 44 ou 45), FCN (0,86), FCR (Tabela 41) e FCP (critério de
   projeto, desligado por padrão);
3. corrente fictícia I_tabela = I_n / (n_paralelo × FCT × FCA × FCN × FCR × FCP) — usa I_n, não I_b
   (corrige o defeito 8.1);
4. menor seção comercial com I_z,tab ≥ I_tabela na coluna (método, condutores carregados);
5. verificação I_z = I_z,tab × fatores × n_paralelo ≥ I_n.

Todos os fatores são procurados por chave (corrige o defeito 8.2). Dado fora das tabelas levanta
`ErroEntrada`: o programa não extrapola nem presume.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quadros.modelos import ArranjoCabos, ConfiguracaoProjeto, Isolacao, LinhaEletrica, MetodoReferencia
from quadros.nucleo.resultado import ErroEntrada, Mensagem, Nivel, ResultadoCriterio

ITEM_AMPACIDADE = "NBR 5410:2004, 6.2.5 e 5.3.4.1 (I_n ≤ I_z)"


@dataclass(frozen=True)
class TabelasAmpacidade:
    """Tabelas que o cálculo consulta; carregadas por `quadros.io.tabelas.tabelas_ampacidade()`."""
    ampacidade_pvc: dict[str, Any]
    ampacidade_epr: dict[str, Any]
    temperatura: dict[str, Any]          # Tabela 40
    resistividade_solo: dict[str, Any]   # Tabela 41
    agrupamento: dict[str, Any]          # Tabela 42
    agrupamento_enterrados: dict[str, Any]  # Tabela 44
    agrupamento_dutos: dict[str, Any]    # Tabela 45
    condutores_carregados: dict[str, Any]   # Tabela 46
    profundidade: dict[str, Any]         # FCP (critério de projeto)
    secoes: dict[str, Any]

    def ampacidade(self, isolacao: Isolacao) -> dict[str, Any]:
        return self.ampacidade_pvc if isolacao == Isolacao.PVC else self.ampacidade_epr


@dataclass(frozen=True)
class Fator:
    """Um fator de correção com a sua origem, para a memória de cálculo."""
    valor: float
    tabela: str
    detalhe: str
    natureza: str = "normativa"

    def como_dict(self) -> dict[str, Any]:
        return {"valor": self.valor, "tabela": self.tabela, "detalhe": self.detalhe, "natureza": self.natureza}


# ----------------------------------------------------------------------------------- passo 1

@dataclass(frozen=True)
class CondutoresCarregados:
    quantidade: int          # 2, 3 ou 4
    coluna_tabela: int       # 2 ou 3 (4 carregados usa a coluna de 3 com FCN)
    fcn: float
    corrente_neutro_a: float | None   # I_N ≈ 3 × TDH₃ × I_fase, quando o neutro dimensiona
    neutro_dimensiona: bool
    avisos: tuple[Mensagem, ...]
    esquema: str


def condutores_carregados(polos: int, tem_neutro: bool, tdh3_pct: float, corrente_fase_a: float,
                          tab46: dict[str, Any]) -> CondutoresCarregados:
    """Tabela 46 e 6.2.5.6.1; faixas de TDH₃ do Anexo A, A.6.2."""
    tabela = tab46["condutores_carregados"]
    nc = tab46["neutro_carregado"]
    nd = tab46["neutro_dimensiona"]
    avisos: list[Mensagem] = []
    if polos == 1:
        esquema = "monofasico_2_condutores"
    elif polos == 2:
        esquema = "duas_fases_com_neutro" if tem_neutro else "duas_fases_sem_neutro"
    else:
        esquema = "trifasico_com_neutro" if tem_neutro else "trifasico_sem_neutro"

    if esquema != "trifasico_com_neutro":
        n = tabela[esquema]
        if tdh3_pct > nc["tdh_terceira_limite_pct"] and tem_neutro:
            avisos.append(Mensagem(Nivel.INFO, f"TDH₃ de {tdh3_pct:g}% informada, mas o fator de carregamento do "
                                               "neutro só se aplica a circuito trifásico com neutro (6.2.5.6.1, nota 3)"))
        return CondutoresCarregados(n, n, 1.0, None, False, tuple(avisos), esquema)

    if tdh3_pct <= nc["tdh_terceira_limite_pct"]:
        return CondutoresCarregados(3, 3, 1.0, None, False, (), esquema)

    i_neutro = nd["fator_harmonicas_triplas"] * tdh3_pct / 100 * corrente_fase_a
    dimensiona = tdh3_pct > nd["tdh_terceira_limite_pct"]
    avisos.append(Mensagem(Nivel.INFO, f"TDH₃ = {tdh3_pct:g}% > {nc['tdh_terceira_limite_pct']}%: 4 condutores "
                                       f"carregados, fator {nc['fator_correcao_neutro']} sobre a coluna de 3",
                           "NBR 5410:2004, 6.2.5.6.1"))
    if dimensiona:
        avisos.append(Mensagem(
            Nivel.AVISO, f"TDH₃ = {tdh3_pct:g}% > {nd['tdh_terceira_limite_pct']}%: a corrente do neutro "
                         f"(≈ {i_neutro:.1f} A) supera a de fase e passa a dimensionar o condutor",
            "NBR 5410:2004, 6.2.6.2 e Anexo F"))
    return CondutoresCarregados(nc["condutores_carregados_acima_do_limite"], nc["coluna_de_referencia"],
                                nc["fator_correcao_neutro"], i_neutro, dimensiona, tuple(avisos), esquema)


def coluna_ampacidade(metodo: MetodoReferencia, coluna_carregados: int, arranjo: ArranjoCabos) -> str:
    """Coluna das Tabelas 36 a 39 (roteiro 5.2)."""
    m = metodo.value
    if metodo == MetodoReferencia.F and coluna_carregados == 3:
        return "F-3TRI" if arranjo == ArranjoCabos.TRIFOLIO else "F-3JUST"
    if metodo == MetodoReferencia.G:
        if coluna_carregados != 3:
            raise ErroEntrada("método G (unipolares espaçados) só é tabelado para 3 condutores carregados "
                              "(Tabelas 38 e 39); com 2 carregados use o método F")
        return "G-3HOR" if arranjo == ArranjoCabos.ESPACADOS_HORIZONTAL else "G-3VER"
    return f"{m}-{coluna_carregados}"


# ----------------------------------------------------------------------------------- passo 2

def _interpolar(pontos: dict[float, float], x: float, nome: str) -> float:
    xs = sorted(pontos)
    if x < xs[0] or x > xs[-1]:
        raise ErroEntrada(f"{nome} = {x:g} fora da faixa tabelada ({xs[0]:g} a {xs[-1]:g})")
    if x in pontos:
        return pontos[x]
    for x0, x1 in zip(xs, xs[1:]):
        if x0 < x < x1:
            return pontos[x0] + (pontos[x1] - pontos[x0]) * (x - x0) / (x1 - x0)
    raise AssertionError("inalcançável")  # pragma: no cover


def fator_temperatura(temperatura_c: float, isolacao: Isolacao, subterranea: bool,
                      tab40: dict[str, Any]) -> Fator:
    """FCT — Tabela 40, interpolação linear; fora da faixa é erro de entrada (roteiro 5.4)."""
    meio = "subterranea" if subterranea else "nao_subterranea"
    pontos = {float(t): v[isolacao.value] for t, v in tab40["valores"][meio].items() if v[isolacao.value] is not None}
    rotulo = "temperatura do solo" if subterranea else "temperatura ambiente"
    valor = _interpolar(pontos, temperatura_c, f"{rotulo} ({isolacao.value}, °C)")
    interpolado = temperatura_c not in pontos
    return Fator(valor, "Tabela 40", f"{rotulo} {temperatura_c:g} °C, {isolacao.value}"
                 + (" (interpolado)" if interpolado else ""))


def fator_resistividade_solo(resistividade_kmw: float | None, subterranea: bool,
                             tab41: dict[str, Any]) -> tuple[Fator, list[Mensagem]]:
    """FCR — Tabela 41 (linhas subterrâneas). Sem dado: referência das tabelas (2,5 K·m/W), registrada."""
    if not subterranea:
        return Fator(1.0, "Tabela 41", "linha não subterrânea"), []
    ref = tab41["resistividade_referencia_kmw"]
    if resistividade_kmw is None:
        return (Fator(1.0, "Tabela 41", f"resistividade não informada: adotada a referência {ref:g} K·m/W"),
                [Mensagem(Nivel.INFO, f"resistividade térmica do solo não informada: cálculo na referência das "
                                      f"tabelas ({ref:g} K·m/W); confirme com medição ou dado do local",
                          "NBR 5410:2004, 6.2.5.4")])
    pontos = {float(k): v for k, v in tab41["valores"].items()}
    valor = _interpolar(pontos, resistividade_kmw, "resistividade térmica do solo (K·m/W)")
    return Fator(valor, "Tabela 41", f"{resistividade_kmw:g} K·m/W"), []


def _faixa_tabela_42(n: int, faixas: list[str]) -> int:
    for i, faixa in enumerate(faixas):
        if faixa.startswith(">="):
            if n >= int(faixa[2:]):
                return i
        elif " a " in faixa:
            a, b = (int(x) for x in faixa.split(" a "))
            if a <= n <= b:
                return i
        elif n == int(faixa):
            return i
    raise AssertionError(f"faixa não encontrada para {n}")  # pragma: no cover


def _metodo_aplicavel(metodo: MetodoReferencia, descricao: str) -> bool:
    if descricao == "A a F":
        return metodo.value[0] in "ABCDEF"
    return metodo.value in descricao.replace(" e ", " ").split()


def fator_agrupamento(linha: LinhaEletrica, tab: TabelasAmpacidade) -> tuple[Fator, list[Mensagem]]:
    """FCA — Tabela 42 (feixe/camada), 44 (diretamente enterrados) ou 45 (eletrodutos enterrados)."""
    n = linha.circuitos_agrupados
    avisos: list[Mensagem] = []
    if linha.metodo_referencia == MetodoReferencia.D:
        if n == 1:
            return Fator(1.0, "Tabelas 44/45", "circuito único na vala"), avisos
        if linha.diretamente_enterrado:
            t44 = tab.agrupamento_enterrados
            if linha.espacamento_cabos_enterrados is None:
                raise ErroEntrada("método D diretamente enterrado com mais de um circuito: informe "
                                  "espacamento_cabos_enterrados (Tabela 44)")
            if str(n) not in t44["valores"]:
                raise ErroEntrada(f"Tabela 44 vai até {max(map(int, t44['valores']))} circuitos ({n} informados): "
                                  "calcule pela NBR 11301")
            i = t44["distancias"].index(linha.espacamento_cabos_enterrados)
            return Fator(t44["valores"][str(n)][i], "Tabela 44",
                         f"{n} circuitos diretamente enterrados, distância {linha.espacamento_cabos_enterrados}"), avisos
        t45 = tab.agrupamento_dutos
        if linha.espacamento_dutos_m is None:
            raise ErroEntrada("método D em eletrodutos enterrados com mais de um circuito: informe "
                              "espacamento_dutos_m (Tabela 45)")
        chave = ("multipolares_um_cabo_por_duto" if linha.dutos_enterrados == "um_circuito_por_duto"
                 else "unipolares_um_condutor_por_duto")
        if str(n) not in t45[chave]:
            raise ErroEntrada(f"Tabela 45 vai até {max(map(int, t45[chave]))} circuitos ({n} informados): "
                              "calcule pela NBR 11301")
        i = t45["espacamentos_m"].index(linha.espacamento_dutos_m)
        texto = "um circuito por duto" if linha.dutos_enterrados == "um_circuito_por_duto" else "um condutor por duto"
        return Fator(t45[chave][str(n)][i], "Tabela 45",
                     f"{n} circuitos, {texto}, espaçamento {linha.espacamento_dutos_m} m"), avisos

    t42 = tab.agrupamento
    ref = str(linha.forma_agrupamento)
    aplicaveis = t42["metodos_aplicaveis"][ref]
    if n == 1 and ref == "1":
        return Fator(1.0, "Tabela 42", "circuito único"), avisos
    if not _metodo_aplicavel(linha.metodo_referencia, aplicaveis):
        raise ErroEntrada(f"forma de agrupamento {ref} da Tabela 42 vale para os métodos {aplicaveis}, "
                          f"não para o método {linha.metodo_referencia.value}")
    i = _faixa_tabela_42(n, t42["faixas"])
    faixa = t42["faixas"][i]
    valor = t42["valores"][ref]["fatores"][i]
    if any(e["referencia"] == ref and e["faixa"] == faixa for e in t42.get("extrapolacoes", [])):
        avisos.append(Mensagem(Nivel.INFO, f"Tabela 42, referência {ref}, faixa '{faixa}': a norma deixa em branco; "
                                           f"adotado o valor de '9 a 11' ({valor:g}), como na planilha"))
    return Fator(valor, "Tabela 42", f"referência {ref} ({t42['valores'][ref]['forma']}), {n} circuito(s), "
                                     f"faixa '{faixa}'"), avisos


def fator_profundidade(linha: LinhaEletrica, config: ConfiguracaoProjeto,
                       tfcp: dict[str, Any]) -> tuple[Fator, list[Mensagem]]:
    """FCP — regra prática (não normativa), só com `aplicar_correcao_profundidade` ligado."""
    natureza = tfcp["natureza"]
    if not linha.linha_subterranea or linha.profundidade_m is None:
        return Fator(1.0, tfcp["tabela"], "não aplicável", natureza), []
    prof_cm = linha.profundidade_m * 100
    ref, maximo = tfcp["profundidade_referencia_cm"], tfcp["profundidade_maxima_cm"]
    if prof_cm <= ref:
        return Fator(1.0, tfcp["tabela"], f"profundidade {prof_cm:g} cm ≤ {ref} cm", natureza), []
    if not config.aplicar_correcao_profundidade:
        return (Fator(1.0, tfcp["tabela"], "critério de projeto desligado", natureza),
                [Mensagem(Nivel.INFO, f"linha enterrada a {prof_cm:g} cm (> {ref} cm, referência das Tabelas 44/45): "
                                      "correção de profundidade não aplicada — critério de projeto desligado; "
                                      "para cálculo exato, NBR 11301")])
    if prof_cm > maximo:
        raise ErroEntrada(f"profundidade {prof_cm:g} cm acima de {maximo} cm, limite da regra de correção")
    valor = 1 - tfcp["reducao_por_passo"] * (prof_cm - ref) / tfcp["passo_cm"]
    return (Fator(valor, tfcp["tabela"], f"profundidade {prof_cm:g} cm — {tfcp['formula']}", natureza),
            [Mensagem(Nivel.INFO, f"FCP = {valor:.3f} aplicado por critério de projeto (não consta da NBR 5410)")])


# ----------------------------------------------------------------------------------- passos 3 a 5

@dataclass(frozen=True)
class FatoresCorrecao:
    fct: Fator
    fca: Fator
    fcn: Fator
    fcr: Fator
    fcp: Fator
    avisos: tuple[Mensagem, ...]

    @property
    def total(self) -> float:
        return self.fct.valor * self.fca.valor * self.fcn.valor * self.fcr.valor * self.fcp.valor

    def como_dict(self) -> dict[str, Any]:
        return {"FCT": self.fct.como_dict(), "FCA": self.fca.como_dict(), "FCN": self.fcn.como_dict(),
                "FCR": self.fcr.como_dict(), "FCP": self.fcp.como_dict(), "produto": self.total}


def fatores_correcao(linha: LinhaEletrica, carregados: CondutoresCarregados, config: ConfiguracaoProjeto,
                     tab: TabelasAmpacidade) -> FatoresCorrecao:
    avisos: list[Mensagem] = []
    fct = fator_temperatura(linha.temperatura_ambiente_c, linha.isolacao, linha.linha_subterranea, tab.temperatura)
    fca, av = fator_agrupamento(linha, tab)
    avisos += av
    fcr, av = fator_resistividade_solo(linha.resistividade_termica_solo_kmw, linha.linha_subterranea,
                                       tab.resistividade_solo)
    avisos += av
    fcp, av = fator_profundidade(linha, config, tab.profundidade)
    avisos += av
    fcn = Fator(carregados.fcn, "Tabela 46 / 6.2.5.6.1", f"{carregados.quantidade} condutores carregados")
    if fca.valor < config.fca_minimo_aviso:
        avisos.append(Mensagem(Nivel.AVISO, f"fator de agrupamento {fca.valor:g} < {config.fca_minimo_aviso:g}: "
                                            "revisar o arranjo (separar circuitos, bandeja perfurada, espaçamento)"))
    return FatoresCorrecao(fct, fca, fcn, fcr, fcp, tuple(avisos))


def selecionar_secao(corrente_tabela_a: float, coluna: str, ampacidade: dict[str, Any],
                     secoes: list[float]) -> tuple[float, float] | None:
    """Menor seção comercial cuja capacidade tabelada ≥ I_tabela. Devolve (seção, I_z,tab) ou None."""
    for s in secoes:
        valor = ampacidade["valores"][_chave(s)][coluna]
        if valor is not None and valor >= corrente_tabela_a:
            return s, float(valor)
    return None


def _chave(secao: float) -> str:
    return format(float(secao), "g")


def capacidade_conducao(secao_mm2: float, coluna: str, ampacidade: dict[str, Any], fatores: FatoresCorrecao,
                        condutores_paralelo: int = 1) -> tuple[float, float]:
    """I_z = I_z,tab × fatores × n_paralelo. Devolve (I_z,tab, I_z)."""
    i_tab = ampacidade["valores"][_chave(secao_mm2)][coluna]
    if i_tab is None:
        raise ErroEntrada(f"seção {secao_mm2:g} mm² sem valor na coluna {coluna} de {ampacidade['tabela']}")
    return float(i_tab), float(i_tab) * fatores.total * condutores_paralelo


def dimensionar_ampacidade(linha: LinhaEletrica, *, polos: int, tem_neutro: bool, corrente_projeto_a: float,
                           corrente_nominal_a: float, config: ConfiguracaoProjeto, tab: TabelasAmpacidade,
                           secao_imposta_mm2: float | None = None) -> ResultadoCriterio:
    """Seção pelo critério de capacidade de condução (valor do resultado, em mm²).

    `corrente_nominal_a` é a I_n do dispositivo (não a regulagem I_r: o ajuste pode mudar em campo — A.9).
    Com `secao_imposta_mm2` (ex.: seção que outro critério exigiu), apenas verifica I_z ≥ I_n.
    """
    carregados = condutores_carregados(polos, tem_neutro, linha.tdh_terceira_harmonica_pct, corrente_projeto_a,
                                       tab.condutores_carregados)
    coluna = coluna_ampacidade(linha.metodo_referencia, carregados.coluna_tabela, linha.arranjo)
    fatores = fatores_correcao(linha, carregados, config, tab)
    ampacidade = tab.ampacidade(linha.isolacao)
    n_par = linha.condutores_paralelo
    avisos = list(carregados.avisos) + list(fatores.avisos)

    i_ref = corrente_nominal_a
    origem_ref = "I_n do dispositivo"
    if carregados.neutro_dimensiona and carregados.corrente_neutro_a > i_ref:
        i_ref, origem_ref = carregados.corrente_neutro_a, "I_N (corrente do neutro com harmônicas triplas)"
    i_tabela = i_ref / (n_par * fatores.total)
    secoes = [float(s) for s in tab.secoes["secoes"]]
    tabela_txt = f"{ampacidade['tabela']}, coluna {coluna}"

    memoria: dict[str, Any] = {
        "esquema_tabela_46": carregados.esquema, "condutores_carregados": carregados.quantidade,
        "coluna": coluna, "tabela_ampacidade": ampacidade["tabela"], "isolacao": linha.isolacao.value,
        "fatores": fatores.como_dict(), "I_b_a": corrente_projeto_a, "I_n_a": corrente_nominal_a,
        "I_N_a": carregados.corrente_neutro_a, "corrente_referencia_a": i_ref, "origem_corrente_referencia": origem_ref,
        "condutores_paralelo": n_par, "I_tabela_a": i_tabela,
        "formula": "I_tabela = I_ref / (n × FCT × FCA × FCN × FCR × FCP) ; I_z = I_z,tab × fatores × n ≥ I_ref",
    }
    if n_par > 1:
        avisos.append(Mensagem(Nivel.INFO, f"{n_par} condutores em paralelo por fase (arranjo simétrico confirmado); "
                                           "confira se cada conjunto entrou na contagem de circuitos agrupados",
                               "NBR 5410:2004, 6.2.5.7"))

    if secao_imposta_mm2 is None:
        escolha = selecionar_secao(i_tabela, coluna, ampacidade, secoes)
        if escolha is None:
            avisos.append(Mensagem(Nivel.ERRO, f"nenhuma seção até {secoes[-1]:g} mm² atende I_tabela = {i_tabela:.1f} A "
                                               f"na coluna {coluna}", ITEM_AMPACIDADE,
                                   sugestao="condutores em paralelo, outro método de instalação ou menos circuitos "
                                            "agrupados"))
            return ResultadoCriterio(None, "capacidade_de_conducao", ITEM_AMPACIDADE, tabela_txt, memoria, False,
                                     tuple(avisos))
        secao = escolha[0]
        memoria["secao_origem"] = "selecionada: menor seção com I_z,tab ≥ I_tabela"
    else:
        secao = float(secao_imposta_mm2)
        memoria["secao_origem"] = "imposta (verificação)"

    i_z_tab, i_z = capacidade_conducao(secao, coluna, ampacidade, fatores, n_par)
    aprovado = i_z >= i_ref
    memoria.update({"secao_mm2": secao, "I_z_tab_a": i_z_tab, "I_z_a": i_z, "margem_pct": 100 * (i_z / i_ref - 1)})
    if not aprovado:
        avisos.append(Mensagem(Nivel.ERRO, f"{origem_ref} = {i_ref:.1f} A > I_z = {i_z:.1f} A na seção {secao:g} mm²: "
                                           "condutor subdimensionado", ITEM_AMPACIDADE,
                               sugestao=f"seção maior (I_z ≥ {i_ref:.1f} A) ou dispositivo de I_n menor, se I_b permitir"))
    return ResultadoCriterio(secao, "capacidade_de_conducao", ITEM_AMPACIDADE, tabela_txt, memoria, aprovado,
                             tuple(avisos))
