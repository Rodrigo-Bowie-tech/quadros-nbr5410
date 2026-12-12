"""Importa as tabelas da planilha de referência (rev12) e gera as tabelas canônicas do programa.

Uso:
    python -m quadros.io.importar_planilha "C:/.../QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx"

Pré-requisito: `python -m quadros.io.extrair_norma <pdf>` já executado (gera dados/nbr5410/referencia/).

Saídas:
    dados/planilha_rev12/*.json   → o que a planilha diz, célula a célula (sem correção)
    dados/nbr5410/*.json          → tabelas canônicas usadas pelo programa
    dados/RELATORIO_EXTRACAO.md   → linhas, faixas, células não convertidas, divergências com a norma

Política:
- Tabela normativa com transcrição da norma disponível → o valor canônico é o da NORMA.
  Toda célula da planilha que diverge fica registrada em `correcoes` no JSON e no relatório.
- Tabela de catálogo ou critério de projeto → o valor canônico é o da planilha, limpo
  (traço e zero de "não se aplica" viram null) e marcado com `natureza`.
"""

from __future__ import annotations

import hashlib
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import openpyxl

from quadros.io.tabelas import (PASTA_DADOS, PASTA_NBR, PASTA_PLANILHA, carregar_referencia,
                                chave_secao, gravar_json, normalizar_texto)

COLUNAS_AMPACIDADE = ["A1-2", "A1-3", "A2-2", "A2-3", "B1-2", "B1-3", "B2-2", "B2-3", "C-2", "C-3",
                      "D-2", "D-3", "E-2", "E-3", "F-2", "F-3TRI", "F-3JUST", "G-3HOR", "G-3VER"]


# --------------------------------------------------------------------------------------
# Registro de células e utilidades
# --------------------------------------------------------------------------------------

@dataclass
class InfoTabela:
    nome: str
    aba: str
    intervalo: str
    linhas: int = 0
    minimo: float | None = None
    maximo: float | None = None
    nao_limpas: list[dict[str, Any]] = field(default_factory=list)
    divergencias: list[dict[str, Any]] = field(default_factory=list)
    observacoes: list[str] = field(default_factory=list)

    def registrar_valor(self, v: Any) -> None:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            self.minimo = v if self.minimo is None else min(self.minimo, v)
            self.maximo = v if self.maximo is None else max(self.maximo, v)


def _num(v: float) -> float | int:
    v = round(float(v), 9)
    return int(v) if v.is_integer() else v


def limpar(celula, info: InfoTabela, *, zero_e_nulo: bool = False, texto_ok: bool = False,
           chave: bool = False) -> Any:
    """Converte o conteúdo de uma célula; registra tudo o que não for número limpo.

    `chave=True` marca célula de cabeçalho/índice (seção, temperatura): não entra na faixa de valores.
    """
    if chave:
        sombra = InfoTabela(info.nome, info.aba, info.intervalo)
        valor = limpar(celula, sombra, zero_e_nulo=zero_e_nulo, texto_ok=texto_ok)
        info.nao_limpas.extend(sombra.nao_limpas)
        return valor
    bruto = celula.value
    ref = celula.coordinate
    if bruto is None:
        return None
    if isinstance(bruto, bool):
        info.nao_limpas.append({"celula": ref, "bruto": bruto, "interpretacao": "booleano ignorado"})
        return None
    if isinstance(bruto, (int, float)):
        if zero_e_nulo and bruto == 0:
            info.nao_limpas.append({"celula": ref, "bruto": bruto,
                                    "interpretacao": "zero usado como 'não se aplica' → null"})
            return None
        if isinstance(bruto, float) and bruto != round(bruto, 4) and abs(bruto - round(bruto, 4)) < 1e-9:
            info.nao_limpas.append({"celula": ref, "bruto": bruto,
                                    "interpretacao": f"ruído de ponto flutuante → {_num(bruto)}"})
        valor = _num(bruto)
        info.registrar_valor(valor)
        return valor
    texto = str(bruto).strip()
    if texto in ("-", "–", "—"):
        info.nao_limpas.append({"celula": ref, "bruto": texto, "interpretacao": "traço → null (não se aplica)"})
        return None
    try:
        valor = _num(float(texto.replace(",", ".")))
        info.nao_limpas.append({"celula": ref, "bruto": texto, "interpretacao": f"texto convertido em número {valor}"})
        info.registrar_valor(valor)
        return valor
    except ValueError:
        if not texto_ok:
            info.nao_limpas.append({"celula": ref, "bruto": texto, "interpretacao": "texto não numérico mantido"})
        return texto


def achar_aba(wb, prefixo: str):
    alvo = normalizar_texto(prefixo)
    for ws in wb.worksheets:
        if normalizar_texto(ws.title).startswith(alvo):
            return ws
    raise KeyError(f"aba '{prefixo}' não encontrada")


def meta(tabela: str, titulo: str, item: str, natureza: str, fonte: dict[str, Any]) -> dict[str, Any]:
    return {"tabela": tabela, "titulo": titulo, "item_norma": item, "natureza": natureza, "fonte": fonte}


# --------------------------------------------------------------------------------------
# Extração bruta (o que a planilha diz)
# --------------------------------------------------------------------------------------

def extrair_ampacidade(ws, nome: str) -> tuple[dict, InfoTabela]:
    info = InfoTabela(nome, ws.title, "A4:T27")
    valores: dict[str, dict[str, Any]] = {}
    for r in range(4, 28):
        sec = limpar(ws.cell(r, 1), info, chave=True)
        linha = {col: limpar(ws.cell(r, 2 + j), info) for j, col in enumerate(COLUNAS_AMPACIDADE)}
        valores[chave_secao(sec)] = linha
        info.linhas += 1
    # cópia lateral (só na aba de 70 °C): W2:AP25
    if ws.max_column >= 42:
        iguais = True
        for i, r in enumerate(range(2, 26)):
            sec = chave_secao(ws.cell(r, 23).value)
            for j, col in enumerate(COLUNAS_AMPACIDADE):
                if ws.cell(r, 24 + j).value != valores[sec][col]:
                    iguais = False
                    info.observacoes.append(
                        f"Cópia lateral W2:AP25 difere em {ws.cell(r, 24 + j).coordinate}")
        if iguais:
            info.observacoes.append("A aba tem uma cópia lateral da tabela (W2:AP25), idêntica a A4:T27, "
                                    "com os mesmos erros de digitação. Ignorada.")
    if ws.max_column >= 26 and normalizar_texto(str(ws.cell(1, 21).value or "")).startswith("LIM"):
        info.observacoes.append("Colunas U:Z ('LIM. INFERIOR') são auxiliares das fórmulas do alimentador "
                                "(seção seguinte da série). Não são dado normativo. Ignoradas.")
    return {"aba": ws.title, "intervalo": info.intervalo, "colunas": COLUNAS_AMPACIDADE,
            "valores": valores}, info


def extrair_agrupamento(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("tabela_42_agrupamento", ws.title, "A2:O7")
    faixas = [limpar(ws.cell(2, c), info, texto_ok=True, chave=True) for c in range(3, 15)]
    linhas = {}
    for r in range(3, 8):
        ref = limpar(ws.cell(r, 1), info, chave=True)
        linhas[str(ref)] = {
            "forma": ws.cell(r, 2).value,
            "valores": [limpar(ws.cell(r, c), info) for c in range(3, 15)],
            "tabelas_metodos": ws.cell(r, 15).value,
        }
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "faixas": faixas, "linhas": linhas}, info


def extrair_temperatura(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("tabela_40_temperatura", ws.title, "A1:I16")
    blocos: dict[str, dict[str, dict[str, Any]]] = {"nao_subterranea": {}, "subterranea": {}}
    for r in range(2, 17):
        for bloco, c0 in (("nao_subterranea", 2), ("subterranea", 7)):
            t = limpar(ws.cell(r, c0), info, chave=True)
            blocos[bloco][str(t)] = {"PVC": limpar(ws.cell(r, c0 + 1), info),
                                     "EPR/XLPE": limpar(ws.cell(r, c0 + 2), info)}
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "valores": blocos}, info


def extrair_disjuntores(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("disjuntores", ws.title, "A1:D30")
    itens, tipo = [], None
    for r in range(2, 31):
        if ws.cell(r, 1).value:
            tipo = str(ws.cell(r, 1).value).strip()
        itens.append({"tipo_planilha": tipo,
                      "limite_inferior_a": limpar(ws.cell(r, 2), info, chave=True),
                      "nominal_a": limpar(ws.cell(r, 3), info),
                      "oitenta_pct_a": limpar(ws.cell(r, 4), info, chave=True)})
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "itens": itens}, info


def extrair_pares(ws, nome: str) -> tuple[dict, InfoTabela]:
    info = InfoTabela(nome, ws.title, "A1:B25")
    pares = {}
    for r in range(2, 26):
        pares[chave_secao(limpar(ws.cell(r, 1), info, chave=True))] = limpar(ws.cell(r, 2), info)
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "pares": pares}, info


def extrair_area_cabo(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("diametros_externos", ws.title, "A2:D20")
    itens = {}
    for r in range(3, 21):
        sec = limpar(ws.cell(r, 1), info, chave=True)
        itens[chave_secao(sec)] = {"diametro_externo_mm": limpar(ws.cell(r, 2), info),
                                   "area_mm2": limpar(ws.cell(r, 3), info),
                                   "peso_kg_m": limpar(ws.cell(r, 4), info)}
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "titulo_aba": ws.cell(1, 1).value,
            "itens": itens}, info


def extrair_fios_por_tubo(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("eletrodutos", ws.title, "A1:K24")
    quantidades = [limpar(ws.cell(2, c), info, chave=True) for c in range(2, 12)]
    tabela = {}
    for r in range(4, 22):
        sec = limpar(ws.cell(r, 1), info, chave=True)
        tabela[chave_secao(sec)] = {str(q): limpar(ws.cell(r, 2 + j), info, zero_e_nulo=True)
                                    for j, q in enumerate(quantidades)}
        info.linhas += 1
    equivalencia = {str(limpar(ws.cell(23, c), info, chave=True)): limpar(ws.cell(24, c), info, chave=True) for c in range(1, 12)}
    return {"aba": ws.title, "intervalo": info.intervalo, "cabecalho": ws.cell(1, 2).value,
            "norma_citada": ws.cell(3, 2).value, "quantidades_de_cabos": quantidades,
            "tamanho_nominal_mm": tabela, "equivalencia_mm_polegada": equivalencia}, info


def extrair_barramento(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("barramentos", ws.title, "A2:J46")
    colunas = ["1_nua", "1_pintada", "2_nuas", "2_pintadas", "3_nuas", "3_pintadas", "4_nuas", "4_pintadas"]
    itens = []
    for r in range(3, 47):
        itens.append({"linha_planilha": r,
                      "dimensao_mm": str(ws.cell(r, 1).value).strip(),
                      "dimensao_pol": str(ws.cell(r, 2).value).strip(),
                      "capacidade_a": {c: limpar(ws.cell(r, 3 + j), info) for j, c in enumerate(colunas)}})
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "colunas": colunas, "itens": itens}, info


def extrair_equipamentos(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("catalogo_equipamentos", ws.title, "A1:J49")
    itens, categoria = [], None
    for r in range(2, 50):
        desc = ws.cell(r, 1).value
        if desc is None:
            continue
        if all(ws.cell(r, c).value is None for c in range(2, 11)):
            categoria = str(desc).strip()
            continue
        itens.append({
            "linha_planilha": r, "categoria": categoria, "descricao": str(desc).strip(),
            "potencia_w": limpar(ws.cell(r, 2), info),
            "p1_w": limpar(ws.cell(r, 3), info), "p2_w": limpar(ws.cell(r, 4), info),
            "p3_w": limpar(ws.cell(r, 5), info),
            "fator_potencia": limpar(ws.cell(r, 6), info), "rendimento": limpar(ws.cell(r, 7), info),
            "potencia_va": limpar(ws.cell(r, 8), info), "polos": limpar(ws.cell(r, 9), info),
            "tensao_v": limpar(ws.cell(r, 10), info)})
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "itens": itens}, info


def extrair_momento_eletrico(ws) -> tuple[dict, InfoTabela]:
    info = InfoTabela("momento_eletrico_planilha", ws.title, "A2:K21")
    quedas = [limpar(ws.cell(2, c), info, chave=True) for c in (2, 4, 6, 8, 10)]
    tensoes = [str(ws.cell(3, c).value) for c in range(2, 12)]
    valores = {}
    for r in range(4, 22):
        sec = chave_secao(limpar(ws.cell(r, 1), info, chave=True))
        linha = {}
        for j in range(10):
            dv = quedas[j // 2]
            linha[f"{tensoes[j]}@{_num(dv * 100)}%"] = limpar(ws.cell(r, 2 + j), info)
        valores[sec] = linha
        info.linhas += 1
    return {"aba": ws.title, "intervalo": info.intervalo, "valores_w_m": valores}, info


# --------------------------------------------------------------------------------------
# Tabelas canônicas
# --------------------------------------------------------------------------------------

def canonica_ampacidade(bruto: dict, info: InfoTabela, iso: str) -> dict:
    t_ad, t_efg = (36, 38) if iso == "PVC" else (37, 39)
    ref_ad, ref_efg = carregar_referencia(f"tabela_{t_ad}"), carregar_referencia(f"tabela_{t_efg}")
    valores, correcoes = {}, []
    linha_planilha = {chave: 4 + i for i, chave in enumerate(bruto["valores"])}
    for sec, linha in bruto["valores"].items():
        norma = {**ref_ad["valores"][sec], **ref_efg["valores"][sec]}
        valores[sec] = {col: norma[col] for col in COLUNAS_AMPACIDADE}
        for j, col in enumerate(COLUNAS_AMPACIDADE):
            if linha[col] != norma[col]:
                celula = f"{openpyxl.utils.get_column_letter(2 + j)}{linha_planilha[sec]}"
                tabela_norma = t_ad if j < 12 else t_efg
                corr = {"secao_mm2": sec, "coluna": col, "celula": celula,
                        "planilha": linha[col], "norma": norma[col], "tabela_norma": f"Tabela {tabela_norma}"}
                correcoes.append(corr)
                info.divergencias.append(corr)
    temp = 70 if iso == "PVC" else 90
    return {
        **meta(f"Tabelas {t_ad} e {t_efg}",
               f"Capacidade de condução de corrente — cobre, isolação {iso}, {temp} °C",
               "NBR 5410:2004, 6.2.5.2 (Tabelas 36 a 39)", "normativa",
               {"planilha": f"rev12, aba '{bruto['aba']}' {bruto['intervalo']}",
                "conferencia": f"NBR5410_comentada.pdf, páginas {ref_ad['paginas_pdf'] + ref_efg['paginas_pdf']}",
                "regra": "valor da norma prevalece; divergências da planilha em 'correcoes'"}),
        "condutor": "cobre", "isolacao": iso, "temperatura_condutor_c": temp,
        "temperatura_referencia_c": {"ar": 30, "solo": 20},
        "resistividade_termica_solo_kmw": 2.5,
        "unidade": "A",
        "colunas": COLUNAS_AMPACIDADE,
        "descricao_colunas": {
            "X-2 / X-3": "método de referência e número de condutores carregados",
            "F-3TRI": "unipolares, 3 carregados, trifólio", "F-3JUST": "unipolares, 3 carregados, justapostos em plano",
            "G-3HOR": "unipolares espaçados, plano horizontal", "G-3VER": "unipolares espaçados, plano vertical"},
        "secoes_mm2": list(valores),
        "valores": valores,
        "correcoes": correcoes,
    }


def canonica_temperatura(bruto: dict, info: InfoTabela) -> dict:
    ref = carregar_referencia("tabela_40")
    norma = {"nao_subterranea": dict(ref["valores"]["ambiente"]), "subterranea": dict(ref["valores"]["solo"])}
    norma["nao_subterranea"]["30"] = {"PVC": 1.0, "EPR/XLPE": 1.0}
    norma["subterranea"]["20"] = {"PVC": 1.0, "EPR/XLPE": 1.0}
    correcoes = []
    for bloco in norma:
        norma[bloco] = dict(sorted(norma[bloco].items(), key=lambda kv: float(kv[0])))
        for t, par in bruto["valores"][bloco].items():
            for iso, v in par.items():
                if norma[bloco].get(t, {}).get(iso, "ausente") != v:
                    corr = {"bloco": bloco, "temperatura_c": t, "isolacao": iso, "planilha": v,
                            "norma": norma[bloco].get(t, {}).get(iso, "ausente")}
                    correcoes.append(corr)
                    info.divergencias.append(corr)
    return {
        **meta("Tabela 40", "Fatores de correção para temperatura ambiente (30 °C ar / 20 °C solo)",
               "NBR 5410:2004, 6.2.5.3", "normativa",
               {"planilha": f"rev12, aba '{bruto['aba']}'",
                "conferencia": f"NBR5410_comentada.pdf, página {ref['paginas_pdf']}"}),
        "referencia_c": {"nao_subterranea": 30, "subterranea": 20},
        "interpolacao": "linear entre pontos tabelados; fora da faixa é erro de entrada (roteiro 5.4)",
        "valores": norma,
        "correcoes": correcoes,
    }


def canonica_agrupamento(bruto: dict, info: InfoTabela) -> dict:
    ref = carregar_referencia("tabela_42")
    valores, correcoes, extrapolacoes = {}, [], []
    for ref_n, dados_norma in ref["valores"].items():
        plan = bruto["linhas"][ref_n]["valores"]
        linha = []
        for j, (vn, vp) in enumerate(zip(dados_norma, plan)):
            faixa = ref["faixas"][j]
            if vn is None:
                linha.append(dados_norma[8])
                extrapolacoes.append({"referencia": ref_n, "faixa": faixa, "planilha": vp,
                                      "adotado": dados_norma[8]})
                if vp != dados_norma[8]:
                    info.divergencias.append({"referencia": ref_n, "faixa": faixa, "planilha": vp,
                                              "norma": "vazio", "adotado": dados_norma[8]})
            else:
                linha.append(vn)
                if vp != vn:
                    corr = {"referencia": ref_n, "faixa": faixa, "planilha": vp, "norma": vn}
                    correcoes.append(corr)
                    info.divergencias.append(corr)
        valores[ref_n] = {"forma": bruto["linhas"][ref_n]["forma"], "fatores": linha}
    info.observacoes.append(
        "Referências 2 a 5: a norma deixa vazias as faixas acima de '9 a 11'. A planilha repete o valor de "
        "'9 a 11' (sem redução adicional). O programa adota o mesmo, registrado em 'extrapolacoes' — "
        "confirmar (ver perguntas ao final).")
    return {
        **meta("Tabela 42", "Fatores de correção para agrupamento em feixe ou em camada única",
               "NBR 5410:2004, 6.2.5.5", "normativa",
               {"planilha": f"rev12, aba '{bruto['aba']}'",
                "conferencia": f"NBR5410_comentada.pdf, página {ref['paginas_pdf']}"}),
        "faixas": ref["faixas"],
        "metodos_aplicaveis": {"1": "A a F", "2": "C", "3": "C", "4": "E e F", "5": "E e F"},
        "valores": valores,
        "correcoes": correcoes,
        "extrapolacoes": extrapolacoes,
    }


def canonica_neutro(bruto: dict, info: InfoTabela) -> dict:
    ref = carregar_referencia("tabela_48")
    limite = int(next(k for k in ref["valores"] if k.startswith("ate_")).split("_")[1])
    reducao = {k: v for k, v in ref["valores"].items() if not k.startswith("ate_")}
    extensao, correcoes = {}, []
    for sec, neutro in bruto["pares"].items():
        s = float(sec)
        if s <= limite:
            esperado = float(sec)
        elif sec in reducao:
            esperado = reducao[sec]
        else:
            extensao[sec] = neutro
            continue
        if float(neutro) != float(esperado):
            corr = {"fase_mm2": sec, "planilha": neutro, "norma": esperado}
            correcoes.append(corr)
            info.divergencias.append(corr)
    if extensao:
        info.observacoes.append(
            f"A planilha estende a tabela além de 400 mm² ({', '.join(f'{k}→{v}' for k, v in extensao.items())}). "
            "A Tabela 48 termina em 400 mm²: esses pares ficam como extensão NÃO normativa.")
    return {
        **meta("Tabela 48", "Seção reduzida do condutor neutro", "NBR 5410:2004, 6.2.6.2.6", "normativa",
               {"planilha": f"rev12, aba '{bruto['aba']}'",
                "conferencia": f"NBR5410_comentada.pdf, página {ref['paginas_pdf']}"}),
        "igual_a_fase_ate_mm2": limite,
        "reducao_permitida": reducao,
        "condicoes_para_reduzir": [
            "circuito trifásico com neutro, fases > 25 mm²",
            "circuito presumivelmente equilibrado em serviço normal",
            "taxa de 3ª harmônica e múltiplas ≤ 15%",
            "neutro protegido contra sobrecorrentes (5.3.2.2)"],
        "regras_harmonicas": {
            "monofasico": "neutro = fase (6.2.6.2.2)",
            "tdh_acima_15_ate_33": "neutro ≥ fase, podendo ser igual (6.2.6.2.3)",
            "duas_fases_e_neutro": "neutro ≥ fase; igual se TDH ≤ 33% (6.2.6.2.4)",
            "tdh_acima_33": "neutro pode precisar ser maior que a fase — dimensionar por I_N (6.2.6.2.5, Anexo F)"},
        "extensao_planilha_nao_normativa": extensao,
        "correcoes": correcoes,
    }


def _mais_proxima(alvo: float, serie: list[float]) -> tuple[float, bool]:
    """Seção padronizada mais próxima; em empate, a maior (conservador). Retorna (seção, houve_empate)."""
    dist = sorted(serie, key=lambda s: (abs(s - alvo), -s))
    empate = len(dist) > 1 and math.isclose(abs(dist[0] - alvo), abs(dist[1] - alvo))
    return dist[0], empate


def canonica_protecao(bruto: dict, info: InfoTabela, serie: list[float]) -> dict:
    ref = carregar_referencia("tabela_58")
    r1, r2, r3 = ref["regra"]
    resolvido, empates, correcoes = {}, [], []
    for s in serie:
        if s <= r1["fase_ate_mm2"]:
            pe = s
        elif s <= r2["fase_ate_mm2"]:
            pe = r2["pe_mm2"]
        else:
            pe, empate = _mais_proxima(s / 2, serie)
            if empate:
                empates.append({"fase_mm2": chave_secao(s), "metade": _num(s / 2), "adotado": _num(pe)})
        resolvido[chave_secao(s)] = _num(pe)
    for sec, pe_plan in bruto["pares"].items():
        if sec in resolvido and float(pe_plan) != float(resolvido[sec]):
            corr = {"fase_mm2": sec, "planilha": pe_plan, "norma": resolvido[sec]}
            correcoes.append(corr)
            info.divergencias.append(corr)
    for e in empates:
        info.observacoes.append(
            f"Fase {e['fase_mm2']} mm²: S/2 = {_num(e['metade'])} mm² fica à mesma distância de duas seções; "
            f"adotada a maior ({e['adotado']} mm²), igual à planilha.")
    return {
        **meta("Tabela 58", "Seção mínima do condutor de proteção", "NBR 5410:2004, 6.4.3.1.3", "normativa",
               {"planilha": f"rev12, aba '{bruto['aba']}'",
                "conferencia": f"NBR5410_comentada.pdf, página {ref['paginas_pdf']}"}),
        "regra": ref["regra"],
        "arredondamento": ref["arredondamento"] + " Empate → seção maior (conservador).",
        "minimo_fora_do_conduto_mm2": {"com_protecao_mecanica": 2.5, "sem_protecao_mecanica": 4},
        "item_minimo_fora_do_conduto": "NBR 5410:2004, 6.4.3.1.4",
        "validade": ref["validade"],
        "pe_por_fase_mm2": resolvido,
        "empates": empates,
        "alternativa": "Cálculo pela equação adiabática (6.4.3.1.2) — ver curto_circuito.json",
        "correcoes": correcoes,
    }


MAPA_TIPO_DISJUNTOR = {"MINI-DISJUNTOR": "disjuntor_nbr_nm_60898", "CAIXA MOLDADA": "disjuntor_iec_60947_2"}


def canonica_disjuntores(bruto: dict, info: InfoTabela) -> dict:
    serie = []
    for item in bruto["itens"]:
        serie.append({"nominal_a": item["nominal_a"],
                      "tipo": MAPA_TIPO_DISJUNTOR[normalizar_texto(item["tipo_planilha"])]})
    nominais = [s["nominal_a"] for s in serie]
    if nominais != sorted(set(nominais)):
        info.observacoes.append("Série de correntes nominais fora de ordem ou com repetição.")
    # a coluna B ("LIM. INFERIOR") é 80% do nominal anterior; ela implementa I_n ≥ 1,25 × I_b
    criterio_ok = all(math.isclose(b["limite_inferior_a"], 0.8 * a["nominal_a"])
                      for a, b in zip(bruto["itens"], bruto["itens"][1:]))
    if criterio_ok:
        info.observacoes.append(
            "Colunas 'LIM. INFERIOR' e '80%' = 0,8 × nominal anterior. O disjuntor geral da planilha "
            "(VLOOKUP em LIM. INFERIOR) escolhe assim I_n ≥ 1,25 × I_b: critério de projeto não declarado, "
            "não normativo. Não copiado para a tabela canônica.")
    return {
        **meta("Série de disjuntores", "Correntes nominais disponíveis", "NBR NM 60898 / NBR IEC 60947-2",
               "catalogo", {"planilha": f"rev12, aba '{bruto['aba']}'"}),
        "unidade": "A",
        "serie": serie,
        "parametros_dos_dispositivos": "ver dispositivos_protecao.json",
        "criterio_planilha_nao_adotado": "disjuntor geral com I_n ≥ 1,25 × I_b (coluna LIM. INFERIOR)",
    }


def canonica_diametros(bruto: dict, info: InfoTabela) -> dict:
    for sec, d in bruto["itens"].items():
        area_calc = math.pi * d["diametro_externo_mm"] ** 2 / 4
        if not math.isclose(area_calc, d["area_mm2"], rel_tol=1e-6):
            info.observacoes.append(f"{sec} mm²: área {d['area_mm2']} ≠ π·Ø²/4 = {area_calc:.2f}")
    itens = {sec: {"diametro_externo_mm": d["diametro_externo_mm"], "peso_kg_m": d["peso_kg_m"]}
             for sec, d in sorted(bruto["itens"].items(), key=lambda kv: float(kv[0]))}
    info.observacoes.append("Área da planilha = π·Ø²/4 conferida em todas as linhas; o programa recalcula a área.")
    info.observacoes.append("Só há cabos HEPR 0,6/1 kV. Faltam diâmetros de condutores PVC 450/750 V "
                            "(circuitos terminais) — necessários para a ocupação de eletrodutos (Fase 6).")
    return {
        **meta("Diâmetros externos", str(bruto["titulo_aba"]), "NBR 5410:2004, 6.2.11.1.6 (uso)", "catalogo",
               {"planilha": f"rev12, aba '{bruto['aba']}'", "fabricante": "não identificado na planilha"}),
        "cabo": {"isolacao": "HEPR", "tensao_isolamento": "0,6/1kV", "temperatura_c": 90, "tipo": "unipolar"},
        "itens": itens,
    }


def canonica_eletrodutos(bruto: dict, info: InfoTabela) -> dict:
    info.observacoes.append(
        "A aba dá o tamanho nominal do eletroduto por seção e número de cabos (catálogo Noflam BWF 750 V). "
        "NÃO traz o diâmetro interno real, que a verificação de 6.2.11.1.6 exige (roteiro 11.5). "
        "Campo 'diametro_interno_mm' fica null até o usuário fornecer a tabela do fabricante/NBR do eletroduto.")
    return {
        **meta("Eletrodutos", "Tamanho nominal de eletroduto por seção e quantidade de cabos",
               "NBR 5410:2004, 6.2.11.1.6 (uso)", "catalogo",
               {"planilha": f"rev12, aba '{bruto['aba']}'", "catalogo": str(bruto["cabecalho"]),
                "norma_citada_na_planilha": str(bruto["norma_citada"])}),
        "unidade": "mm (tamanho nominal)",
        "tamanho_nominal_por_secao": bruto["tamanho_nominal_mm"],
        "equivalencia_mm_polegada": bruto["equivalencia_mm_polegada"],
        "diametro_interno_mm": None,
        "nota": "null em tamanho_nominal_por_secao = combinação fora do catálogo (zero na planilha).",
    }


def canonica_barramentos(bruto: dict, info: InfoTabela) -> dict:
    suspeitos = []
    vistos: dict[str, int] = {}
    for it in bruto["itens"]:
        r, cap = it["linha_planilha"], it["capacidade_a"]
        if it["dimensao_mm"] in vistos:
            suspeitos.append({"linha": r, "problema": f"dimensão '{it['dimensao_mm']}' repetida (linha "
                              f"{vistos[it['dimensao_mm']]}); polegada '{it['dimensao_pol']}'"})
        vistos[it["dimensao_mm"]] = r
        largura_pol = it["dimensao_pol"].split("x")[0].strip()
        for n in (1, 2, 3, 4):
            nua, pint = cap[f"{n}_{'nua' if n == 1 else 'nuas'}"], cap[f"{n}_{'pintada' if n == 1 else 'pintadas'}"]
            razao = pint / nua
            if not 1.03 <= razao <= 1.25:
                suspeitos.append({"linha": r, "problema": f"{n} barra(s): pintada/nua = {razao:.2f} (esperado 1,03–1,25)"})
        nuas = [cap["1_nua"], cap["2_nuas"], cap["3_nuas"], cap["4_nuas"]]
        if any(b <= a for a, b in zip(nuas, nuas[1:])):
            suspeitos.append({"linha": r, "problema": f"capacidade não cresce com o nº de barras nuas: {nuas}"})
        if largura_pol and it["dimensao_mm"].startswith("50") and largura_pol.startswith("1.1/4"):
            suspeitos.append({"linha": r, "problema": "1.1/4\" ≈ 32 mm, não 50 mm — provável '32 x 3'"})
    for s in suspeitos:
        info.divergencias.append(s)
    info.observacoes.append("Sem referência normativa para conferir (tabela de catálogo, fonte não citada). "
                            "Valores mantidos; linhas suspeitas listadas para revisão, sem correção automática.")
    return {
        **meta("Barramentos", "Capacidade de corrente de barras de cobre retangulares (60 Hz)", "—", "catalogo",
               {"planilha": f"rev12, aba '{bruto['aba']}'", "fabricante": "não identificado na planilha"}),
        "unidade": "A",
        "colunas": bruto["colunas"],
        "itens": bruto["itens"],
        "suspeitos": suspeitos,
    }


def canonica_equipamentos(bruto: dict, info: InfoTabela) -> dict:
    fp_padrao = 0
    for it in bruto["itens"]:
        va_calc = it["potencia_w"] / (it["fator_potencia"] * it["rendimento"])
        if not math.isclose(va_calc, it["potencia_va"], rel_tol=1e-6):
            info.divergencias.append({"linha": it["linha_planilha"], "descricao": it["descricao"],
                                      "problema": f"VA {it['potencia_va']} ≠ W/(FP·η) = {va_calc:.2f}"})
        if it["fator_potencia"] == 0.92:
            fp_padrao += 1
    info.observacoes.append(
        f"{fp_padrao} de {len(bruto['itens'])} equipamentos têm FP = 0,92 (valor padrão da planilha, não medido). "
        "Só iluminação traz FP real (0,52 reator, 0,94 LED, 1,00 incandescente). Mantido, marcado como presumido.")
    itens = []
    for it in bruto["itens"]:
        novo = {k: v for k, v in it.items() if k != "linha_planilha"}
        novo["fp_presumido"] = it["fator_potencia"] == 0.92
        itens.append(novo)
    return {
        **meta("Catálogo de equipamentos", "Potência, fator de potência, polos e tensão típicos", "—", "catalogo",
               {"planilha": f"rev12, aba '{bruto['aba']}'",
                "nota": "P1, P2, P3 = potências de referência alternativas registradas na planilha"}),
        "itens": itens,
    }


def canonica_momento_eletrico(bruto: dict, info: InfoTabela) -> dict:
    rho = 0.017241  # 1/58 — conferência da própria planilha (A.5.7), não usado em cálculo
    for sec, linha in bruto["valores_w_m"].items():
        for chave, v in linha.items():
            tensao = float(chave.split("V@")[0])
            dv = float(chave.split("@")[1].rstrip("%"))
            esperado = dv * float(sec) * tensao ** 2 / (200 * rho)
            if abs(esperado - v) > max(2, 1e-4 * esperado):
                info.divergencias.append({"secao_mm2": sec, "coluna": chave, "planilha": v,
                                          "formula_A_5_7": round(esperado)})
    info.observacoes.append(
        "Conferida contra P·L = ΔV%·s·V²·cosφ / (200·ρ), ρ = 1/58 (Anexo A, A.5.7). "
        "Aproximação: 2 condutores, cosφ = 1, 20 °C, sem reatância; coluna 220 V é bifásica (F+F), não trifásica.")
    return {
        **meta("Momento elétrico (W·m)", "Potência × distância admissível — aproximação da planilha",
               "Anexo A, A.5.7", "criterio_de_projeto",
               {"planilha": f"rev12, aba '{bruto['aba']}'"}),
        "uso": "apenas conferência rápida, rotulada como aproximação; nunca critério de aprovação",
        "limitacoes": ["dois condutores (127 V = F+N; 220 V = F+F); não há coluna trifásica",
                       "cos φ = 1 fixo", "ρ = 1/58 a 20 °C, sem encordoamento e sem reatância"],
        "valores_w_m": bruto["valores_w_m"],
    }


# --------------------------------------------------------------------------------------
# Análise das fórmulas da aba QUADRO DE CARGA
# --------------------------------------------------------------------------------------

REF_OUTRA_ABA = re.compile(r"'?([^'!=(),]+?)'?!\$?([A-Z]{1,3})(\$?)(\d+)(?::\$?([A-Z]{1,3})(\$?)(\d+))?")


def analisar_formulas(caminho: Path) -> list[dict[str, Any]]:
    """Detecta automaticamente padrões de defeito nas fórmulas das linhas de circuito (5 a 104)."""
    wb = openpyxl.load_workbook(caminho)  # fórmulas
    ws = achar_aba(wb, "QUADRO DE CARGA")
    achados: list[dict[str, Any]] = []

    def texto(c):
        v = ws[c].value
        return getattr(v, "text", v) if v is not None else ""

    # 1) referências relativas (sem $) a intervalos de outra aba que deslizam a cada linha
    for col in ("BA", "BD", "BQ"):
        f5, f6, f40 = texto(f"{col}5"), texto(f"{col}6"), texto(f"{col}40")
        refs5 = [m for m in REF_OUTRA_ABA.finditer(str(f5)) if m.group(3) == ""]
        refs40 = [m for m in REF_OUTRA_ABA.finditer(str(f40)) if m.group(3) == ""]
        if refs5 and refs40 and refs5[0].group(4) != refs40[0].group(4):
            achados.append({
                "coluna": col, "tipo": "referência deslizante para outra aba",
                "evidencia": f"{col}5 → {refs5[0].group(0)} ; {col}40 → {refs40[0].group(0)}",
                "efeito": "a partir de alguma linha o intervalo sai da tabela: #N/D ou valor de outra linha",
                "roteiro": "8.2" if col in ("BA", "BD") else "NOVO (não listado no roteiro)"})
    # 2) referência fixa à linha 5 em fórmulas de todas as linhas
    for col in ("BS",):
        f40 = str(texto(f"{col}40"))
        if "$BR$5" in f40:
            achados.append({"coluna": col, "tipo": "referência fixa ao circuito 1",
                            "evidencia": f"{col}40 usa $BR$5", "efeito": "neutro e PE do circuito 1 em todos",
                            "roteiro": "8.3"})
    # 3) tensão fixa
    f = str(texto("BF6"))
    if re.search(r"127.*220.*381", f):
        achados.append({"coluna": "BF", "tipo": "tensão fixa", "evidencia": "BF6 divide por 127/220/381 fixos",
                        "efeito": "ignora o sistema de tensão de BI111", "roteiro": "8.4"})
    # 4) base de corrente diferente entre linha 5 e demais
    if "BG5" in str(texto("BI5")) and "BF6" in str(texto("BI6")):
        achados.append({"coluna": "BI", "tipo": "base de corrente inconsistente",
                        "evidencia": "BI5 usa BG5 (corrigida); BI6 usa BF6 (de projeto)",
                        "efeito": "duas regras de escolha de disjuntor na mesma planilha", "roteiro": "8.5"})
    # 5) piso de 16 A aplicado a todo circuito (COUNTA inclui a coluna A, nº do circuito)
    if "COUNTA(A6:K6)" in str(texto("BI6")):
        achados.append({"coluna": "BI", "tipo": "intervalo errado no teste de iluminação",
                        "evidencia": "BI6 testa COUNTA(A6:K6) — inclui a coluna A (número do circuito); BI5 usa B5:K5",
                        "efeito": "da linha 6 em diante o piso de 16 A vale para todo circuito sem tomada/ar "
                                  "(inclusive quadros), pois a coluna A nunca está vazia",
                        "roteiro": "NOVO (agrava 8.9)"})
    # 6) função em português misturada
    if "CONTARVALORES" in str(texto("BR5")):
        achados.append({"coluna": "BR", "tipo": "função em português", "evidencia": "BR5 usa CONTARVALORES",
                        "efeito": "#NOME? no Excel em inglês — a seção final do circuito não é calculada "
                                  "(valor em cache na planilha: #NAME?)", "roteiro": "8.9"})
    # 7) BQ sempre sobe uma seção (MATCH aproximado + 1)
    if "MATCH(BU5" in str(texto("BQ5")) and ",1)+1" in str(texto("BQ5")).replace(" ", ""):
        achados.append({"coluna": "BQ", "tipo": "seção por queda sempre uma acima",
                        "evidencia": "INDEX(…, MATCH(BU5, seções, 1) + 1)",
                        "efeito": "se a seção calculada coincidir com uma comercial, a planilha pula para a "
                                  "seguinte; abaixo de 0,5 mm² o MATCH falha (#N/D)", "roteiro": "NOVO"})
    # 8) alimentador: condição de BL109 aponta para a célula errada
    if "IF(BL108>BI110" in str(texto("BL109")).replace(" ", "") or "BL108>BI110" in str(texto("BL109")):
        achados.append({"coluna": "BL109", "tipo": "encadeamento errado na iteração do alimentador",
                        "evidencia": "BL109 testa BL108 > BI110; pela sequência deveria testar BK110",
                        "efeito": "a 6ª tentativa de seção do alimentador decide pela queda da 3ª",
                        "roteiro": "NOVO"})
    if "$S:$Z,6,1" in str(texto("BJ109")) and "$S:$Z,5,1" in str(texto("BJ109")):
        achados.append({"coluna": "BJ109:BL109", "tipo": "colunas diferentes no mesmo teste (método G)",
                        "evidencia": "BJ109 usa coluna 6 no teste '<2,5' e coluna 5 no valor devolvido",
                        "efeito": "para o método G a seção testada e a seção adotada são diferentes",
                        "roteiro": "NOVO"})
    # 9) capacidade do quadro com 381 fixo
    if "381" in str(texto("BP2")):
        achados.append({"coluna": "BP2", "tipo": "tensão fixa", "evidencia": "BP2 = 381 × BI105 × 0,8",
                        "efeito": "capacidade do quadro só vale em 127/220 V", "roteiro": "NOVO (mesma família de 8.4)"})
    # 10) fator 1,1 arbitrário no alimentador
    if "BI105*1.1" in str(texto("BJ107")):
        achados.append({"coluna": "BJ107:BL109", "tipo": "fator arbitrário",
                        "evidencia": "alimentador entra na tabela de 90 °C com 1,1 × I_n, sem FCT/FCA",
                        "efeito": "fator sem base normativa; fatores de correção ignorados", "roteiro": "NOVO (agrava 8.1)"})
    # 11) validação de dados
    for dv in ws.data_validations.dataValidation:
        if "AW" in str(dv.sqref) and "PVC" in str(dv.formula1):
            achados.append({"coluna": "AW", "tipo": "validação de dados errada",
                            "evidencia": f"{dv.sqref}: lista {dv.formula1}",
                            "efeito": "a coluna de tensão de isolação oferece 'PVC, EPR, XLPE'", "roteiro": "NOVO"})
    # 12) totais de fase quebram com circuito marcado sem carga
    wbv = openpyxl.load_workbook(caminho, data_only=True)
    wsv = achar_aba(wbv, "QUADRO DE CARGA")
    if str(wsv["BM105"].value).startswith("#"):
        achados.append({"coluna": "BM105", "tipo": "erro propagado no balanceamento",
                        "evidencia": f"BM105 = {wsv['BM105'].value} (circuito com fase marcada e sem carga, ex. linha 104)",
                        "efeito": "desvio entre fases (BI106) não é calculado", "roteiro": "NOVO (agrava 8.9)"})
    return achados


# --------------------------------------------------------------------------------------
# Relatório
# --------------------------------------------------------------------------------------

def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:g}".replace(".", ",")
    return str(v).replace(".", ",") if isinstance(v, (int,)) else str(v)


def gerar_relatorio(caminho_xlsx: Path, sha: str, infos: list[InfoTabela], achados: list[dict]) -> str:
    L = []
    w = L.append
    w("# Relatório de extração — Fase 1\n")
    w(f"Gerado em {date.today().isoformat()} por `quadros.io.importar_planilha`.\n")
    w(f"- Planilha: `{caminho_xlsx.name}` (sha256 `{sha[:16]}…`)")
    ref = carregar_referencia("tabela_37")["fonte_pdf"]
    w(f"- Norma de conferência: `{ref['arquivo']}` — {ref['norma']} (sha256 `{ref['sha256'][:16]}…`)")
    w("- Política: em tabela normativa vale o valor da **norma**; a divergência da planilha fica registrada "
      "em `correcoes` no JSON. Em tabela de catálogo vale a planilha, limpa.\n")

    w("## Resumo\n")
    w("| Tabela (destino) | Aba | Linhas | Faixa de valores | Células não limpas | Divergências |")
    w("|---|---|---|---|---|---|")
    for i in infos:
        faixa = f"{_fmt(i.minimo)} a {_fmt(i.maximo)}" if i.minimo is not None else "—"
        w(f"| `{i.nome}.json` | {i.aba} | {i.linhas} | {faixa} | {len(i.nao_limpas)} | {len(i.divergencias)} |")
    w("")

    w("## Divergências entre a planilha e a norma\n")
    for i in infos:
        if not i.divergencias:
            continue
        w(f"### `{i.nome}` — aba {i.aba}\n")
        chaves = list(i.divergencias[0].keys())
        w("| " + " | ".join(chaves) + " |")
        w("|" + "---|" * len(chaves))
        for d in i.divergencias:
            w("| " + " | ".join(_fmt(d.get(k, "")) for k in chaves) + " |")
        w("")

    w("## Células que não converteram limpo\n")
    for i in infos:
        if not i.nao_limpas:
            continue
        w(f"### `{i.nome}` — aba {i.aba}\n")
        # agrupa por interpretação para não repetir 30 linhas iguais
        grupos: dict[str, list[str]] = {}
        for c in i.nao_limpas:
            grupos.setdefault(c["interpretacao"].split(" → ")[0] if "ruído" in c["interpretacao"]
                              else c["interpretacao"], []).append(f"{c['celula']}={c['bruto']!r}")
        for interp, cels in grupos.items():
            amostra = ", ".join(cels[:8]) + (f" … (+{len(cels) - 8})" if len(cels) > 8 else "")
            w(f"- **{interp}** ({len(cels)}): {amostra}")
        w("")

    w("## Observações por tabela\n")
    for i in infos:
        if i.observacoes:
            w(f"**`{i.nome}`**\n")
            for o in i.observacoes:
                w(f"- {o}")
            w("")

    w("## Defeitos nas fórmulas da aba QUADRO DE CARGA (detecção automática)\n")
    w("A seção 8 do roteiro lista os defeitos conhecidos. A análise abaixo os confirma e acrescenta "
      "os marcados como **NOVO**.\n")
    w("| Célula/coluna | Tipo | Evidência | Efeito | Roteiro |")
    w("|---|---|---|---|---|")
    for a in achados:
        w(f"| {a['coluna']} | {a['tipo']} | {a['evidencia']} | {a['efeito']} | {a['roteiro']} |")
    w("")
    return "\n".join(L)


# --------------------------------------------------------------------------------------
# Orquestração
# --------------------------------------------------------------------------------------

def main(caminho: str) -> None:
    caminho_xlsx = Path(caminho)
    sha = hashlib.sha256(caminho_xlsx.read_bytes()).hexdigest()
    wb = openpyxl.load_workbook(caminho_xlsx, data_only=True)

    brutos: dict[str, tuple[dict, InfoTabela]] = {
        "tabela_36_ampacidade_pvc": extrair_ampacidade(achar_aba(wb, "CAP CONDUCAO 70"), "tabela_36_ampacidade_pvc"),
        "tabela_37_ampacidade_epr_xlpe": extrair_ampacidade(achar_aba(wb, "CAP CONDUCAO 90"),
                                                            "tabela_37_ampacidade_epr_xlpe"),
        "tabela_42_agrupamento": extrair_agrupamento(achar_aba(wb, "AGRUPAMENTO")),
        "tabela_40_temperatura": extrair_temperatura(achar_aba(wb, "TEMPERATURA")),
        "disjuntores": extrair_disjuntores(achar_aba(wb, "DISJUNTORES")),
        "tabela_48_neutro": extrair_pares(achar_aba(wb, "NEUTRO"), "tabela_48_neutro"),
        "tabela_58_protecao": extrair_pares(achar_aba(wb, "TERRA"), "tabela_58_protecao"),
        "diametros_externos": extrair_area_cabo(achar_aba(wb, "AREA DO CABO")),
        "eletrodutos": extrair_fios_por_tubo(achar_aba(wb, "FIOS POR TUBO")),
        "barramentos": extrair_barramento(achar_aba(wb, "BARRAMENTO")),
        "catalogo_equipamentos": extrair_equipamentos(achar_aba(wb, "EQUIPAMENTOS")),
        "momento_eletrico_planilha": extrair_momento_eletrico(achar_aba(wb, "QUEDA DE TENSAO")),
    }
    for nome, (bruto, _) in brutos.items():
        bruto["planilha_sha256"] = sha
        gravar_json(PASTA_PLANILHA / f"{nome}.json", bruto)

    serie_secoes = [float(s) for s in brutos["tabela_36_ampacidade_pvc"][0]["valores"]]
    canonicas = {
        "tabela_36_ampacidade_pvc": canonica_ampacidade(*brutos["tabela_36_ampacidade_pvc"], "PVC"),
        "tabela_37_ampacidade_epr_xlpe": canonica_ampacidade(*brutos["tabela_37_ampacidade_epr_xlpe"], "EPR/XLPE"),
        "tabela_42_agrupamento": canonica_agrupamento(*brutos["tabela_42_agrupamento"]),
        "tabela_40_temperatura": canonica_temperatura(*brutos["tabela_40_temperatura"]),
        "disjuntores": canonica_disjuntores(*brutos["disjuntores"]),
        "tabela_48_neutro": canonica_neutro(*brutos["tabela_48_neutro"]),
        "tabela_58_protecao": canonica_protecao(*brutos["tabela_58_protecao"], serie_secoes),
        "diametros_externos": canonica_diametros(*brutos["diametros_externos"]),
        "eletrodutos": canonica_eletrodutos(*brutos["eletrodutos"]),
        "barramentos": canonica_barramentos(*brutos["barramentos"]),
        "catalogo_equipamentos": canonica_equipamentos(*brutos["catalogo_equipamentos"]),
        "momento_eletrico_planilha": canonica_momento_eletrico(*brutos["momento_eletrico_planilha"]),
    }
    for nome, conteudo in canonicas.items():
        gravar_json(PASTA_NBR / f"{nome}.json", conteudo)

    achados = analisar_formulas(caminho_xlsx)
    relatorio = gerar_relatorio(caminho_xlsx, sha, [info for _, info in brutos.values()], achados)
    complemento = PASTA_DADOS / "RELATORIO_EXTRACAO_complemento.md"
    if complemento.exists():
        relatorio += "\n" + complemento.read_text(encoding="utf-8")
    (PASTA_DADOS / "RELATORIO_EXTRACAO.md").write_text(relatorio, encoding="utf-8", newline="\n")

    for nome, (_, info) in brutos.items():
        print(f"{nome:32s} linhas={info.linhas:3d}  não-limpas={len(info.nao_limpas):3d}  "
              f"divergências={len(info.divergencias):3d}")
    print(f"defeitos de fórmula detectados: {len(achados)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: python -m quadros.io.importar_planilha <caminho da planilha rev12>")
    main(sys.argv[1])
