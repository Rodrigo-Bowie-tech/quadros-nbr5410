"""Importa um quadro do modelo de planilha QLF (aba 'QUADRO DE CARGA' do QLF-RU-01) para o modelo do programa.

O modelo QLF é uma evolução da rev12: o fator de potência é digitado por circuito e a linha traz comprimento,
FCT, FCA, queda admissível, I_cc e tempo; o rodapé traz os dados do alimentador. Layout em
`dados/planilha/layout_qlf.json` (colunas da grade pelo cabeçalho, rodapé pelo rótulo).

Mesma regra do importador da rev12 (`importar_quadro`): nada é presumido em silêncio.
- falta dado que o cálculo exige (comprimento, método, FP, potência unitária) → pendência BLOQUEANTE;
- FCT e FCA são fatores, e o programa precisa da temperatura e do agrupamento que os produzem: FCT e FCA iguais
  a 1 correspondem à condição de referência das Tabelas 40 e 42 (30 °C, circuito sozinho). Um FCT que aparece uma
  só vez na Tabela 40 dá a temperatura. Qualquer outro valor vira BLOQUEANTE;
- o que vem da nota do rodapé (isolação, sistema, método) é citado como tal;
- o disjuntor digitado por cima da fórmula vira I_n imposta (o programa só verifica).

O arquivo pode não ter valores calculados em cache (planilha gerada por programa e nunca aberta no Excel):
por isso a planilha é lida duas vezes — fórmulas, para separar o que é digitado do que é calculado, e valores.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from quadros.io.importar_quadro import (AVISO, BLOQUEANTE, PREMISSA, ErroImportacao, Importacao, LinhaImportada,
                                        Pendencia, _achar_colunas, _dispositivo, _grupos_de_carga, _metodo,
                                        _numero, _texto, layout)
from quadros.io.tabelas import PASTA_DADOS, carregar, ler_json, normalizar_texto
from quadros.modelos import (EsquemaAterramento, Isolacao, MetodoReferencia, SistemaTensao, TensaoIsolamento,
                             TipoDispositivo)
from quadros.nucleo.protecao import serie_do_dispositivo

FASES = ("A", "B", "C")
ISO_PVC = {"isolacao": Isolacao.PVC.value, "tensao_isolamento": TensaoIsolamento.V450_750.value}
ISO_EPR = {"isolacao": Isolacao.EPR_XLPE.value, "tensao_isolamento": TensaoIsolamento.KV0_6_1.value}


def layout_qlf() -> dict[str, Any]:
    return ler_json(PASTA_DADOS / "planilha" / "layout_qlf.json")


def eh_aba_qlf(ws, lay: dict[str, Any] | None = None) -> bool:
    """Aba no modelo QLF: título 'QUADRO DE CARGAS' em A1 e os cabeçalhos característicos na linha 3."""
    lay = lay or layout_qlf()
    if _texto(ws["A1"].value) != normalizar_texto(lay["titulo_aba"]):
        return False
    textos = [_texto(ws.cell(lay["linha_cabecalho"], c).value) for c in range(1, ws.max_column + 1)]
    return all(any(t.startswith(normalizar_texto(a)) for t in textos) for a in lay["assinatura"])


def abas_qlf(caminho: str | Path) -> list[str]:
    """Abas do arquivo no modelo QLF (o exportador grava uma por quadro)."""
    wb = openpyxl.load_workbook(caminho)
    lay = layout_qlf()
    return [ws.title for ws in wb.worksheets if ws.sheet_state == "visible" and eh_aba_qlf(ws, lay)]


def dados_gravados(caminho: str | Path) -> dict[str, Any] | None:
    """O que o exportador gravou na aba oculta ({'projeto': …, 'fatores': …}), ou None."""
    wb = openpyxl.load_workbook(caminho, read_only=True)
    nome = layout_qlf()["aba_projeto"]
    if nome not in wb.sheetnames:
        return None
    partes = [r[0] for r in wb[nome].iter_rows(values_only=True) if r and isinstance(r[0], str)]
    try:
        dados = json.loads("".join(partes))
    except json.JSONDecodeError:
        return None
    return dados if isinstance(dados, dict) and "projeto" in dados else None


def projeto_gravado(caminho: str | Path) -> dict[str, Any] | None:
    """Projeto completo que o exportador gravou no arquivo (reabre exatamente o que foi exportado), ou None."""
    dados = dados_gravados(caminho)
    return dados["projeto"] if dados else None


def _salvos_do_quadro(gravado: dict[str, Any] | None, ident: str) -> tuple[dict | None, dict]:
    """(quadro gravado, {número: dados de linha gravados}) — a linha de um circuito que alimenta um quadro é a do
    alimentador desse quadro, que foi a usada no cálculo e na exportação."""
    if not gravado:
        return None, {}
    quadros = {q["identificacao"]: q for q in gravado["projeto"].get("quadros", [])}
    q = quadros.get(ident)
    if q is None:
        return None, {}
    linhas = {}
    for c in q.get("circuitos", []):
        jus = quadros.get(c.get("quadro_alimentado") or "")
        linhas[c["numero"]] = {**c, **jus["alimentador"]} if jus else c
    return q, linhas


# ---------------------------------------------------------------------------------------- nota do rodapé

def ler_lista_circuitos(texto: str) -> set[int]:
    """'1-4, 7' → {1, 2, 3, 4, 7}; aceita também 'E' e 'A' digitados à mão ('4 E 6', '1 A 3')."""
    numeros: set[int] = set()
    texto = re.sub(r"(\d)\s+A\s+(\d)", r"\1-\2", texto.upper())
    for parte in re.split(r",|\bE\b|;", texto):
        parte = parte.strip()
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", parte)
        if m:
            numeros.update(range(int(m.group(1)), int(m.group(2)) + 1))
        elif parte.isdigit():
            numeros.add(int(parte))
    return numeros


def _linhas_nota(nota: str) -> list[str]:
    return [normalizar_texto(t).rstrip(". ") for t in re.split(r"[;\n]", nota or "") if t.strip(" .")]


def _dispositivo_texto(texto: str) -> dict[str, Any] | None:
    t = normalizar_texto(texto)
    if "60947" in t:
        return {"dispositivo": TipoDispositivo.DISJUNTOR_IEC_60947_2.value, "curva": None}
    if "60898" in t:
        m = re.search(r"CURVA\s+([BCD])\b", t)
        return {"dispositivo": TipoDispositivo.DISJUNTOR_NBR_NM_60898.value, "curva": m.group(1) if m else "C"}
    if "GG" in t.split() or "FUSIVEL" in t:
        return {"dispositivo": TipoDispositivo.FUSIVEL_GG.value, "curva": None}
    return None


def _por_circuito(resto: str) -> tuple[str | None, dict[int, str]]:
    """'B1' → ('B1', {}) ; '1-4 = B1 | 5 = C' → (None, {1: 'B1', …, 5: 'C'})."""
    if "=" not in resto:
        return resto.strip() or None, {}
    mapa: dict[int, str] = {}
    for parte in resto.split("|"):
        if "=" in parte:
            lista, valor = parte.split("=", 1)
            for n in ler_lista_circuitos(lista):
                mapa[n] = valor.strip()
    return None, mapa


def _isolacao_texto(texto: str) -> dict[str, str] | None:
    if "PVC" in texto:
        return ISO_PVC
    if "EPR" in texto or "XLPE" in texto:
        return ISO_EPR
    return None


def ler_nota(nota: str, lay: dict[str, Any]) -> dict[str, Any]:
    """O que a nota do rodapé declara: sistema, método e isolação dos circuitos e do alimentador."""
    fr = {k: normalizar_texto(v) for k, v in lay["frases_nota"].items()}
    out: dict[str, Any] = {"metodo_todos": None, "metodo": {}, "isolacao_todos": None, "isolacao": {},
                           "isolacao_trifasicos": None, "isolacao_alimentador": None, "sistema": None,
                           "sem_neutro": None, "dispositivo_todos": None, "dispositivo": {}, "paralelo_todos": None,
                           "paralelo": {}, "metodo_alimentador": None, "dispositivo_alimentador": None,
                           "paralelo_alimentador": None, "esquema": None, "origem": None}
    for t in _linhas_nota(nota):
        if t.startswith(fr["prefixo_esquema"]):
            resto = t[len(fr["prefixo_esquema"]):].strip()
            out["esquema"] = next((e for e in EsquemaAterramento if e.value == resto), None)
        elif t.startswith(fr["prefixo_origem"]):
            m = re.match(r"\s*([ABCD])\b", t[len(fr["prefixo_origem"]):])
            out["origem"] = m.group(1) if m else None
        elif t.startswith(fr["prefixo_sem_neutro"]):
            resto = t[len(fr["prefixo_sem_neutro"]):]
            out["sem_neutro"] = set() if "NENHUM" in resto else ler_lista_circuitos(resto)
        elif t.startswith(fr["prefixo_dispositivo"]):
            todos, mapa = _por_circuito(t[len(fr["prefixo_dispositivo"]):])
            out["dispositivo_todos"] = _dispositivo_texto(todos) if todos else None
            out["dispositivo"] = {n: d for n, v in mapa.items() if (d := _dispositivo_texto(v))}
        elif t.startswith(fr["prefixo_paralelo"]):
            todos, mapa = _por_circuito(t[len(fr["prefixo_paralelo"]):])
            out["paralelo_todos"] = int(todos) if todos and todos.isdigit() else None
            out["paralelo"] = {n: int(v) for n, v in mapa.items() if v.isdigit()}
        elif t.startswith(fr["prefixo_metodo_alimentador"]):
            out["metodo_alimentador"] = t[len(fr["prefixo_metodo_alimentador"]):].strip()
        elif t.startswith(fr["prefixo_dispositivo_alimentador"]):
            out["dispositivo_alimentador"] = _dispositivo_texto(t[len(fr["prefixo_dispositivo_alimentador"]):])
        elif t.startswith(fr["prefixo_paralelo_alimentador"]):
            resto = t[len(fr["prefixo_paralelo_alimentador"]):].strip()
            out["paralelo_alimentador"] = int(resto) if resto.isdigit() else None
        elif t.startswith(fr["prefixo_isolacao_alimentador"]):
            out["isolacao_alimentador"] = _isolacao_texto(t)
        elif t.startswith(fr["prefixo_sistema"]):
            m = re.search(r"(\d+)\s*/\s*(\d+)", t)
            if m:
                try:
                    out["sistema"] = SistemaTensao(f"{m.group(1)}/{m.group(2)}")
                except ValueError:
                    pass
        elif t.startswith(fr["prefixo_metodo"]):
            out["metodo_todos"], out["metodo"] = _por_circuito(t[len(fr["prefixo_metodo"]):])
        elif t.startswith(fr["prefixo_isolacao"]):
            todos, mapa = _por_circuito(t[len(fr["prefixo_isolacao"]):])
            out["isolacao_todos"] = _isolacao_texto(todos) if todos else None
            out["isolacao"] = {n: _isolacao_texto(v) for n, v in mapa.items() if _isolacao_texto(v)}
        elif t.startswith(fr["isolacao_alimentador_e_trifasicos_epr"]):
            out["isolacao_alimentador"] = out["isolacao_trifasicos"] = ISO_EPR
        elif t.startswith(fr["isolacao_circuitos_pvc"]):
            out["isolacao_todos"] = out["isolacao_todos"] or ISO_PVC
    return out


# ---------------------------------------------------------------------------------------- fatores

def temperatura_do_fct(fct: float, isolacao: str, subterranea: bool = False) -> float | None:
    """Temperatura ambiente que dá esse FCT na Tabela 40 (ar ou solo), se for única."""
    chave = "PVC" if isolacao == Isolacao.PVC.value else "EPR/XLPE"
    valores = carregar("tabela_40_temperatura")["valores"]["subterranea" if subterranea else "nao_subterranea"]
    achadas = [float(t) for t, v in valores.items() if v.get(chave) is not None and abs(v[chave] - fct) < 1e-9]
    return achadas[0] if len(achadas) == 1 else None


CAMPOS_AGRUPAMENTO = ("forma_agrupamento", "circuitos_agrupados", "diretamente_enterrado", "dutos_enterrados",
                      "espacamento_dutos_m", "espacamento_cabos_enterrados")


def _igual(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= 1e-9


def _fatores(fct: float | None, fca: float | None, isolacao: str, onde: str, cel_fct: str, cel_fca: str,
             pend: list[Pendencia], *, subterranea: bool = False, salvo: dict | None = None,
             fatores_salvos: list | None = None) -> tuple[dict[str, Any], list[str]]:
    """FCT → temperatura e FCA → agrupamento. Se o arquivo foi exportado pelo programa e o fator da planilha é o
    mesmo que foi exportado, os dados que o produziram vêm do projeto gravado no arquivo."""
    dados: dict[str, Any] = {}
    faltando: list[str] = []
    fct_salvo, fca_salvo = (fatores_salvos or [None, None])[:2]
    if fct is not None and salvo and _igual(fct, fct_salvo) and "temperatura_ambiente_c" in salvo:
        dados["temperatura_ambiente_c"] = salvo["temperatura_ambiente_c"]
        if not _igual(fct, 1):
            pend.append(Pendencia(AVISO, onde, f"FCT = {fct:g}, o mesmo exportado: temperatura ambiente "
                                               f"{salvo['temperatura_ambiente_c']:g} °C do projeto gravado no arquivo",
                                  cel_fct))
    elif fct is not None:
        temp = temperatura_do_fct(fct, isolacao, subterranea)
        if temp is None:
            faltando.append("temperatura_ambiente_c")
            pend.append(Pendencia(BLOQUEANTE, onde, f"FCT = {fct:g} não corresponde a uma única temperatura da "
                                                    f"Tabela 40 ({isolacao}): informe a temperatura ambiente",
                                  cel_fct, "temperatura_ambiente_c"))
        else:
            dados["temperatura_ambiente_c"] = temp
            if fct != 1:
                pend.append(Pendencia(AVISO, onde, f"FCT = {fct:g} → temperatura ambiente {temp:g} °C (Tabela 40, "
                                                   f"{isolacao})", cel_fct))
    if fca is not None and salvo and _igual(fca, fca_salvo):
        dados.update({k: salvo[k] for k in CAMPOS_AGRUPAMENTO if k in salvo})
        if not _igual(fca, 1):
            pend.append(Pendencia(AVISO, onde, f"FCA = {fca:g}, o mesmo exportado: agrupamento (forma "
                                               f"{salvo.get('forma_agrupamento')}, {salvo.get('circuitos_agrupados')} "
                                               "circuitos) do projeto gravado no arquivo", cel_fca))
    elif fca is not None:
        if abs(fca - 1) < 1e-9:
            dados.update(forma_agrupamento=1, circuitos_agrupados=1)
        else:
            faltando.append("circuitos_agrupados")
            pend.append(Pendencia(BLOQUEANTE, onde, f"FCA = {fca:g}: o programa calcula o FCA pela forma de "
                                                    "agrupamento e pelo número de circuitos (Tabela 42); informe "
                                                    "os dois", cel_fca, "circuitos_agrupados"))
    return dados, faltando


# ---------------------------------------------------------------------------------------- leitura

def _sistema_das_formulas(ws_f, coluna_tensao: int | None, primeira: int, ultima: int,
                          lay: dict[str, Any]) -> SistemaTensao | None:
    """Sistema pela tensão de fase escrita na fórmula da coluna TENSÃO (V): IF(BA5=1,127,…)."""
    if coluna_tensao is None:
        return None
    for r in range(primeira, ultima + 1):
        f = ws_f.cell(r, coluna_tensao).value
        if isinstance(f, str) and f.startswith("="):
            m = re.search(r"=\s*1\s*,\s*(\d+(?:\.\d+)?)", f)
            if m:
                v_f = float(m.group(1))
                return next((s for s in SistemaTensao if s.tensao_fase == v_f), None)
    return None


def _fp_da_formula_padrao(ws_f, linha: int, grupos, lay: dict[str, Any]) -> float | None:
    """FP da fórmula padrão do modelo, sem valor em cache: =IF(SUM(ilum)+SUM(quadros)>=1, 1, 0,92)."""
    f = ws_f.cell(linha, _achar_colunas(ws_f, {"fp": lay["campos_entrada"]["fator_potencia"]})["fp"][0]).value
    m = re.search(r">=\s*1\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\)", f or "")
    if not m:
        return None
    um_grupo = {normalizar_texto(lay["grupos_carga"][0]["cabecalho"]), normalizar_texto(lay["grupos_carga"][3]["cabecalho"])}
    soma = sum(_numero(ws_f.cell(linha, c).value) or 0 for g, cs in grupos if normalizar_texto(g["cabecalho"]) in um_grupo
               for c in cs)
    return float(m.group(1)) if soma >= 1 else float(m.group(2))


def _celula(col: int | None, linha: int) -> str | None:
    return f"{get_column_letter(col)}{linha}" if col else None


def importar_qlf(caminho: str | Path, *, aba: str | None = None, identificacao: str | None = None) -> Importacao:
    lay, lay12 = layout_qlf(), layout()
    wb_f = openpyxl.load_workbook(caminho)
    wb_v = openpyxl.load_workbook(caminho, data_only=True)
    nomes = [ws.title for ws in wb_f.worksheets if ws.sheet_state == "visible" and eh_aba_qlf(ws, lay)]
    if aba is None:
        if not nomes:
            raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", "nenhuma aba no modelo QLF (título 'QUADRO DE "
                                                                    "CARGAS' e colunas FP, ΔV adm., FCT, FCA)")])
        aba = nomes[0]
    elif aba not in nomes:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", f"aba '{aba}' não está no modelo QLF")])
    ws_f, ws_v = wb_f[aba], wb_v[aba]

    def formula(r: int, c: int) -> bool:
        v = ws_f.cell(r, c).value
        return isinstance(v, str) and v.startswith("=")

    def val(r: int, c: int | None) -> Any:
        if c is None:
            return None
        return ws_v.cell(r, c).value if formula(r, c) else ws_f.cell(r, c).value

    cols = _achar_colunas(ws_f, lay["campos_entrada"])
    cols_calc = _achar_colunas(ws_f, lay["campos_calculados"])
    grupos = _grupos_de_carga(ws_f, lay)
    if "fases" not in cols or not grupos:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", "cabeçalho não reconhecido (faltam FASES ou as "
                                                                "colunas de carga)")])

    def col(campo: str) -> int | None:
        return cols[campo][0] if campo in cols else None

    primeira = lay["primeira_linha_circuito"]
    total = next((r for r in range(primeira, ws_f.max_row + 1) if _texto(ws_f.cell(r, 1).value) == lay["rotulo_total"]),
                 None)
    if total is None:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", "linha TOTAL não encontrada")])

    # rodapé: rótulo → valor na coluna fixada no layout, na mesma linha
    rodape: dict[str, Any] = {}
    cel_rodape: dict[str, str] = {}
    for r in range(total + 1, min(total + 15, ws_f.max_row) + 1):
        for c in range(1, ws_f.max_column + 1):
            t = _texto(ws_f.cell(r, c).value)
            if not t:
                continue
            for campo, spec in lay["rodape"].items():
                if "rotulo" in spec and campo not in rodape and t.startswith(normalizar_texto(spec["rotulo"])):
                    cv = column_index_from_string(spec["coluna_valor"])
                    rodape[campo], cel_rodape[campo] = val(r, cv), f"{spec['coluna_valor']}{r}"
    nota_cel = lay["rodape"]["nota"]["celula"]
    nota_txt = ws_f[nota_cel].value or ""
    rodape["nota"], cel_rodape["nota"] = nota_txt, nota_cel
    nota = ler_nota(str(nota_txt), lay)
    cab = lay["celulas_cabecalho"]
    ident_planilha = (str(ws_f[cab["identificacao"]].value).strip()
                      if ws_f[cab["identificacao"]].value not in (None, "") else None)
    gravado = dados_gravados(caminho)
    q_salvo, linhas_salvas = _salvos_do_quadro(gravado, ident_planilha or "")
    fatores_salvos = (gravado or {}).get("fatores", {}).get(ident_planilha or "", {}) if q_salvo else {}

    pend: list[Pendencia] = []
    sistema = nota["sistema"]
    if sistema is None:
        coluna_tensao = cols_calc["tensao"][0] if "tensao" in cols_calc else None
        sistema = _sistema_das_formulas(ws_f, coluna_tensao, primeira, total - 1, lay)
        if sistema is not None:
            pend.append(Pendencia(PREMISSA, "quadro", f"sistema {sistema.value} V: é a tensão que as fórmulas da "
                                                      "planilha usam (coluna TENSÃO (V): fase "
                                                      f"{sistema.tensao_fase:g} V); a planilha não traz o sistema "
                                                      "escrito"))
        else:
            pend.append(Pendencia(BLOQUEANTE, "quadro", "sistema de tensão não informado (127/220, 220/380 ou "
                                                        "254/440)", campo="sistema_tensao"))

    serie_mini, _ = serie_do_dispositivo(TipoDispositivo.DISJUNTOR_NBR_NM_60898, carregar("disjuntores"),
                                         carregar("dispositivos_protecao"))
    lin_unit = lay["linha_potencia_unitaria"]
    calculados: dict[str, dict[str, Any]] = {}
    celulas: dict[str, dict[str, str]] = {}
    circuitos: list[LinhaImportada] = []
    avisou_icc = False
    for r in range(primeira, total):
        numero = _numero(ws_f.cell(r, 1).value)
        if numero is None:
            continue
        numero = int(numero)
        onde = f"circuito {numero}"
        pl: list[Pendencia] = []
        fp = _numero(val(r, col("fator_potencia")))
        fp_presumido = col("fator_potencia") is not None and formula(r, col("fator_potencia"))
        if fp is None and fp_presumido:
            fp = _fp_da_formula_padrao(ws_f, r, grupos, lay)
        fp_ok = fp is not None and 0 < fp <= 1
        cargas: list[dict[str, Any]] = []
        soma_w, tem_qtd, falta_carga = 0.0, False, False
        for g, colunas in grupos:
            for c in colunas:
                qtd = _numero(val(r, c))
                if not qtd:
                    continue
                tem_qtd = True
                cel = f"{get_column_letter(c)}{r}"
                unit = _numero(val(lin_unit, c))
                if not unit or unit <= 0:
                    pl.append(Pendencia(BLOQUEANTE, onde, f"quantidade {qtd:g} sem potência unitária "
                                                          f"({get_column_letter(c)}{lin_unit} vazia)", cel, "cargas"))
                    falta_carga = True
                    continue
                if qtd != int(qtd) or qtd < 0:
                    pl.append(Pendencia(BLOQUEANTE, onde, f"quantidade {qtd:g} não é um número inteiro de cargas",
                                        cel, "cargas"))
                    falta_carga = True
                    continue
                soma_w += qtd * unit
                if fp_ok:
                    cargas.append({"descricao": f"{g['rotulo']} {unit:g} W ({cel})", "tipo": g["tipo"],
                                   "potencia_w": unit, "fator_potencia": fp, "fator_potencia_presumido": fp_presumido,
                                   "quantidade": int(qtd)})
        fases = [f for f, c in zip(FASES, cols["fases"]) if val(r, c) not in (None, "")]
        desc = val(r, col("descricao"))
        desc = str(desc).strip() if desc not in (None, "") else ""
        reserva = _texto(desc) == lay["rotulo_reserva"]
        if not tem_qtd and not fases and not desc:
            continue                                   # linha vazia do formulário
        calc = {campo: val(r, cs[0]) for campo, cs in cols_calc.items() if len(cs) == 1}
        calculados[str(numero)] = calc
        celulas[str(numero)] = {campo: _celula(cs[0], r) for campo, cs in cols_calc.items() if len(cs) == 1}

        dados: dict[str, Any] = {"numero": numero, "descricao": desc or f"Circuito {numero}", "cargas": cargas,
                                 "reserva": reserva}
        faltando: list[str] = []
        if tem_qtd and fp_ok and fp_presumido:
            pl.append(Pendencia(PREMISSA, onde, f"FP {fp:g} pela fórmula padrão do modelo (1 para iluminação e quadros, "
                                                "0,92 para o resto), não por dado do equipamento",
                                _celula(col("fator_potencia"), r)))
        if tem_qtd and not fp_ok:
            falta_carga = True
            pl.append(Pendencia(BLOQUEANTE, onde, "fator de potência da linha não informado" if fp is None else
                                f"fator de potência {fp:g} fora de (0, 1]", _celula(col("fator_potencia"), r),
                                "cargas"))
        if falta_carga:
            faltando.append("cargas")
        elif not cargas and not reserva:
            faltando.append("cargas")
            pl.append(Pendencia(BLOQUEANTE, onde, "sem carga e não marcado como RESERVA", campo="cargas"))
        total_w = ws_f.cell(r, col("total_w")).value if col("total_w") else None
        if isinstance(total_w, (int, float)) and not formula(r, col("total_w")) and abs(total_w - soma_w) > 1e-6:
            pl.append(Pendencia(AVISO, onde, f"TOTAL (W) digitado ({total_w:g} W) difere da soma das cargas "
                                             f"({soma_w:g} W): o programa usa as cargas",
                                _celula(col("total_w"), r)))

        if not fases:
            faltando += ["polos", "fases"]
            pl.append(Pendencia(BLOQUEANTE, onde, "nenhuma fase marcada", campo="fases"))
        else:
            sem_neutro = nota["sem_neutro"]
            dados.update(polos=len(fases), fases=fases,
                         tem_neutro=numero not in sem_neutro if sem_neutro is not None else True)
            if len(fases) > 1 and sem_neutro is None:
                pl.append(Pendencia(PREMISSA, onde, "circuito com neutro, como na descrição do cabo da planilha "
                                                    "('…+N…'); informe tem_neutro = false se não houver"))

        # isolação: nota do rodapé (por circuito, trifásicos, todos) ou premissa
        iso = nota["isolacao"].get(numero)
        if iso is None and len(fases) == 3 and nota["isolacao_trifasicos"]:
            iso = nota["isolacao_trifasicos"]
        iso = iso or nota["isolacao_todos"]
        if iso:
            dados.update(iso)
        elif tem_qtd:
            pl.append(Pendencia(PREMISSA, onde, "isolação não informada: PVC 450/750 V (padrão do programa)"))
        isolacao = dados.get("isolacao", Isolacao.PVC.value)

        # método: só pela nota (a grade não tem a coluna)
        texto_metodo = nota["metodo"].get(numero) or nota["metodo_todos"]
        if texto_metodo:
            metodo, arranjo, _ = _metodo(texto_metodo, lay12)
            if metodo is None:
                faltando.append("metodo_referencia")
                pl.append(Pendencia(BLOQUEANTE, onde, f"método '{texto_metodo}' da nota não reconhecido",
                                    cel_rodape["nota"], "metodo_referencia"))
            else:
                dados["metodo_referencia"] = metodo.value
                if arranjo:
                    dados["arranjo"] = arranjo
                elif metodo == MetodoReferencia.E:
                    dados["arranjo"] = "multipolar"
                if metodo == MetodoReferencia.D:
                    dados["linha_subterranea"] = True
        else:
            faltando.append("metodo_referencia")
            pl.append(Pendencia(BLOQUEANTE, onde, "método de instalação não informado: o modelo não tem essa coluna "
                                                  "(as fórmulas da planilha usam a ampacidade B1 em PVC, aba R E X, "
                                                  "colunas J e K)", campo="metodo_referencia"))

        comp = _numero(val(r, col("comprimento")))
        if comp is not None and comp > 0:
            dados["comprimento_m"] = comp
        else:
            faltando.append("comprimento_m")
            pl.append(Pendencia(BLOQUEANTE, onde, "comprimento não informado", _celula(col("comprimento"), r),
                                "comprimento_m"))
        d_fat, f_fat = _fatores(_numero(val(r, col("fct"))), _numero(val(r, col("fca"))), isolacao, onde,
                                _celula(col("fct"), r), _celula(col("fca"), r), pl,
                                subterranea=dados.get("linha_subterranea", False), salvo=linhas_salvas.get(numero),
                                fatores_salvos=fatores_salvos.get("circuitos", {}).get(str(numero)))
        dados.update(d_fat)
        faltando += f_fat
        paralelo = nota["paralelo"].get(numero) or nota["paralelo_todos"]
        if paralelo:
            dados["condutores_paralelo"] = paralelo
            salvo = linhas_salvas.get(numero) or {}
            if paralelo > 1 and salvo.get("condutores_paralelo") == paralelo:
                dados["arranjo_simetrico_confirmado"] = salvo.get("arranjo_simetrico_confirmado", False)
        queda = _numero(val(r, col("queda_admissivel")))
        if queda:
            dados["queda_admissivel_pct"] = queda
        tempo = _numero(val(r, col("tempo")))
        if tempo is not None and 0 < tempo <= 5:
            dados["tempo_atuacao_s"] = tempo
        icc = _numero(val(r, col("icc")))
        calc["icc_informada_ka"] = icc
        if icc is not None and not avisou_icc:
            avisou_icc = True
            pend.append(Pendencia(AVISO, "quadro", "a coluna I_cc dos circuitos não é dado de entrada do programa: ele "
                                                   "calcula a I_cc a partir da fonte e do alimentador (I_cc na origem "
                                                   "do alimentador, no rodapé); o valor da planilha fica só para "
                                                   "comparação", _celula(col("icc"), r)))
        if _numero(val(r, col("i2t"))):
            pl.append(Pendencia(AVISO, onde, "I²t limitado informado: o programa verifica pela I_cc e pelo tempo "
                                             "(S ≥ I√t/k); o I²t do fabricante não é usado", _celula(col("i2t"), r)))

        disj = ws_f.cell(r, col("disjuntor")).value if col("disjuntor") else None
        digitado = isinstance(disj, (int, float)) and not formula(r, col("disjuntor")) and disj > 0
        disp_nota = nota["dispositivo"].get(numero) or nota["dispositivo_todos"]
        if digitado:
            dados["corrente_nominal_a"] = float(disj)
            pl.append(Pendencia(AVISO, onde, f"disjuntor de {disj:g} A digitado no lugar da fórmula: o programa usa "
                                             "essa I_n e verifica", _celula(col("disjuntor"), r)))
        if disp_nota:
            dados.update(disp_nota)
        elif digitado and disj > max(serie_mini):
            dados.update(dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2.value, curva=None)
        elif not digitado and "polos" in dados and sistema is not None and cargas:
            dados.update(_dispositivo(cargas, dados["polos"], sistema, 1.0, onde, pl))
        pend += pl
        circuitos.append(LinhaImportada(numero, r, dados, sorted(set(faltando))))

    # ---- alimentador (rodapé)
    pa: list[Pendencia] = []
    alim: dict[str, Any] = {}
    alim_faltando: list[str] = []
    comp = _numero(rodape.get("comprimento"))
    if comp and comp > 0:
        alim["comprimento_m"] = comp
    else:
        alim_faltando.append("comprimento_m")
        pa.append(Pendencia(BLOQUEANTE, "alimentador", "comprimento não informado", cel_rodape.get("comprimento"),
                            "comprimento_m"))
    if rodape.get("metodo") not in (None, ""):
        metodo, arranjo, _ = _metodo(str(rodape["metodo"]), lay12)
        if metodo is None:
            alim_faltando.append("metodo_referencia")
            pa.append(Pendencia(BLOQUEANTE, "alimentador", f"método '{rodape['metodo']}' não reconhecido",
                                cel_rodape.get("metodo"), "metodo_referencia"))
        else:
            alim["metodo_referencia"] = metodo.value
            if nota["metodo_alimentador"]:
                m_nota, arr_nota, _ = _metodo(nota["metodo_alimentador"], lay12)
                if m_nota == metodo and arr_nota:
                    arranjo = arr_nota
            if arranjo:
                alim["arranjo"] = arranjo
            elif metodo == MetodoReferencia.F:
                pa.append(Pendencia(PREMISSA, "alimentador", "método F sem arranjo: adotado trifólio (padrão do "
                                                             "programa)", cel_rodape.get("metodo")))
            elif metodo == MetodoReferencia.E:
                alim["arranjo"] = "multipolar"
            if metodo == MetodoReferencia.D:
                alim["linha_subterranea"] = True
    else:
        alim_faltando.append("metodo_referencia")
        pa.append(Pendencia(BLOQUEANTE, "alimentador", "método de instalação não informado",
                            cel_rodape.get("metodo"), "metodo_referencia"))
    queda = _numero(rodape.get("queda_admissivel"))
    if queda:
        alim["queda_admissivel_pct"] = queda
    if nota["isolacao_alimentador"]:
        alim.update(nota["isolacao_alimentador"])
    else:
        pa.append(Pendencia(PREMISSA, "alimentador", "isolação não informada: EPR/XLPE 0,6/1 kV (padrão do "
                                                     "programa)"))
    d_fat, f_fat = _fatores(_numero(rodape.get("fct")), _numero(rodape.get("fca")),
                            alim.get("isolacao", Isolacao.EPR_XLPE.value), "alimentador", cel_rodape.get("fct"),
                            cel_rodape.get("fca"), pa, subterranea=alim.get("linha_subterranea", False),
                            salvo=q_salvo["alimentador"] if q_salvo else None,
                            fatores_salvos=fatores_salvos.get("alimentador"))
    alim.update(d_fat)
    alim_faltando += f_fat
    if nota["dispositivo_alimentador"]:
        alim.update(nota["dispositivo_alimentador"])
    if nota["paralelo_alimentador"]:
        alim["condutores_paralelo"] = nota["paralelo_alimentador"]
        if q_salvo and q_salvo["alimentador"].get("condutores_paralelo") == nota["paralelo_alimentador"]:
            alim["arranjo_simetrico_confirmado"] = q_salvo["alimentador"].get("arranjo_simetrico_confirmado", False)
    icc = _numero(rodape.get("icc"))
    if icc and icc > 0:
        alim["icc_presumida_ka"] = icc
    tempo = _numero(rodape.get("tempo"))
    if tempo is not None and 0 < tempo <= 5:
        alim["tempo_atuacao_s"] = tempo
    cel_disj = None
    for r in range(total, total + 1):
        if "disjuntor" in cols and not formula(r, col("disjuntor")):
            v = ws_f.cell(r, col("disjuntor")).value
            if isinstance(v, (int, float)) and v > 0:
                alim["corrente_nominal_a"] = float(v)
                cel_disj = _celula(col("disjuntor"), r)
    if cel_disj:
        pa.append(Pendencia(AVISO, "alimentador", f"disjuntor geral de {alim['corrente_nominal_a']:g} A digitado no "
                                                  "lugar da fórmula: o programa usa essa I_n e verifica", cel_disj))
    pend += pa

    quadro: dict[str, Any] = {}
    fd = _numero(rodape.get("fator_demanda_geral"))
    if fd is not None:
        if 0 < fd <= 1:
            quadro["fator_demanda_geral"] = fd
        else:
            pend.append(Pendencia(BLOQUEANTE, "quadro", f"fator de demanda geral {fd:g}: a planilha multiplica a carga "
                                                        "direto por ele; informe a fração entre 0 e 1",
                                  cel_rodape.get("fator_demanda_geral"), "fator_demanda_geral"))
    reserva_va = _numero(rodape.get("carga_reserva"))
    if reserva_va is not None and reserva_va >= 0:
        quadro["reserva_va_total"] = reserva_va
    if nota["esquema"]:
        quadro["esquema_aterramento"] = nota["esquema"].value
    else:
        pend.append(Pendencia(PREMISSA, "quadro", "esquema de aterramento não está na planilha: TN-S (padrão do "
                                                  "programa) — confirme; muda a verificação de choque"))
    projeto: dict[str, Any] = {}
    if nota["origem"]:
        projeto["origem_instalacao"] = nota["origem"]
    else:
        pend.append(Pendencia(BLOQUEANTE, "projeto", "origem da instalação (NBR 5410, 6.2.7.1: A, B, C ou D) não está "
                                                     "na planilha; define o limite total de queda de tensão",
                              campo="origem_instalacao"))
    if any(t.startswith(normalizar_texto(lay["frases_nota"]["prefixo_queda_alimentador"]))
           for t in _linhas_nota(str(nota_txt))):
        pend.append(Pendencia(AVISO, "projeto", "a nota da planilha fixa limites de queda de tensão; no programa eles "
                                                "são as premissas de projeto (barra lateral) e a queda admissível de "
                                                "cada linha", nota_cel))

    calculados["TOTAL"] = {campo: val(total, cs[0]) for campo, cs in cols_calc.items() if len(cs) == 1}
    celulas["TOTAL"] = {campo: _celula(cs[0], total) for campo, cs in cols_calc.items() if len(cs) == 1}
    calculados["RODAPE"], celulas["RODAPE"] = rodape, cel_rodape

    cab = lay["celulas_cabecalho"]
    ident = identificacao or (str(ws_f[cab["identificacao"]].value).strip()
                              if ws_f[cab["identificacao"]].value not in (None, "") else "QD")
    local = str(ws_f[cab["local"]].value).strip() if ws_f[cab["local"]].value not in (None, "") else ""
    return Importacao(arquivo=str(caminho), identificacao=ident, local=local, sistema=sistema, circuitos=circuitos,
                      alimentador=alim, alimentador_faltando=sorted(set(alim_faltando)), quadro=quadro,
                      pendencias=pend, calculados=calculados, celulas=celulas, projeto=projeto)


def modelo_da_planilha(caminho: str | Path) -> str:
    """'qlf' ou 'rev12' (layout da aba QUADRO DE CARGA reconhecido pelos cabeçalhos)."""
    return "qlf" if abas_qlf(caminho) else "rev12"


def importar_planilha_quadro(caminho: str | Path, *, aba: str | None = None,
                             identificacao: str | None = None) -> Importacao:
    """Importa qualquer dos dois modelos de planilha, reconhecido pelo cabeçalho."""
    if modelo_da_planilha(caminho) == "qlf":
        return importar_qlf(caminho, aba=aba, identificacao=identificacao)
    from quadros.io.importar_quadro import importar_quadro
    return importar_quadro(caminho, identificacao=identificacao)


__all__ = ["abas_qlf", "dados_gravados", "eh_aba_qlf", "importar_planilha_quadro", "importar_qlf", "layout_qlf",
           "ler_lista_circuitos", "ler_nota", "modelo_da_planilha", "projeto_gravado", "temperatura_do_fct"]
