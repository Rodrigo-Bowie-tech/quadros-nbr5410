"""Aba 'MEMÓRIA DE CÁLCULO': tabelas, equações e desenvolvimento do cálculo, com as referências, para auditoria.

Uma aba só, nesta ordem:
1. premissas do projeto;
2. catálogo das equações (E1 a E27), cada uma com o item da NBR 5410 (ou a origem, quando é critério de projeto);
3. o desenvolvimento de cada quadro: potência de cada carga e de cada circuito, corrente de projeto, demanda,
   cargas por fase, corrente do alimentador e, para cada linha, proteção, ampacidade, seção, sobrecarga, queda de
   tensão, curto-circuito e choque elétrico. Cada passo é uma fórmula do Excel sobre as células de cima (o Excel
   recalcula se um dado mudar); ao lado vai o valor que o programa calculou e a conferência dos dois;
4. no arquivo do modelo QLF, a comparação com as fórmulas da própria planilha;
5. todas as tabelas de `dados/nbr5410/`, com título, item da norma, fonte e natureza. Os valores tabelados usados no
   passo 3 são buscados nessas células (INDEX/MATCH), e a referência de cada passo leva à tabela.

Cores: azul = dado de entrada; verde = valor buscado numa tabela desta aba; preto = fórmula; cinza = valor do
programa. A conferência compara a coluna C (Excel) com a G (programa), com tolerância relativa de 1e-6.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from typing import Any

from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.properties import PageSetupProperties

from quadros.io.tabelas import carregar, listar_tabelas
from quadros.modelos import Circuito, Isolacao, Projeto, Quadro
from quadros.nucleo.dimensionamento import ResultadoLinha
from quadros.nucleo.potencia import corrente_projeto
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.nucleo.resultado import Nivel
from quadros.relatorio.comum import circuito_que_alimenta, entrada_efetiva, nome_criterio, texto_premissa, veredito
from quadros.relatorio.memoria import memoria_linha

NOME_ABA = "MEMÓRIA DE CÁLCULO"
ARIAL = "Arial"
COR = {"entrada": "0000FF", "tabela": "008000", "formula": "000000", "programa": "595959", "texto": "000000"}
OK, NAO = "✓ confere", "✗ difere"
ATENDE, NAO_ATENDE = "atende", "NÃO atende"
LARGURA = {"A": 46, "B": 12, "C": 15, "D": 8, "E": 64, "F": 40, "G": 15, "H": 11}
FORMATO = {"A": "0.000", "V": "0.00", "W": "#,##0.00", "var": "#,##0.00", "VA": "#,##0.00", "%": "0.0000",
           "mm²": "General", "Ω/km": "0.000000", "Ω": "0.000000", "km": "0.00000", "m": "0.00", "kA": "0.000",
           "s": "General", "°C": "General", "1/°C": "0.00000", "": "0.000000"}
META = ("tabela", "titulo", "item_norma", "fonte", "natureza")
CONFERE = ('=IF(ISNUMBER(G{r}),IF(ISNUMBER(C{r}),IF(ABS(C{r}-G{r})<=1E-6*MAX(1,ABS(G{r})),"' + OK + '","' + NAO
           + '"),"' + NAO + '"),IF(G{r}="","",IF(C{r}=G{r},"' + OK + '","' + NAO + '")))')
RAIZ3 = math.sqrt(3)

# ---------------------------------------------------------------------------------------- catálogo de equações

EQUACOES: list[tuple[str, str, str, str, str | None]] = [
    # (id, grandeza, equação, referência, tabela)
    ("E1", "Potência ativa absorvida de uma carga", "P_i = n_i × P_unit,i / η_i  (motor: P_unit é a potência no eixo)",
     "NBR 5410:2004, Anexo A, A.2.1 a A.2.3", None),
    ("E2", "Potência reativa de uma carga", "Q_i = P_i × tan(arccos FP_i)", "NBR 5410:2004, Anexo A, A.2.2", None),
    ("E3", "Composição vetorial (circuito)", "P = Σ P_i ; Q = Σ Q_i ; S = √(P² + Q²) ; FP = P / S",
     "NBR 5410:2004, Anexo A, A.2.2 a A.2.4", None),
    ("E4", "Potência de projeto do circuito", "S_proj = S × FD (P e Q também × FD)", "NBR 5410:2004, Anexo A, A.2.4",
     None),
    ("E5", "Corrente de projeto", "I_b = S_proj / V_f (1 polo) ; S_proj / V_L (2 polos) ; S_proj / (√3 × V_L) (3 polos)",
     "NBR 5410:2004, 6.2.5 e Anexo A, A.2.1", None),
    ("E6", "Carga reserva do quadro", "S_res = n_reserva × S_res,circ (ou a carga reserva global informada) ; "
     "P_res = S_res × FP_q ; Q_res = S_res × sen(arccos FP_q)", "roteiro 6.11 (critério de projeto)", None),
    ("E7", "Demanda do quadro", "P_dem = (P_inst + P_res) × FD / F_div ; Q_dem = (Q_inst + Q_res) × FD / F_div ; "
     "S_dem = √(P_dem² + Q_dem²)", "NBR 5410:2004, Anexo A, A.2.4 (critério de projeto)", None),
    ("E8", "Carga por fase", "S_f = Σ S_proj,i / n_fases,i (circuitos ligados à fase f)", "roteiro 6.10", None),
    ("E9", "Desequilíbrio entre fases", "δ = 100 × (S_máx − S_mín) / S_mín", "roteiro 6.10 (critério de projeto)", None),
    ("E10", "Corrente do alimentador", "I_eq = S_dem / (√3 × V_L) ; I_fase = (S_f,máx + S_res / 3) × FD / F_div / V_f ; "
     "I_b = máx(I_eq, I_fase) (ou I_eq, conforme a premissa)", "critério de projeto (fase mais carregada)", None),
    ("E11", "Corrente nominal da proteção", "I_b ≤ I_n (menor valor da série do dispositivo)",
     "NBR 5410:2004, 5.3.4.1 a)", "disjuntores"),
    ("E12", "Fatores de correção", "Π = FCT × FCA × FCN × FCR × FCP",
     "NBR 5410:2004, 6.2.5.3 a 6.2.5.6 (Tabelas 40 a 46)", "tabela_40_temperatura"),
    ("E13", "Seção pela capacidade de condução", "I_tabela = I_ref / (n × Π) ; S = menor seção comercial com "
     "I_z,tab ≥ I_tabela", "NBR 5410:2004, 6.2.5.2 (Tabelas 36 a 39)", "tabela_36_ampacidade_pvc"),
    ("E14", "Capacidade de condução corrigida", "I_z = I_z,tab × Π × n ; I_n ≤ I_z", "NBR 5410:2004, 5.3.4.1 b)",
     "tabela_37_ampacidade_epr_xlpe"),
    ("E15", "Sobrecarga", "I_2 = k₂ × I_n ≤ 1,45 × I_z", "NBR 5410:2004, 5.3.4.1 c)", "dispositivos_protecao"),
    ("E16", "Resistência do condutor", "R_cc,θ = R_cc,20 × [1 + α (θ − 20)] ; R_ca = R_cc,θ × (1 + y_s)",
     "NBR NM 280 / IEC 60228 ; IEC 60287-1-1 (y_s)", "resistencia_reatancia"),
    ("E17", "Queda de tensão no trecho", "ΔV = k × I × L × (R_eq × cos φ + X_eq × sen φ) ; R_eq = R_ca / n ; "
     "X_eq = X_L / n ; ΔV% = 100 × ΔV / V_ref ; k = 2 (1 ou 2 fases) ou √3 (3 fases)",
     "NBR 5410:2004, 6.2.7 e Anexo A, A.5", "queda_tensao_limites"),
    ("E18", "Queda de tensão acumulada", "ΔV_total = ΔV_montante + ΔV_trecho ≤ limite da origem ; trecho terminal ≤ 4 %",
     "NBR 5410:2004, 6.2.7.1 e 6.2.7.2", "queda_tensao_limites"),
    ("E19", "Seção mínima", "S ≥ S_mín", "NBR 5410:2004, 6.2.6.1.1 (Tabela 47)", "tabela_47_secao_minima"),
    ("E20", "Fator k do condutor", "k = K × √ln[(θ_f + β) / (θ_i + β)]",
     "IEC 60949 ; NBR 5410:2004, Tabelas 30, 53 a 55", "curto_circuito"),
    ("E21", "Solicitação térmica no curto", "S ≥ I × √t / k (I_cc máx no tempo de atuação; I_cc mín na curva "
     "térmica, t = 5 s)", "NBR 5410:2004, 5.3.5.5.2 e 6.4.3.1.2 ; Anexo A, A.7", "curto_circuito"),
    ("E22", "Corrente de curto-circuito", "I_cc3 = V_L / (√3 × |Z|) ; I_cc2 = (√3/2) × I_cc3 ; I_ft = V_f / |Z_laço| ; "
     "transformador: |Z| = z% × V_L² / S_n ; I_cc presumida: |Z| = V_L / (√3 × I_cc)",
     "NBR 5410:2004, Anexo A, A.7 (impedâncias do laço)", None),
    ("E23", "Seccionamento automático (TN)", "R_cabo = L × (R_f + R_PE) ; X_cabo = L × (X_f + X_PE) ; "
     "Z_s = √[(R_fonte + R_cabo)² + (X_fonte + X_cabo)²] (soma de módulos se o ângulo da fonte não é conhecido) ; "
     "I_falta = U_o / Z_s ≥ I_a", "NBR 5410:2004, 5.1.2.2.4 (Tabela 25) e Anexo A, A.8",
     "tabela_25_tempos_seccionamento"),
    ("E24", "Condutor neutro", "Tabela 48 e regras de harmônicas", "NBR 5410:2004, 6.2.6.2", "tabela_48_neutro"),
    ("E25", "Condutor de proteção", "Tabela 58 ; mínimo fora do conduto ; solicitação térmica (E21)",
     "NBR 5410:2004, 6.4.3.1.2 a 6.4.3.1.4", "tabela_58_protecao"),
    ("E26", "Eletroduto", "ocupação = Σ n × π Ø² / 4 ÷ (π Ø_int² / 4) ≤ 53 / 31 / 40 % ; trecho ≤ 15 m (30 m "
     "externo) − 3 m por curva de 90°", "NBR 5410:2004, 6.2.11.1.6 e 6.2.11.1.7", "eletroduto_regras"),
    ("E27", "Barramento", "menor capacidade do catálogo ≥ I_n do disjuntor geral", "catálogo (critério de projeto)",
     "barramentos"),
]


def fx(prefixo: str, modelo: str) -> str:
    """'=<FCT>*<FCA>' → '={l:QD:c1:FCT}*{l:QD:c1:FCA}' (nomes de célula da mesma linha)."""
    return re.sub(r"<(\w+)>", lambda m: "{" + prefixo + ":" + m.group(1) + "}", modelo)


def _escalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _numero_ou_texto(chave: Any) -> Any:
    """Chave de tabela: '1.5' → 1.5, '10' → 10 (para MATCH numérico); o resto fica texto."""
    if isinstance(chave, str):
        try:
            f = float(chave)
            return int(f) if f.is_integer() and "." not in chave else f
        except ValueError:
            return chave
    return chave


def _texto_fonte(fonte: Any) -> str:
    if isinstance(fonte, dict):
        return " ; ".join(f"{k}: {v}" for k, v in fonte.items())
    return str(fonte or "—")


def _altura(textos: list[tuple[str, float]]) -> float | None:
    linhas = 1
    for texto, largura in textos:
        if not texto:
            continue
        por_linha = max(10, int(largura * 1.2))
        n = sum(max(1, math.ceil(len(p) / por_linha)) for p in str(texto).split("\n"))
        linhas = max(linhas, n)
    return None if linhas == 1 else 12.0 * linhas


# ---------------------------------------------------------------------------------------- escritor

class Escritor:
    """Escreve linha a linha. Fórmulas citam outras células pelo nome, entre chaves ({q:QD-01:Vf}); os nomes são
    trocados pelos endereços no fim (`resolver`), porque uma fórmula pode citar uma célula escrita depois (as
    tabelas ficam no fim da aba)."""

    def __init__(self, ws):
        self.ws = ws
        self.r = 1
        self.nomes: dict[str, str] = {}
        self.formulas: list[tuple[Any, str]] = []
        self.links: list[tuple[Any, str]] = []
        self.ancoras: dict[str, int] = {}
        self.indice: list[tuple[str, str, int]] = []
        self.faltando: list[str] = []

    # -- baixo nível
    def cel(self, col: int, valor: Any, *, cor: str = "000000", negrito: bool = False, italico: bool = False,
            formato: str | None = None, quebra: bool = False, tamanho: int = 9):
        c = self.ws.cell(self.r, col)
        if isinstance(valor, str) and valor.startswith("="):
            self.formulas.append((c, valor))
        elif isinstance(valor, bool):
            c.value = "sim" if valor else "não"
        else:
            c.value = valor
        c.font = Font(name=ARIAL, size=tamanho, color=cor, bold=negrito, italic=italico)
        c.alignment = Alignment(vertical="top", wrap_text=quebra)
        if formato:
            c.number_format = formato
        return c

    def nome(self, nome: str, col: str = "C") -> None:
        self.nomes[nome] = f"{col}{self.r}"

    def ancora(self, chave: str, texto: str | None = None, nivel: int = 0) -> None:
        self.ancoras[chave] = self.r
        if texto:
            self.indice.append((chave, texto, nivel))

    def link(self, celula, chave: str | None) -> None:
        if chave:
            self.links.append((celula, chave))

    # -- linhas
    def faixa(self, texto: str, fundo: str, cor: str = "000000", tamanho: int = 9, ancora: str | None = None,
              indice: int | None = None, ate: int = 8) -> None:
        if ancora:
            self.ancora(ancora, texto if indice is not None else None, indice or 0)
        for col in range(1, ate + 1):
            c = self.cel(col, texto if col == 1 else None, cor=cor, negrito=True, tamanho=tamanho)
            c.fill = PatternFill("solid", fgColor=fundo)
        self.r += 1

    def titulo(self, texto: str, ancora: str | None = None) -> None:
        self.r += 1
        self.faixa(texto, "1F4E78", "FFFFFF", 11, ancora, 0)

    def subtitulo(self, texto: str, ancora: str | None = None, indice: int | None = 1) -> None:
        self.faixa(texto, "D9E1F2", ancora=ancora, indice=indice)

    def bloco(self, texto: str, ancora: str | None = None) -> None:
        self.faixa(texto, "F2F2F2", ancora=ancora, indice=None)

    def cabecalho(self, textos: list[str], inicio: int = 1) -> None:
        borda = Border(bottom=Side(style="thin"))
        for i, t in enumerate(textos):
            c = self.cel(inicio + i, t, negrito=True)
            c.border = borda
        self.r += 1

    def texto(self, texto: str, *, col: int = 1, italico: bool = False, cor: str = "000000", link: str | None = None,
              negrito: bool = False) -> None:
        c = self.cel(col, texto, italico=italico, cor=cor, negrito=negrito)
        self.link(c, link)
        self.r += 1

    def linha(self, item: str, simbolo: str, valor: Any, unidade: str = "", equacao: str = "", referencia: str = "",
              programa: Any = None, *, nome: str | None = None, tipo: str = "formula", link: str | None = None,
              formato: str | None = None) -> int:
        f = formato or FORMATO.get(unidade, "0.000000")
        numerico = isinstance(valor, (int, float)) and not isinstance(valor, bool)
        formula = isinstance(valor, str) and valor.startswith("=")
        self.cel(1, item)
        self.cel(2, simbolo, italico=True)
        self.cel(3, valor, cor=COR[tipo], formato=f if (numerico or formula) else None)
        self.cel(4, unidade)
        self.cel(5, equacao, quebra=True)
        self.link(self.cel(6, referencia, quebra=True), link)
        if programa is not None:
            self.cel(7, programa, cor=COR["programa"],
                     formato=f if isinstance(programa, (int, float)) and not isinstance(programa, bool) else None)
            self.cel(8, CONFERE.format(r=self.r))
        altura = _altura([(equacao, LARGURA["E"]), (referencia, LARGURA["F"])])
        if altura:
            self.ws.row_dimensions[self.r].height = altura
        if nome:
            self.nome(nome)
        self.r += 1
        return self.r - 1

    def verificacao(self, item: str, condicao_excel: str, condicao: str, atende_programa: bool | None,
                    referencia: str = "", veredito_programa: str | None = None, link: str | None = None) -> None:
        """Condição (≤, ≥) avaliada pelo Excel; na coluna G, a mesma condição avaliada com os valores do programa."""
        texto = condicao + (f" — veredito do programa: {veredito_programa}" if veredito_programa else "")
        self.linha(item, "", f'=IF({condicao_excel},"{ATENDE}","{NAO_ATENDE}")', "", texto, referencia,
                   None if atende_programa is None else (ATENDE if atende_programa else NAO_ATENDE), link=link)

    # -- tabelas
    def tab_escalar(self, rotulo: str, v: Any, base: str) -> None:
        self.cel(1, rotulo, italico=True)
        if isinstance(v, str) and len(v) > 40:
            self.cel(3, v)
            self.ws.row_dimensions[self.r].height = _altura([(v, 140)])
        else:
            self.cel(3, v)
        self.nome(base)
        self.r += 1

    def tab_lista(self, rotulo: str, v: list, base: str) -> None:
        if any(isinstance(x, str) and len(x) > 25 for x in v):
            for i, x in enumerate(v):
                self.cel(1, rotulo if i == 0 else None, italico=True)
                self.cel(3, x)
                self.ws.row_dimensions[self.r].height = _altura([(str(x), 140)])
                self.r += 1
            return
        self.cel(1, rotulo, italico=True)
        for i, x in enumerate(v):
            self.cel(2 + i, _numero_ou_texto(x) if isinstance(x, str) else x)
            self.nomes[f"{base}:#{i}"] = f"{get_column_letter(2 + i)}{self.r}"
        if v:
            self.nomes[f"{base}:#lista"] = f"$B${self.r}:${get_column_letter(1 + len(v))}${self.r}"
        self.r += 1

    def tab_pares(self, rotulo: str, d: dict, base: str) -> None:
        self.cel(1, rotulo, italico=True, negrito=True)
        self.r += 1
        inicio = self.r
        for k, v in d.items():
            self.cel(2, _numero_ou_texto(k))
            self.cel(3, v)
            self.nome(f"{base}:{k}")
            self.r += 1
        if d:
            self.nomes[f"{base}:#chaves"] = f"$B${inicio}:$B${self.r - 1}"
            self.nomes[f"{base}:#valores"] = f"$C${inicio}:$C${self.r - 1}"

    def tab_grade(self, rotulo: str, registros: list[tuple[str, list[tuple[str, Any]]]], base: str) -> None:
        colunas: list[str] = []
        for _, campos in registros:
            for c, _v in campos:
                if c not in colunas:
                    colunas.append(c)
        self.cel(1, rotulo, italico=True, negrito=True)
        borda = Border(bottom=Side(style="thin"))
        for j, c in enumerate(colunas):
            cel = self.cel(2 + j, _numero_ou_texto(c), negrito=True)
            cel.border = borda
        self.r += 1
        inicio = self.r
        for chave, campos in registros:
            self.cel(1, _numero_ou_texto(chave))
            valores = dict(campos)
            for j, c in enumerate(colunas):
                if c in valores:
                    v = valores[c]
                    self.cel(2 + j, json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                self.nomes[f"{base}:{chave}:{c}"] = f"{get_column_letter(2 + j)}{self.r}"
            self.r += 1
        fim = self.r - 1
        if registros:
            self.nomes[f"{base}:#linhas"] = f"$A${inicio}:$A${fim}"
            for j, c in enumerate(colunas):
                letra = get_column_letter(2 + j)
                self.nomes[f"{base}:#col:{c}"] = f"${letra}${inicio}:${letra}${fim}"

    # -- fim
    def resolver(self) -> None:
        def troca(m: re.Match) -> str:
            n = m.group(1)
            if n not in self.nomes:
                self.faltando.append(n)
                return "NA()"
            return self.nomes[n]

        for c, f in self.formulas:
            c.value = re.sub(r"\{([^{}]+)\}", troca, f)
        for c, chave in self.links:
            if chave in self.ancoras:
                c.hyperlink = Hyperlink(ref=c.coordinate, location=f"'{self.ws.title}'!A{self.ancoras[chave]}")
                c.font = Font(name=ARIAL, size=9, color="0563C1", underline="single")


# ---------------------------------------------------------------------------------------- tabelas (parte 5)

def _achatar(reg: dict, cabecalhos: list[list]) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for k, v in reg.items():
        if isinstance(v, dict):
            out += [(f"{k}.{k2}", v2) for k2, v2 in _achatar(v, cabecalhos)]
        elif isinstance(v, list) and all(_escalar(x) for x in v):
            cab = next((c for c in cabecalhos if len(c) == len(v)), None)
            out += [(f"{k}[{cab[i] if cab else i + 1}]", x) for i, x in enumerate(v)]
        else:
            out.append((k, v))
    return out


def _plano(d: dict) -> bool:
    def ok(v):
        return _escalar(v) or (isinstance(v, list) and all(_escalar(x) for x in v))
    return all(ok(v) or (isinstance(v, dict) and all(ok(x) for x in v.values())) for v in d.values())


def _escrever_valor(e: Escritor, nome: str, caminho: list[str], v: Any, cabecalhos: list[list]) -> None:
    rotulo = " › ".join(caminho)
    base = f"tab:{nome}:" + ":".join(caminho)
    if _escalar(v):
        e.tab_escalar(rotulo, v, base)
    elif isinstance(v, list):
        if all(_escalar(x) for x in v):
            e.tab_lista(rotulo, v, base)
        elif all(isinstance(x, dict) for x in v):
            e.tab_grade(rotulo, [(str(i + 1), _achatar(x, cabecalhos)) for i, x in enumerate(v)], base)
        else:
            e.tab_escalar(rotulo, json.dumps(v, ensure_ascii=False), base)
    elif isinstance(v, dict):
        valores = list(v.values())
        if all(_escalar(x) for x in valores):
            e.tab_pares(rotulo, v, base)
        elif all(isinstance(x, list) and all(_escalar(y) for y in x) for x in valores):
            n = max(len(x) for x in valores)
            cab = next((c for c in cabecalhos if len(c) == n), None)
            e.tab_grade(rotulo, [(k, [(str(cab[i]) if cab else str(i + 1), y) for i, y in enumerate(x)])
                                 for k, x in v.items()], base)
        elif all(isinstance(x, dict) and _plano(x) for x in valores):
            registros = [(k, _achatar(x, cabecalhos)) for k, x in v.items()]
            if len({c for _, campos in registros for c, _ in campos}) <= 24:
                e.tab_grade(rotulo, registros, base)
            else:
                for k, x in v.items():
                    _escrever_valor(e, nome, caminho + [k], x, cabecalhos)
        else:
            for k, x in v.items():
                _escrever_valor(e, nome, caminho + [k], x, cabecalhos)


def escrever_tabelas(e: Escritor) -> None:
    e.titulo("6. Tabelas usadas pelo programa (dados/nbr5410)", ancora="tabelas")
    e.texto("Transcrição das tabelas que o programa consulta. 'normativa' = valor da NBR 5410 (ou da norma citada); "
            "'catalogo' = dado de fabricante/planilha; 'criterio_de_projeto' = escolha de projeto, não exigência da "
            "norma. As células verdes do desenvolvimento são buscadas aqui.", italico=True)
    for nome in listar_tabelas():
        t = carregar(nome)
        e.r += 1
        e.subtitulo(f"{t.get('tabela', nome)} — {t.get('titulo', '')}", ancora=f"tab:{nome}", indice=1)
        e.linha("Arquivo", "", f"quadros/dados/nbr5410/{nome}.json", tipo="texto")
        e.linha("Referência (item da norma)", "", t.get("item_norma") or "—", tipo="texto")
        e.linha("Natureza", "", t.get("natureza") or "—", tipo="texto")
        e.linha("Fonte", "", "", "", _texto_fonte(t.get("fonte")), tipo="texto")
        cabecalhos = [v for k, v in t.items() if k not in META and isinstance(v, list) and v
                      and all(isinstance(x, (str, int, float)) for x in v)]
        for k, v in t.items():
            if k not in META:
                _escrever_valor(e, nome, [k], v, cabecalhos)


def _tab(caminho: str) -> Any:
    """Valor de uma tabela pelo caminho 'nome:chave:chave…' (None se não existe)."""
    nome, *partes = caminho.split(":")
    v: Any = carregar(nome)
    for p in partes:
        if isinstance(v, dict) and p in v:
            v = v[p]
        else:
            return None
    return v


def _da_tabela(caminho: str, valor: Any) -> tuple[Any, str]:
    """Fórmula que busca a célula da tabela, se ela tem exatamente o valor do programa; senão, o próprio valor."""
    t = _tab(caminho)
    if isinstance(t, (int, float)) and isinstance(valor, (int, float)) and abs(float(t) - float(valor)) <= 1e-12:
        return "={tab:" + caminho + "}", "tabela"
    return valor, "entrada"


# ---------------------------------------------------------------------------------------- premissas e equações

def escrever_premissas(e: Escritor, projeto: Projeto) -> None:
    e.titulo("1. Premissas do projeto", ancora="premissas")
    e.linha("Nome do projeto", "", projeto.nome, tipo="entrada")
    lim = _tab(f"queda_tensao_limites:limite_total_por_origem:{projeto.origem_instalacao.value}") or {}
    e.linha("Origem da instalação", "", projeto.origem_instalacao.value, "", lim.get("descricao", ""),
            "NBR 5410:2004, 6.2.7.1", tipo="entrada", link="tab:queda_tensao_limites")
    t = projeto.transformador
    if t:
        e.linha("Transformador — potência", "S_n", t.potencia_kva, "kVA", "", "", tipo="entrada", formato="General")
        e.linha("Transformador — impedância", "z", t.impedancia_pct, "%", "", "", tipo="entrada", formato="General")
        e.linha("Transformador — perdas no cobre", "P_cu", t.perdas_cobre_w, "W", "", "", tipo="entrada")
    cfg = projeto.configuracao
    for campo, info in type(cfg).model_fields.items():
        v = getattr(cfg, campo)
        valor = v if isinstance(v, (int, float)) and not isinstance(v, bool) else texto_premissa(
            {getattr(k, "value", k): x for k, x in v.items()} if isinstance(v, dict) else getattr(v, "value", v))
        e.linha(info.description or campo.replace("_", " "), campo, valor, "", "", "premissa de projeto",
                tipo="entrada", formato="General")


def escrever_equacoes(e: Escritor) -> None:
    e.titulo("2. Equações usadas pelo programa", ancora="equacoes")
    e.cabecalho(["Grandeza", "Nº", "", "", "Equação", "Referência"])
    for ident, grandeza, eq, ref, tabela in EQUACOES:
        e.ancora(f"eq:{ident}")
        e.linha(grandeza, ident, "", "", eq, ref, link=f"tab:{tabela}" if tabela else None)


# ---------------------------------------------------------------------------------------- quadro

def _vref(nq: str, valor: float, v_f: float, v_l: float) -> str | float:
    if abs(valor - v_l) < 1e-9:
        return "={" + nq + ":VL}"
    if abs(valor - v_f) < 1e-9:
        return "={" + nq + ":Vf}"
    return valor


def _soma(refs: list[str]) -> str:
    if not refs:
        return "=0"
    partes = ["SUM(" + ",".join(refs[i:i + 200]) + ")" for i in range(0, len(refs), 200)]
    return "=" + "+".join(partes)


def escrever_potencias(e: Escritor, projeto: Projeto, resultado: ResultadoProjeto, q: Quadro) -> None:
    ident, rq = q.identificacao, resultado.quadros[q.identificacao]
    nq = f"q:{ident}"
    e.subtitulo(f"{ident} — potência e corrente de projeto de cada circuito", ancora=f"{nq}:potencias", indice=2)
    for c in q.circuitos:
        pc = rq.potencias_circuitos[c.numero]
        m = pc.memoria
        nc = f"{nq}:c{c.numero}"
        e.bloco(f"Circuito {c.numero} — {c.descricao}" + (" (reserva)" if c.reserva else ""), ancora=f"{nc}:pot")
        inicio = e.r + 1
        if c.cargas or c.quadro_alimentado:
            e.cabecalho(["Carga", "Tipo", "n", "P unit. (W)", "η", "FP", "P (W)  [E1]", "Q (var)  [E2]"])
            for k in c.cargas:
                e.cel(1, k.descricao + (" (FP presumido)" if k.fator_potencia_presumido else ""))
                e.cel(2, k.tipo.value)
                e.cel(3, k.quantidade, cor=COR["entrada"])
                e.cel(4, k.potencia_w, cor=COR["entrada"], formato="#,##0.00")
                e.cel(5, k.rendimento, cor=COR["entrada"], formato="General")
                e.cel(6, k.fator_potencia, cor=COR["entrada"], formato="General")
                e.cel(7, f"=C{e.r}*D{e.r}/E{e.r}", formato="#,##0.00")
                e.cel(8, f"=G{e.r}*TAN(ACOS(F{e.r}))", formato="#,##0.00")
                e.r += 1
            if c.quadro_alimentado:
                nj = f"q:{c.quadro_alimentado}"
                e.link(e.cel(1, f"Demanda do quadro {c.quadro_alimentado} (ver a seção dele)"), f"{nj}:demanda")
                e.cel(2, "quadro")
                e.cel(7, "={" + nj + ":Pdem}", formato="#,##0.00")
                e.cel(8, "={" + nj + ":Qdem}", formato="#,##0.00")
                e.r += 1
            fim = e.r - 1
            p, qv = f"=SUM(G{inicio}:G{fim})", f"=SUM(H{inicio}:H{fim})"
        else:
            e.texto("circuito reserva sem carga: entra na carga reserva do quadro (E6)", italico=True)
            p, qv = 0, 0
        e.linha("Potência ativa instalada", "P", p, "W", "Σ P_i", "E3", m["P_instalada_w"], nome=f"{nc}:Pi",
                link="eq:E3")
        e.linha("Potência reativa instalada", "Q", qv, "var", "Σ Q_i", "E3", m["Q_instalada_var"], nome=f"{nc}:Qi",
                link="eq:E3")
        e.linha("Potência aparente instalada", "S", "=SQRT({%s:Pi}^2+{%s:Qi}^2)" % (nc, nc), "VA", "√(P² + Q²)", "E3",
                m["S_instalada_va"], nome=f"{nc}:Si", link="eq:E3")
        e.linha("Fator de potência resultante", "FP", '=IF({%s:Si}>0,{%s:Pi}/{%s:Si},"—")' % (nc, nc, nc), "",
                "P / S", "E3", m["FP_resultante"], nome=f"{nc}:FP", link="eq:E3")
        e.linha("Fator de demanda do circuito", "FD", c.fator_demanda, "", "dado do circuito", "Anexo A, A.2.4",
                tipo="entrada", nome=f"{nc}:FD", formato="General")
        e.linha("Potência ativa de projeto", "P_proj", "={%s:Pi}*{%s:FD}" % (nc, nc), "W", "P × FD", "E4",
                m["P_projeto_w"], nome=f"{nc}:P", link="eq:E4")
        e.linha("Potência reativa de projeto", "Q_proj", "={%s:Qi}*{%s:FD}" % (nc, nc), "var", "Q × FD", "E4",
                m["Q_projeto_var"], nome=f"{nc}:Q", link="eq:E4")
        e.linha("Potência aparente de projeto", "S_proj", "=SQRT({%s:P}^2+{%s:Q}^2)" % (nc, nc), "VA",
                "√(P_proj² + Q_proj²)", "E4", m["S_projeto_va"], nome=f"{nc}:S", link="eq:E4")
        e.linha("Polos / fases", "", c.polos, "", "fases: " + "".join(c.fases), "", tipo="entrada", formato="General")
        if c.polos == 1:
            f, eq = "={%s:S}/{%s:Vf}" % (nc, nq), "I_b = S_proj / V_f"
        elif c.polos == 2:
            f, eq = "={%s:S}/{%s:VL}" % (nc, nq), "I_b = S_proj / V_L"
        else:
            f, eq = "={%s:S}/(SQRT(3)*{%s:VL})" % (nc, nq), "I_b = S_proj / (√3 × V_L)"
        e.linha("Corrente de projeto", "I_b", f, "A", eq, "NBR 5410:2004, 6.2.5 e A.2.1 — E5",
                corrente_projeto(pc.valor, c.polos, q.sistema_tensao).valor, nome=f"{nc}:Ib", link="eq:E5")


def escrever_demanda(e: Escritor, projeto: Projeto, resultado: ResultadoProjeto, q: Quadro) -> None:
    ident, rq = q.identificacao, resultado.quadros[q.identificacao]
    nq = f"q:{ident}"
    d, b = rq.demanda.memoria, rq.balanceamento.memoria
    e.subtitulo(f"{ident} — demanda, cargas por fase e corrente do alimentador", ancora=f"{nq}:demanda", indice=2)
    circ = [c for c in q.circuitos]
    e.linha("Potência ativa instalada (Σ circuitos)", "P_inst", _soma(["{%s:c%d:P}" % (nq, c.numero) for c in circ]),
            "W", "Σ P_proj dos circuitos", "E7", d["P_instalada_w"], nome=f"{nq}:Pinst", link="eq:E7")
    e.linha("Potência reativa instalada (Σ circuitos)", "Q_inst",
            _soma(["{%s:c%d:Q}" % (nq, c.numero) for c in circ]), "var", "Σ Q_proj dos circuitos", "E7",
            d["Q_instalada_var"], nome=f"{nq}:Qinst", link="eq:E7")
    e.linha("Potência aparente instalada", "S_inst", "=SQRT({%s:Pinst}^2+{%s:Qinst}^2)" % (nq, nq), "VA",
            "√(P² + Q²)", "E7", d["S_instalada_va"], nome=f"{nq}:Sinst", link="eq:E7")
    e.linha("FP do quadro (sem reserva)", "FP_q", '=IF({%s:Sinst}>0,{%s:Pinst}/{%s:Sinst},1)' % (nq, nq, nq), "",
            "P_inst / S_inst (1 se não há carga)", "E6", None, nome=f"{nq}:FPq", link="eq:E6")
    if q.reserva_va_total is not None:
        e.linha("Carga reserva global", "S_res", q.reserva_va_total, "VA", "informada para o quadro", "E6",
                d["S_reserva_va"], tipo="entrada", nome=f"{nq}:Sres", link="eq:E6")
    else:
        e.linha("Circuitos reserva sem carga", "n_res", d["n_reservas"], "", "", "", tipo="entrada",
                nome=f"{nq}:nres", formato="General")
        e.linha("Reserva por circuito reserva", "S_res,circ", q.reserva_va_por_circuito, "VA", "", "premissa do quadro",
                tipo="entrada", nome=f"{nq}:Sresc")
        e.linha("Carga reserva", "S_res", "={%s:nres}*{%s:Sresc}" % (nq, nq), "VA", "n_res × S_res,circ", "E6",
                d["S_reserva_va"], nome=f"{nq}:Sres", link="eq:E6")
    e.linha("Fator de demanda geral", "FD", q.fator_demanda_geral, "", "", "Anexo A, A.2.4", tipo="entrada",
            nome=f"{nq}:FD", formato="General")
    e.linha("Fator de diversidade", "F_div", q.fator_diversidade, "", "", "Anexo A, A.2.4", tipo="entrada",
            nome=f"{nq}:Fdiv", formato="General")
    e.linha("Potência ativa demandada", "P_dem",
            "=({%s:Pinst}+{%s:Sres}*{%s:FPq})*{%s:FD}/{%s:Fdiv}" % ((nq,) * 5), "W",
            "(P_inst + S_res × FP_q) × FD / F_div", "E6, E7", d["P_demandada_w"], nome=f"{nq}:Pdem", link="eq:E7")
    e.linha("Potência reativa demandada", "Q_dem",
            "=({%s:Qinst}+{%s:Sres}*SIN(ACOS({%s:FPq})))*{%s:FD}/{%s:Fdiv}" % ((nq,) * 5), "var",
            "(Q_inst + S_res × sen(arccos FP_q)) × FD / F_div", "E6, E7", d["Q_demandada_var"], nome=f"{nq}:Qdem",
            link="eq:E7")
    e.linha("Potência aparente demandada", "S_dem", "=SQRT({%s:Pdem}^2+{%s:Qdem}^2)" % (nq, nq), "VA",
            "√(P_dem² + Q_dem²)", "E7", d["S_demandada_va"], nome=f"{nq}:Sdem", link="eq:E7")
    e.linha("Fator de potência da demanda", "FP_dem", "={%s:Pdem}/{%s:Sdem}" % (nq, nq), "", "P_dem / S_dem", "E7",
            d["FP"], nome=f"{nq}:FPdem", link="eq:E7")
    for f in "ABC":
        refs = [f"{{{nq}:c{c.numero}:S}}/{len(c.fases)}" for c in circ if f in c.fases]
        e.linha(f"Carga na fase {f}", f"S_{f}", "=" + ("+".join(refs) if refs else "0"), "VA",
                "Σ S_proj / n_fases dos circuitos na fase", "E8", b["S_por_fase_va"][f], nome=f"{nq}:S{f}",
                link="eq:E8")
    sa, sb, sc = (f"{{{nq}:S{f}}}" for f in "ABC")
    e.linha("Desequilíbrio entre fases", "δ",
            f'=IF(MIN({sa},{sb},{sc})>0,100*(MAX({sa},{sb},{sc})-MIN({sa},{sb},{sc}))/MIN({sa},{sb},{sc}),"—")', "%",
            f"meta de projeto: {b['meta_projeto_pct']:g} %", "E9", b["desequilibrio_pct"], link="eq:E9")
    cm = rq.corrente_memoria
    e.linha("Corrente equilibrada", "I_eq", "={%s:Sdem}/(SQRT(3)*{%s:VL})" % (nq, nq), "A", "S_dem / (√3 × V_L)",
            "E10", cm["I_equilibrada_a"], nome=f"{nq}:Ieq", link="eq:E10")
    e.linha("Corrente da fase mais carregada", "I_fase",
            f"=(MAX({sa},{sb},{sc})+{{{nq}:Sres}}/3)*{{{nq}:FD}}/{{{nq}:Fdiv}}/{{{nq}:Vf}}", "A",
            "(S_f,máx + S_res / 3) × FD / F_div / V_f", "E10", cm["I_fase_mais_carregada_a"], nome=f"{nq}:Ifase",
            link="eq:E10")
    f = "={%s:Ieq}" % nq if cm["criterio"] == "equilibrada" else "=MAX({%s:Ieq},{%s:Ifase})" % (nq, nq)
    e.linha("Corrente do alimentador (quadro)", "I_q", f, "A", f"premissa: {cm['criterio'].replace('_', ' ')}", "E10",
            rq.corrente_alimentador_a, nome=f"{nq}:Ialim", link="eq:E10")


def escrever_quadro(e: Escritor, projeto: Projeto, resultado: ResultadoProjeto, q: Quadro, i: int) -> None:
    ident, rq = q.identificacao, resultado.quadros[q.identificacao]
    nq = f"q:{ident}"
    e.titulo(f"3.{i} Quadro {ident}" + (f" — {q.local}" if q.local else "") + f"  (status do programa: {rq.status})",
             ancora=nq)
    e.linha("Sistema de tensão", "", q.sistema_tensao.value, "V", "", "", tipo="entrada")
    e.linha("Tensão de fase", "V_f", q.sistema_tensao.tensao_fase, "V", "", "", tipo="entrada", nome=f"{nq}:Vf")
    e.linha("Tensão de linha", "V_L", q.sistema_tensao.tensao_linha, "V", "", "", tipo="entrada", nome=f"{nq}:VL")
    e.linha("Esquema de aterramento", "", q.esquema_aterramento.value, "", "", "NBR 5410:2004, 4.2.2.2",
            tipo="entrada")
    if q.quadro_montante:
        e.linha("Alimentado por", "", q.quadro_montante, "", "", "ver a seção do quadro montante", tipo="entrada",
                link=f"q:{q.quadro_montante}")
    escrever_potencias(e, projeto, resultado, q)
    escrever_demanda(e, projeto, resultado, q)

    e.subtitulo(f"{ident} — alimentador", ancora=f"{nq}:alim", indice=2)
    if q.quadro_montante is None:
        ib, eq_ib = "={%s:Ialim}" % nq, "I_q do quadro (quadro na origem)"
    else:
        q_m, c_m = circuito_que_alimenta(projeto, ident)
        nc_m = f"q:{q_m.identificacao}:c{c_m.numero}"
        if c_m.polos == 3:
            ib, eq_ib = "={%s:Ialim}*{%s:FD}" % (nq, nc_m), (f"I_q × FD do circuito {c_m.numero} de "
                                                            f"{q_m.identificacao}")
        else:
            ib, eq_ib = "={%s:Ib}" % nc_m, f"I_b do circuito {c_m.numero} de {q_m.identificacao}"
    escrever_linha(e, projeto, resultado, q, rq.alimentador, q.alimentador, f"l:{ident}:alim", ib, eq_ib,
                   "={%s:FPdem}" % nq, rq.demanda.memoria["FP"], alimentador=True)
    if rq.barramento is not None:
        bm = rq.barramento.memoria
        e.bloco("Barramento do quadro")
        e.linha("Corrente de referência (I_n do geral)", "I", bm["corrente_a"], "A", "", "E27", tipo="entrada",
                link="eq:E27")
        e.linha("Barra escolhida", "", f"{bm.get('dimensao_mm', '—')} mm ({bm.get('dimensao_pol', '—')}\")", "",
                f"configuração {bm['configuracao']}: capacidade {bm.get('capacidade_a', '—')} A", "catálogo",
                tipo="texto", link="tab:barramentos")

    e.subtitulo(f"{ident} — dimensionamento dos circuitos", ancora=f"{nq}:circuitos", indice=2)
    for c in q.circuitos:
        nc = f"{nq}:c{c.numero}"
        if c.quadro_alimentado:
            e.bloco(f"Circuito {c.numero} — {c.descricao}")
            e.texto(f"Alimenta o quadro {c.quadro_alimentado}: dimensionado como o alimentador dele (ver a seção do "
                    f"quadro {c.quadro_alimentado}).", italico=True, link=f"q:{c.quadro_alimentado}:alim")
            continue
        rl = rq.circuitos.get(c.numero)
        escrever_linha(e, projeto, resultado, q, rl, entrada_efetiva(projeto, c), f"l:{ident}:c{c.numero}",
                       "={%s:Ib}" % nc, "I_b do circuito (acima)", "={%s:FP}" % nc,
                       rq.potencias_circuitos[c.numero].memoria["FP_resultante"], circuito=c)


# ---------------------------------------------------------------------------------------- uma linha

def _mensagens(rl: ResultadoLinha) -> list[str]:
    vistos: list[str] = []
    fontes = [rl.protecao] if rl.protecao else []
    fontes += list(rl.criterios.values())
    for r in fontes:
        for m in r.avisos:
            if m.nivel != Nivel.INFO and str(m) not in vistos:
                vistos.append(str(m))
    for m in rl.mensagens_extra:
        if m.nivel != Nivel.INFO and str(m) not in vistos:
            vistos.append(str(m))
    return vistos


def escrever_linha(e: Escritor, projeto: Projeto, resultado: ResultadoProjeto, q: Quadro, rl: ResultadoLinha | None,
                   entrada, nl: str, ib: str, eq_ib: str, fp_ref: str, fp_valor: float | None, *,
                   alimentador: bool = False, circuito: Circuito | None = None) -> None:
    ident = q.identificacao
    nq = f"q:{ident}"
    titulo = f"Alimentador de {ident}" if alimentador else f"Circuito {circuito.numero} — {circuito.descricao}"
    e.bloco(f"{titulo} — dimensionamento" + (f"  (status: {_status(rl)})" if rl else ""), ancora=nl)
    if rl is None:
        e.texto("linha sem resultado do programa", italico=True)
        return
    if rl.protecao is None:
        e.texto("; ".join(m.texto for m in rl.mensagens_extra) or "linha não dimensionada", italico=True)
        return

    # dados da linha
    e.linha("Comprimento", "L", entrada.comprimento_m, "m", "", "", tipo="entrada", nome=f"{nl}:L")
    e.linha("Método de referência / arranjo", "", f"{entrada.metodo_referencia.value} / {entrada.arranjo.value}", "",
            "", "NBR 5410:2004, 6.2.5.1 (Tabela 33)", tipo="entrada")
    e.linha("Isolação", "", f"{entrada.isolacao.value} {entrada.tensao_isolamento.value}", "", "", "", tipo="entrada")
    e.linha("Condutores em paralelo por fase", "n", entrada.condutores_paralelo, "", "", "NBR 5410:2004, 6.2.5.7",
            tipo="entrada", nome=f"{nl}:n", formato="General")
    e.linha("Corrente de projeto", "I_b", ib, "A", eq_ib, "E5 / E10", rl.corrente_projeto_a, nome=f"{nl}:Ib",
            link="eq:E5")

    # 1. proteção
    p = rl.protecao
    pm = p.memoria
    if p.valor is None:
        e.texto("nenhum valor da série atende I_b: " + "; ".join(m.texto for m in p.avisos), italico=True, cor="C00000")
        return
    e.linha("Corrente nominal da proteção", "I_n", p.valor, "A",
            f"{pm.get('origem', '')} ; dispositivo: {pm.get('dispositivo', '').replace('_', ' ')}",
            f"{p.item_norma} — {pm.get('fonte_serie', '')}", tipo="entrada", nome=f"{nl}:In", link="tab:disjuntores",
            formato="General")
    if pm.get("I_r_a"):
        e.linha("Corrente de regulagem", "I_r", pm["I_r_a"], "A", "ajuste da unidade térmica", "", tipo="entrada",
                nome=f"{nl}:Ir")
    e.verificacao("Proteção: I_b ≤ I_n", "{%s:Ib}<={%s:In}" % (nl, nl), "I_b ≤ I_n (E11)",
                  rl.corrente_projeto_a <= p.valor + 1e-9, p.item_norma, veredito(p), "eq:E11")
    if rl.secao_fase is None:
        for t in _mensagens(rl):
            e.texto(t, italico=True, cor="C00000")
        return

    # 2. ampacidade
    sel, ver = rl.criterios["dimensionamento_ampacidade"], rl.criterios["capacidade_de_conducao"]
    m, v = sel.memoria, ver.memoria
    tab_amp = "tabela_36_ampacidade_pvc" if m["isolacao"] == Isolacao.PVC.value else "tabela_37_ampacidade_epr_xlpe"
    nomes_tab = {"Tabela 40": "tabela_40_temperatura", "Tabela 41": "tabela_41_resistividade_solo",
                 "Tabela 42": "tabela_42_agrupamento", "Tabela 43": "tabela_43_agrupamento_camadas",
                 "Tabela 44": "tabela_44_agrupamento_diretamente_enterrados",
                 "Tabela 45": "tabela_45_agrupamento_dutos_enterrados", "Tabela 46": "tabela_46_condutores_carregados",
                 "Correção de profundidade": "correcao_profundidade"}
    for fator in ("FCT", "FCA", "FCN", "FCR", "FCP"):
        fm = v["fatores"][fator]
        alvo = next((n for k, n in nomes_tab.items() if str(fm["tabela"]).startswith(k)), None)
        valor, tipo = fm["valor"], "entrada"
        if fator == "FCT" and fm["tabela"] == "Tabela 40":
            lugar = "subterranea" if entrada.linha_subterranea else "nao_subterranea"
            iso = "PVC" if entrada.isolacao == Isolacao.PVC else "EPR/XLPE"
            valor, tipo = _da_tabela(f"tabela_40_temperatura:valores:{lugar}:{format(entrada.temperatura_ambiente_c, 'g')}"
                                     f":{iso}", fm["valor"])
        e.linha(f"Fator {fator}", fator, valor, "", f"{fm['detalhe']} ({fm['natureza'].replace('_', ' ')})",
                f"{fm['tabela']}", fm["valor"] if tipo == "tabela" else None, tipo=tipo, nome=f"{nl}:{fator}",
                link=f"tab:{alvo}" if alvo else None, formato="0.000")
    e.linha("Produto dos fatores", "Π", fx(nl, "=<FCT>*<FCA>*<FCN>*<FCR>*<FCP>"), "", "FCT × FCA × FCN × FCR × FCP",
            "E12", v["fatores"]["produto"], nome=f"{nl}:Pi", link="eq:E12")
    iref = "={%s:In}" % nl if m["origem_corrente_referencia"].startswith("I_n") else m["corrente_referencia_a"]
    e.linha("Corrente de referência", "I_ref", iref, "A", m["origem_corrente_referencia"], "NBR 5410:2004, 5.3.4.1",
            m["corrente_referencia_a"], nome=f"{nl}:Iref")
    e.linha("Corrente a buscar na tabela", "I_tabela", "={%s:Iref}/({%s:n}*{%s:Pi})" % (nl, nl, nl), "A",
            "I_ref / (n × Π)", "E13", m["I_tabela_a"], nome=f"{nl}:Itab", link="eq:E13")
    e.linha("Coluna da tabela de ampacidade", "", m["coluna"], "",
            f"{m['condutores_carregados']} condutores carregados ({m['esquema_tabela_46'].replace('_', ' ')})",
            f"{m['tabela_ampacidade']} ; Tabela 46", tipo="texto", link=f"tab:{tab_amp}")
    base_amp = f"tab:{tab_amp}:valores"
    col = "{" + f"{base_amp}:#col:{m['coluna']}" + "}"
    linhas_amp = "{" + f"{base_amp}:#linhas" + "}"
    com = "{tab:secoes_comerciais:secoes:#lista}"
    e.linha("Seção pela capacidade de condução", "S_amp",
            f"=INDEX({com},MATCH(TRUE,INDEX({com}>=INDEX({linhas_amp},MATCH(TRUE,INDEX({col}>={{{nl}:Itab}},0),0)),0),0))",
            "mm²", f"menor seção comercial com I_z,tab ≥ I_tabela (coluna {m['coluna']})",
            f"E13 — {m['tabela_ampacidade']}", sel.valor, tipo="tabela", nome=f"{nl}:Samp", link=f"tab:{tab_amp}")

    # seções exigidas e adotada
    sm = rl.criterios["secao_minima"]
    classe = sm.memoria.get("classificacao")
    valor, tipo = _da_tabela(f"tabela_47_secao_minima:instalacoes_fixas_condutores_isolados:{classe}:cobre",
                             sm.memoria["secao_minima_mm2"])
    e.linha("Seção mínima", "S_mín", valor, "mm²", f"circuito de {classe} (tipos: "
            f"{', '.join(sm.memoria.get('tipos_de_carga', []))})", "NBR 5410:2004, 6.2.6.1.1 — Tabela 47",
            sm.memoria["secao_minima_mm2"], tipo=tipo, nome=f"{nl}:Smin", link="tab:tabela_47_secao_minima")
    qsel = rl.criterios["dimensionamento_queda"]
    iteracao = " ; ".join(f"{x['secao_mm2']:g} mm² → {x['dV_pct']:.3f} %" for x in qsel.memoria.get("iteracao", []))
    e.linha("Seção pela queda de tensão", "S_ΔV", rl.exigencias.get("queda_de_tensao"), "mm²",
            f"menor seção com ΔV% ≤ limite (E17), por iteração: {iteracao}", "E17", tipo="entrada",
            nome=f"{nl}:Squeda", link="eq:E17")
    e.linha("Seção pelo curto-circuito", "S_cc", rl.exigencias.get("curto_circuito"), "mm²",
            "seção comercial ≥ S_mín do curto (abaixo), quando maior que as outras; vazio = não exigiu", "E21",
            tipo="entrada", nome=f"{nl}:Scc", link="eq:E21")
    refs = [f"{{{nl}:Smin}}", f"{{{nl}:Samp}}", f"{{{nl}:Squeda}}", f"{{{nl}:Scc}}"]
    if rl.exigencias.get("protecao_choque") is not None:
        e.linha("Seção elevada pelo seccionamento automático", "S_choque", rl.exigencias["protecao_choque"], "mm²",
                "próxima seção até I_falta ≥ I_a (E23)", "E23", tipo="entrada", nome=f"{nl}:Schoque", link="eq:E23")
        refs.append(f"{{{nl}:Schoque}}")
    e.linha("Seção adotada (fase)", "S", f"=MAX({','.join(refs)})", "mm²", "maior das seções exigidas",
            "roteiro 13 (critério dominante: " + ", ".join(nome_criterio(d) for d in rl.dominantes) + ")",
            rl.secao_fase, nome=f"{nl}:S")

    # verificação na seção adotada
    e.linha("Capacidade tabelada na seção adotada", "I_z,tab",
            f"=INDEX({col},MATCH({{{nl}:S}},{linhas_amp},0))", "A", f"coluna {m['coluna']}", m["tabela_ampacidade"],
            v["I_z_tab_a"], tipo="tabela", nome=f"{nl}:Iztab", link=f"tab:{tab_amp}")
    e.linha("Capacidade corrigida", "I_z", "={%s:Iztab}*{%s:Pi}*{%s:n}" % (nl, nl, nl), "A", "I_z,tab × Π × n",
            "E14", v["I_z_a"], nome=f"{nl}:Iz", link="eq:E14")
    so = rl.criterios["sobrecarga"]
    sm_ = so.memoria
    aj = "{%s:Ir}" % nl if sm_.get("corrente_ajuste") == "I_r" and pm.get("I_r_a") else "{%s:In}" % nl
    e.verificacao("Capacidade: I_n ≤ I_z", f"{aj}<={{{nl}:Iz}}", "I_n (ou I_r) ≤ I_z (E14)",
                  sm_["I_r_a" if sm_.get("corrente_ajuste") == "I_r" else "I_n_a"] <= v["I_z_a"] + 1e-9,
                  ver.item_norma, veredito(ver), "eq:E14")
    disp = entrada.dispositivo.value
    k2, tipo = _da_tabela(f"dispositivos_protecao:dispositivos:{disp}:i2_sobre_in", sm_["fator_I2"])
    e.linha("Fator da corrente convencional de atuação", "k₂", k2, "", sm_.get("fonte_I2", ""), "E15",
            sm_["fator_I2"] if tipo == "tabela" else None, tipo=tipo, nome=f"{nl}:k2", link="tab:dispositivos_protecao",
            formato="General")
    e.linha("Corrente convencional de atuação", "I_2", f"={{{nl}:k2}}*{aj}", "A", "k₂ × I_n", "E15", sm_["I_2_a"],
            nome=f"{nl}:I2", link="eq:E15")
    f145, tipo = _da_tabela("dispositivos_protecao:condicao_sobrecarga:fator_iz", 1.45)
    e.linha("Limite de sobrecarga", "1,45 I_z", (f"={{tab:dispositivos_protecao:condicao_sobrecarga:fator_iz}}"
                                                f"*{{{nl}:Iz}}") if tipo == "tabela" else f"=1.45*{{{nl}:Iz}}",
            "A", "1,45 × I_z", "NBR 5410:2004, 5.3.4.1 c)", sm_["limite_I2_a"], nome=f"{nl}:lim2",
            link="tab:dispositivos_protecao")
    e.verificacao("Sobrecarga: I_2 ≤ 1,45 I_z", "{%s:I2}<={%s:lim2}" % (nl, nl), "I_2 ≤ 1,45 × I_z (E15)",
                  sm_["I_2_a"] <= sm_["limite_I2_a"] + 1e-9, so.item_norma, veredito(so), "eq:E15")

    _escrever_queda(e, projeto, q, rl, entrada, nl, fp_ref, fp_valor, alimentador)
    _escrever_curto(e, rl, entrada, nl)
    _escrever_choque(e, rl, nl, nq)

    # neutro, PE, eletroduto: blocos do programa (texto)
    for b in memoria_linha(rl):
        if b.titulo.startswith(("Condutor neutro", "Condutor de proteção", "Eletroduto", "Raio", "4b.")):
            e.linha(b.titulo.removeprefix("4b. "), "", b.resultado or "—", "",
                    " ; ".join([b.formula, *b.valores]) + f" — veredito do programa: {b.veredito}",
                    b.item_norma + (f" — {b.tabela}" if b.tabela else ""), tipo="texto")
    e.linha("Cabos", "", rl.descricao_cabos, "", "fase + neutro + PE", "", tipo="texto")
    msgs = _mensagens(rl)
    if msgs:
        e.texto("Mensagens do programa para esta linha:", italico=True, negrito=True)
        for t in msgs:
            e.texto("• " + t, italico=True, cor="C00000" if t.startswith("ERRO") else "7F6000")


def _status(rl: ResultadoLinha) -> str:
    vs = {veredito(r) for r in rl.criterios.values()} | ({veredito(rl.protecao)} if rl.protecao else set())
    niveis = {m.nivel for m in rl.mensagens_extra}
    if "ERRO" in vs or Nivel.ERRO in niveis:
        return "ERRO"
    return "AVISO" if "AVISO" in vs or Nivel.AVISO in niveis else "OK"


def _escrever_queda(e: Escritor, projeto: Projeto, q: Quadro, rl: ResultadoLinha, entrada, nl: str, fp_ref: str,
                    fp_valor: float | None, alimentador: bool) -> None:
    nq = f"q:{q.identificacao}"
    qv = rl.criterios["queda_de_tensao"]
    v, lim = qv.memoria, qv.memoria["limite"]
    rcc, tipo = _da_tabela(f"resistencia_reatancia:r_cc_20_ohm_km:{format(rl.secao_fase, 'g')}", v["R_cc_20_ohm_km"])
    if tipo == "tabela":
        rcc = ("=INDEX({tab:resistencia_reatancia:r_cc_20_ohm_km:#valores},MATCH({%s:S},"
               "{tab:resistencia_reatancia:r_cc_20_ohm_km:#chaves},0))" % nl)
    e.linha("Resistência em c.c. a 20 °C", "R_cc,20", rcc, "Ω/km", "na seção adotada",
            "NBR NM 280 / IEC 60228", v["R_cc_20_ohm_km"], tipo=tipo, nome=f"{nl}:R20",
            link="tab:resistencia_reatancia")
    alfa, tipo = _da_tabela("resistencia_reatancia:alfa_cobre_20c", 0.00393)
    e.linha("Coeficiente de temperatura do cobre", "α", alfa, "1/°C", "", "resistência e reatância", tipo=tipo,
            nome=f"{nl}:alfa", link="tab:resistencia_reatancia")
    e.linha("Temperatura do condutor", "θ", v["theta_c"], "°C", v.get("origem_theta", ""), "Tabela 35",
            tipo="entrada", nome=f"{nl}:theta", link="tab:tabela_35_temperaturas")
    e.linha("Resistência em c.c. a θ", "R_cc,θ", "={%s:R20}*(1+{%s:alfa}*({%s:theta}-20))" % (nl, nl, nl), "Ω/km",
            "R_cc,20 × [1 + α (θ − 20)]", "E16", v["R_cc_theta_ohm_km"], nome=f"{nl}:Rt", link="eq:E16")
    e.linha("Efeito pelicular", "y_s", v["y_s"], "", "só a partir de 240 mm² (IEC 60287-1-1)", "E16", tipo="entrada",
            nome=f"{nl}:ys", formato="0.0000")
    e.linha("Resistência em c.a.", "R_ca", "={%s:Rt}*(1+{%s:ys})" % (nl, nl), "Ω/km", "R_cc,θ × (1 + y_s)", "E16",
            v["R_ca_ohm_km"], nome=f"{nl}:Rca", link="eq:E16")
    e.linha("Reatância indutiva", "X_L", v["X_L_ohm_km"], "Ω/km", v.get("origem_X_L", ""), "resistência e reatância",
            tipo="entrada", nome=f"{nl}:XL", link="tab:resistencia_reatancia")
    e.linha("Resistência equivalente", "R_eq", "={%s:Rca}/{%s:n}" % (nl, nl), "Ω/km", "R_ca / n", "E17",
            v["R_equivalente_ohm_km"], nome=f"{nl}:Req", link="eq:E17")
    e.linha("Reatância equivalente", "X_eq", "={%s:XL}/{%s:n}" % (nl, nl), "Ω/km", "X_L / n", "E17",
            v["X_equivalente_ohm_km"], nome=f"{nl}:Xeq", link="eq:E17")
    k = "=SQRT(3)" if abs(v["k"] - RAIZ3) < 1e-9 else v["k"]
    e.linha("Fator do circuito", "k", k, "", "2 para 1 ou 2 fases (ida e volta) ; √3 para 3 fases", "E17", v["k"],
            tipo="formula" if isinstance(k, str) else "entrada", nome=f"{nl}:k", link="eq:E17")
    vf, vl = q.sistema_tensao.tensao_fase, q.sistema_tensao.tensao_linha
    e.linha("Tensão de referência", "V_ref", _vref(nq, v["V_ref"], vf, vl), "V", "fase (1 polo) ou linha", "E17",
            v["V_ref"], nome=f"{nl}:V")
    i = "={%s:Ib}" % nl if abs(v["I_a"] - rl.corrente_projeto_a) < 1e-9 else (
        "={%s:In}" % nl if rl.protecao and abs(v["I_a"] - rl.protecao.valor) < 1e-9 else v["I_a"])
    e.linha("Corrente na queda", "I", i, "A", f"premissa: {projeto.configuracao.corrente_queda}", "E17", v["I_a"],
            nome=f"{nl}:I")
    e.linha("Comprimento", "L", "={%s:L}/1000" % nl, "km", "L / 1000", "", v["L_km"], nome=f"{nl}:Lkm")
    cos = fp_ref if fp_valor is not None and abs(v["cos_phi"] - fp_valor) < 1e-12 else v["cos_phi"]
    e.linha("Fator de potência", "cos φ", cos, "", "da carga do circuito / da demanda do quadro", "E3 / E7",
            v["cos_phi"], nome=f"{nl}:cos")
    e.linha("Seno", "sen φ", "=SQRT(1-{%s:cos}^2)" % nl, "", "√(1 − cos² φ)", "", v["sen_phi"], nome=f"{nl}:sen")
    e.linha("Queda de tensão", "ΔV", fx(nl, "=<k>*<I>*<Lkm>*(<Req>*<cos>+<Xeq>*<sen>)"), "V", "k × I × L × (R_eq cos φ + X_eq sen φ)", "E17", v["dV_v"], nome=f"{nl}:dV",
            link="eq:E17")
    e.linha("Queda de tensão percentual", "ΔV%", "=100*{%s:dV}/{%s:V}" % (nl, nl), "%", "100 × ΔV / V_ref", "E17",
            v["dV_pct"], nome=f"{nl}:dVp", link="eq:E17")
    e.linha("Limite do trecho", "ΔV%_máx", lim["valor_pct"], "%",
            f"{lim['origem']} (projeto {lim['projeto_pct']:g} % ; normativo {lim['normativo_pct']:g} %)",
            "NBR 5410:2004, 6.2.7", tipo="entrada", nome=f"{nl}:lim", link="tab:queda_tensao_limites")
    e.verificacao("Queda no trecho: ΔV% ≤ limite", "{%s:dVp}<={%s:lim}+1E-9" % (nl, nl), "ΔV% ≤ ΔV%_máx (E17)",
                  v["dV_pct"] <= lim["valor_pct"] + 1e-9, qv.item_norma, veredito(qv), "eq:E17")
    ac = rl.criterios["queda_acumulada"]
    a = ac.memoria
    if alimentador and not q.quadro_montante:
        mont, txt = a["queda_montante_pct"], "informada (quadro na origem)"
    else:
        barra, dono = (f"q:{q.quadro_montante}:dVbarra", q.quadro_montante) if alimentador else \
            (f"{nq}:dVbarra", q.identificacao)
        if barra in e.nomes:
            mont, txt = "={%s}" % barra, f"queda no barramento de {dono}"
        else:                    # alimentador de 'dono' sem seção adotada: a queda dele não foi calculada
            mont, txt = a["queda_montante_pct"], (f"alimentador de {dono} sem seção adotada: queda dele não "
                                                  "calculada; o programa usa este valor")
    e.linha("Queda a montante", "ΔV%_mont", mont, "%", txt, "E18", a["queda_montante_pct"],
            tipo="entrada" if isinstance(mont, (int, float)) else "formula", nome=f"{nl}:dVm", link="eq:E18")
    e.linha("Queda acumulada", "ΔV%_total", "={%s:dVm}+{%s:dVp}" % (nl, nl), "%", "ΔV%_mont + ΔV%", "E18",
            a["queda_total_pct"], nome=f"{nl}:dVt", link="eq:E18")
    if alimentador:
        e.nomes[f"{nq}:dVbarra"] = e.nomes[f"{nl}:dVt"]
    e.linha("Limite acumulado", "", a["limite_total_pct"], "%",
            f"origem {projeto.origem_instalacao.value} + suplementação de {a['suplementacao_pct']:g} %",
            "NBR 5410:2004, 6.2.7.1", tipo="entrada", nome=f"{nl}:limt", link="tab:queda_tensao_limites")
    ok = a["queda_total_pct"] <= a["limite_total_pct"] + 1e-9
    if a.get("limite_terminal_pct"):
        e.linha("Limite do trecho terminal", "", a["limite_terminal_pct"], "%", "", "NBR 5410:2004, 6.2.7.2",
                tipo="entrada", nome=f"{nl}:limterm", link="tab:queda_tensao_limites")
        cond = fx(nl, "AND(<dVt><=<limt>+1E-9,<dVp><=<limterm>+1E-9)")
        ok = ok and a["queda_trecho_pct"] <= a["limite_terminal_pct"] + 1e-9
    else:
        cond = "{%s:dVt}<={%s:limt}+1E-9" % (nl, nl)
    e.verificacao("Queda acumulada ≤ limites", cond, "ΔV%_total ≤ limite (E18)", ok, ac.item_norma, veredito(ac),
                  "eq:E18")


def _escrever_curto(e: Escritor, rl: ResultadoLinha, entrada, nl: str) -> None:
    cc = rl.criterios["curto_circuito_fase"]
    m = cc.memoria
    if not cc.verificado or "k" not in m:
        texto = "; ".join(x.texto for x in cc.avisos) or "não verificado"
        e.linha("Curto-circuito (fase)", "", "não verificado", "", texto, cc.item_norma, tipo="texto")
        return
    chave = "EPR/XLPE" if entrada.isolacao == Isolacao.EPR_XLPE else (
        "PVC_ate_300" if rl.secao_fase <= 300 else "PVC_acima_300")
    kk, tipo = _da_tabela("curto_circuito:constantes_material:cobre:K", 226)
    e.linha("Constante do material (cobre)", "K", kk, "", "", "IEC 60949", tipo=tipo, nome=f"{nl}:K",
            link="tab:curto_circuito", formato="General")
    beta, tipo = _da_tabela("curto_circuito:constantes_material:cobre:beta_c", 234.5)
    e.linha("Constante do material (cobre)", "β", beta, "°C", "", "IEC 60949", tipo=tipo, nome=f"{nl}:beta",
            link="tab:curto_circuito")
    ti, tipo = _da_tabela(f"curto_circuito:temperaturas_c:{chave}:inicial_fase", m["theta_i_c"])
    e.linha("Temperatura inicial", "θ_i", ti, "°C", chave, "Tabela 35", tipo=tipo, nome=f"{nl}:ti",
            link="tab:curto_circuito")
    tf, tipo = _da_tabela(f"curto_circuito:temperaturas_c:{chave}:final", m["theta_f_c"])
    e.linha("Temperatura final", "θ_f", tf, "°C", chave, "Tabela 35", tipo=tipo, nome=f"{nl}:tf",
            link="tab:curto_circuito")
    e.linha("Fator k", "k", fx(nl, "=<K>*SQRT(LN((<tf>+<beta>)/(<ti>+<beta>)))"),
            "", "K √ln[(θ_f + β)/(θ_i + β)]", "E20", m["k"], nome=f"{nl}:kcc", link="eq:E20")
    c = m.get("correntes", {})
    e.linha("I_cc máxima (início do trecho)", "I_cc,máx", m["I_cc_max_a"], "A", f"fonte: {c.get('fonte', '—')}",
            "E22", tipo="entrada", nome=f"{nl}:Imax", link="eq:E22")
    e.linha("I_cc mínima (fim do trecho)", "I_cc,mín", m["I_cc_min_a"], "A", c.get("Icc_min_tipo", ""), "E22",
            tipo="entrada", nome=f"{nl}:Imin", link="eq:E22")
    refs = []
    if "S_min_Icc_max_mm2" in m:
        e.linha("Tempo de atuação", "t", m["tempo_informado_s"], "s", "informado", "", tipo="entrada", nome=f"{nl}:t")
        e.linha("Seção mínima (I_cc máx)", "S_cc1", fx(nl, "=<Imax>*SQRT(<t>)/<kcc>"), "mm²",
                "I_cc,máx √t / k", "E21", m["S_min_Icc_max_mm2"], nome=f"{nl}:Scc1", link="eq:E21",
                formato="0.000")
        refs.append(f"{{{nl}:Scc1}}")
    if "S_min_curva_termica_mm2" in m:
        e.linha("Tempo máximo na curva térmica", "t_máx", 5, "s", m.get("disparo", ""), "Anexo A, A.7.4",
                tipo="entrada", nome=f"{nl}:t5")
        e.linha("Seção mínima (I_cc mín na curva térmica)", "S_cc2",
                fx(nl, "=<Imin>*SQRT(<t5>)/<kcc>"), "mm²", "I_cc,mín √t_máx / k", "E21",
                m["S_min_curva_termica_mm2"], nome=f"{nl}:Scc2", link="eq:E21", formato="0.000")
        refs.append(f"{{{nl}:Scc2}}")
    e.linha("Seção mínima pelo curto", "S_cc", f"=MAX({','.join(refs)})", "mm²", m.get("motivo", ""), "E21",
            m["S_min_mm2"], nome=f"{nl}:Sccmin", link="eq:E21", formato="0.000")
    e.verificacao("Curto-circuito: S ≥ S_cc", "{%s:S}>={%s:Sccmin}-1E-9" % (nl, nl), "S ≥ S_cc (E21)",
                  rl.secao_fase >= m["S_min_mm2"] - 1e-9, cc.item_norma, veredito(cc), "eq:E21")


def _escrever_choque(e: Escritor, rl: ResultadoLinha, nl: str, nq: str) -> None:
    ch = rl.criterios["protecao_choque"]
    m = ch.memoria
    if "I_falta_a" not in m:
        texto = "; ".join(x.texto for x in ch.avisos) or "não verificado"
        e.linha("Seccionamento automático", "", "não verificado", "", texto, ch.item_norma, tipo="texto")
        return
    cd = m["condutores"]
    e.linha("Resistência da fase (θ)", "R_f", cd["R_fase_ohm_km"], "Ω/km", f"θ = {cd['theta_fase_c']:g} °C", "E16",
            tipo="entrada", nome=f"{nl}:Rf")
    e.linha("Resistência do PE (θ)", "R_PE", cd["R_pe_ohm_km"], "Ω/km", f"θ = {cd['theta_pe_c']:g} °C", "E16",
            tipo="entrada", nome=f"{nl}:Rpe")
    e.linha("Reatância (fase e retorno)", "X", cd["X_ohm_km"], "Ω/km", cd.get("origem_X", ""), "", tipo="entrada",
            nome=f"{nl}:Xc")
    n = cd.get("condutores_paralelo", 1)
    e.linha("Resistência do cabo no laço", "R_cabo", fx(nl, "=<Lkm>*(<Rf>+<Rpe>)"), "Ω",
            "L × (R_f + R_PE)" + (f" (valores por condutor equivalente, n = {n})" if n > 1 else ""), "E23",
            m["R_cabo_ohm"], nome=f"{nl}:Rcabo", link="eq:E23")
    e.linha("Reatância do cabo no laço", "X_cabo", fx(nl, "=<Lkm>*2*<Xc>"), "Ω", "L × (X_f + X_PE)",
            "E23", m["X_cabo_ohm"], nome=f"{nl}:Xcabo", link="eq:E23")
    e.linha("Tensão fase-terra", "U_o", "={%s:Vf}" % nq, "V", "", "", m["U_o_v"], nome=f"{nl}:Uo")
    if m.get("Z_s_ohm") is None:
        e.linha("Fração convencional de U_o", "", m["fracao_convencional"], "", "impedância da fonte desconhecida",
                "Anexo A, A.8", tipo="entrada", nome=f"{nl}:frac", formato="General")
        e.linha("Corrente de falta", "I_falta", fx(nl, "=<frac>*<Uo>/<Rcabo>"), "A",
                "0,8 × U_o / R_cabo", "E23", m["I_falta_a"], nome=f"{nl}:If", link="eq:E23")
    else:
        e.linha("Resistência da fonte no laço", "R_fonte", m["R_laco_ohm"] - m["R_cabo_ohm"], "Ω", m["metodo"], "E22",
                tipo="entrada", nome=f"{nl}:Rfo")
        e.linha("Reatância da fonte no laço", "X_fonte", m["X_laco_ohm"] - m["X_cabo_ohm"], "Ω", "", "E22",
                tipo="entrada", nome=f"{nl}:Xfo")
        if "soma de módulos" in m["metodo"]:
            z = fx(nl, "=SQRT(<Rfo>^2+<Xfo>^2)+SQRT(<Rcabo>^2+<Xcabo>^2)")
            eq = "|Z_fonte| + |Z_cabo| (ângulo da fonte desconhecido)"
        else:
            z = fx(nl, "=SQRT((<Rfo>+<Rcabo>)^2+(<Xfo>+<Xcabo>)^2)")
            eq = "√[(R_fonte + R_cabo)² + (X_fonte + X_cabo)²]"
        e.linha("Impedância do laço", "Z_s", z, "Ω", eq, "E23", m["Z_s_ohm"], nome=f"{nl}:Zs", link="eq:E23")
        e.linha("Corrente de falta", "I_falta", "={%s:Uo}/{%s:Zs}" % (nl, nl), "A", "U_o / Z_s", "E23", m["I_falta_a"],
                nome=f"{nl}:If", link="eq:E23")
    e.linha("Tempo máximo de seccionamento", "t_máx", m.get("tempo_maximo_s"), "s", m.get("origem_tempo", ""),
            "NBR 5410:2004, 5.1.2.2.4 — Tabela 25", tipo="entrada", link="tab:tabela_25_tempos_seccionamento")
    if m.get("I_a_a"):
        e.linha("Corrente que garante a atuação", "I_a", m["I_a_a"], "A", m.get("origem_I_a", ""), "E23",
                tipo="entrada", nome=f"{nl}:Ia")
        e.verificacao("Seccionamento: I_falta ≥ I_a", "{%s:If}>={%s:Ia}" % (nl, nl), "I_falta ≥ I_a (E23)",
                      m["I_falta_a"] >= m["I_a_a"] - 1e-9, ch.item_norma, veredito(ch), "eq:E23")
    else:
        e.linha("Corrente que garante a atuação", "I_a", "—", "",
                f"{m.get('origem_I_a', '')} — atuação não verificada (veredito do programa: {veredito(ch)})",
                ch.item_norma, tipo="texto")


# ---------------------------------------------------------------------------------------- comparação QLF

def escrever_comparacao_qlf(e: Escritor, wb, projeto: Projeto, resultado: ResultadoProjeto,
                            abas_qlf: dict[str, str]) -> None:
    from quadros.io.importar_qlf import layout_qlf
    from quadros.io.importar_quadro import _achar_colunas
    lay = layout_qlf()
    e.titulo("4. Comparação com as fórmulas da planilha (modelo QLF)", ancora="comparacao")
    e.texto("As colunas 'planilha' leem a aba do quadro. As fórmulas do modelo usam a ampacidade B1 em PVC (aba R E X), "
            "a corrente arredondada a 0,1 A e a queda com R e X fixos; o programa usa o método, a isolação e os fatores "
            "de cada linha. Diferença aqui não é erro do programa: é a diferença entre os dois métodos.", italico=True)
    for ident, aba in abas_qlf.items():
        ws = wb[aba]
        cols = _achar_colunas(ws, lay["campos_calculados"])
        rq = resultado.quadros[ident]
        q = projeto.quadro(ident)
        e.subtitulo(f"Quadro {ident} — aba '{aba}'", ancora=f"cmp:{ident}", indice=1)
        e.cabecalho(["Circuito", "I_b programa (A)", "I_b planilha (A)", "I_n programa (A)", "I_n planilha (A)",
                     "S programa (mm²)", "S planilha (mm²)", "ΔV% programa", "ΔV% planilha"])
        aba_ref = "'" + aba.replace("'", "''") + "'"

        def ref(campo: str, linha: int) -> str | None:
            if campo not in cols:
                return None
            return f'=IFERROR({aba_ref}!{get_column_letter(cols[campo][0])}{linha},"erro na planilha")'

        linhas = [(f"{c.numero} — {c.descricao}", lay["primeira_linha_circuito"] + c.numero - 1,
                   rq.circuitos.get(c.numero)) for c in q.circuitos]
        linhas.append(("Alimentador (TOTAL)", lay["ultima_linha_circuito"] + 1, rq.alimentador))
        for rotulo, lin, rl in linhas:
            e.cel(1, rotulo)
            if rl is not None and rl.protecao is not None:
                e.cel(2, rl.corrente_projeto_a, cor=COR["programa"], formato="0.00")
                e.cel(4, rl.protecao.valor, cor=COR["programa"], formato="General")
                e.cel(6, rl.secao_fase, cor=COR["programa"], formato="General")
                qd = rl.criterios.get("queda_de_tensao")
                if qd is not None and qd.valor is not None:
                    e.cel(8, qd.valor, cor=COR["programa"], formato="0.000")
            for col, campo, fmt in ((3, "corrente", "0.00"), (5, "disjuntor", "General"),
                                    (7, "secao_adotada", "General"), (9, "queda", "0.000")):
                f = ref(campo, lin)
                if f:
                    e.cel(col, f, cor=COR["tabela"], formato=fmt)
            e.r += 1


# ---------------------------------------------------------------------------------------- entrada

def escrever_aba_auditoria(wb, projeto: Projeto, resultado: ResultadoProjeto, *, abas_qlf: dict[str, str] | None = None,
                           avisos_exportacao: list[str] | None = None, posicao: int | None = None) -> list[str]:
    """Cria a aba 'MEMÓRIA DE CÁLCULO' no workbook. Devolve os nomes de célula que não se resolveram (vazio = ok)."""
    if NOME_ABA in wb.sheetnames:
        del wb[NOME_ABA]
    ws = wb.create_sheet(NOME_ABA, posicao)
    ws.sheet_properties.tabColor = "1F4E78"
    for col, w in LARGURA.items():
        ws.column_dimensions[col].width = w
    e = Escritor(ws)
    e.cel(1, "MEMÓRIA DE CÁLCULO — tabelas, equações e desenvolvimento, para auditoria", negrito=True, tamanho=13)
    e.r += 1
    e.cel(1, f"Projeto: {projeto.nome}   ·   gerado em {date.today():%d/%m/%Y} pelo programa Quadros NBR 5410")
    e.r += 1
    e.cel(1, "Cores: azul = dado de entrada · verde = valor buscado numa tabela desta aba · preto = fórmula do Excel · "
             "cinza = valor calculado pelo programa. Coluna H: Excel × programa (tolerância relativa 1e-6).",
          italico=True)
    e.r += 1
    e.cel(1, "Conferências que conferem / que diferem:", negrito=True)
    e.cel(3, f'=COUNTIF(H:H,"{OK}")', negrito=True, cor="008000", formato="0")
    e.cel(4, f'=COUNTIF(H:H,"{NAO}")', negrito=True, cor="C00000", formato="0")
    e.r += 1
    e.cabecalho(["Item / etapa", "Símbolo", "Valor (Excel)", "Unidade", "Equação / origem do valor", "Referência",
                 "Programa", "Confere"])
    ws.freeze_panes = f"A{e.r}"
    linha_indice = e.r + 1
    # entradas do índice: 5 títulos, 5 por quadro, 1 por tabela, 1 por aba comparada (+ cabeçalho e folga)
    e.r += 3 + 5 + 5 * len(projeto.quadros) + len(listar_tabelas()) + (len(abas_qlf) if abas_qlf else 0)

    escrever_premissas(e, projeto)
    escrever_equacoes(e)
    for i, ident in enumerate(resultado.ordem, start=1):
        escrever_quadro(e, projeto, resultado, projeto.quadro(ident), i)
    if abas_qlf:
        escrever_comparacao_qlf(e, wb, projeto, resultado, abas_qlf)
    e.titulo("5. Avisos da exportação", ancora="avisos")
    for t in avisos_exportacao or ["nenhum"]:
        e.texto("• " + t, italico=True)
    escrever_tabelas(e)
    fim = e.r

    # índice
    e.r = linha_indice
    e.cel(1, "Índice", negrito=True)
    e.r += 1
    for chave, texto, nivel in e.indice:
        c = e.cel(1, ("      " * nivel) + texto)
        e.link(c, chave)
        e.r += 1
    e.resolver()

    verde = PatternFill("solid", fgColor="E2EFDA")
    vermelho = PatternFill("solid", fgColor="F8CBAD")
    ws.conditional_formatting.add(f"H1:H{fim}", FormulaRule(formula=[f'LEFT(H1,1)="✓"'], fill=verde))
    ws.conditional_formatting.add(f"H1:H{fim}", FormulaRule(formula=[f'LEFT(H1,1)="✗"'], fill=vermelho))
    ws.conditional_formatting.add(f"C1:C{fim}", FormulaRule(formula=[f'C1="{NAO_ATENDE}"'], fill=vermelho))
    ws.print_options.gridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    return e.faltando


__all__ = ["EQUACOES", "NOME_ABA", "escrever_aba_auditoria"]
