"""Ponte entre o projeto (pydantic) e a interface: grades editáveis, rótulos e mensagens de entrada em português.

Nada aqui depende do Streamlit: são funções puras, testadas em testes/test_interface.py. O estado da interface é o
dicionário do projeto (`Projeto.model_dump(mode="json")`), que pode estar incompleto enquanto o usuário edita;
a validação acontece à parte e devolve a lista do que falta, sem presumir nada.
"""

from __future__ import annotations

import types
import typing
from enum import Enum
from typing import Any, Literal, get_args, get_origin

import pandas as pd
from pydantic import BaseModel, ValidationError

from quadros.io.importar_quadro import Importacao, completar_linha
from quadros.modelos import (Alimentador, Carga, Circuito, ConfiguracaoProjeto, LinhaEletrica, MetodoReferencia,
                             Projeto, Quadro, SistemaTensao, Transformador)
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.relatorio.comum import nome_criterio

# ---------------------------------------------------------------------- rótulos

ROTULOS: dict[str, str] = {
    # projeto
    "nome": "Nome do projeto", "origem_instalacao": "Origem da instalação (6.2.7.1)",
    "potencia_kva": "Potência (kVA)", "impedancia_pct": "Impedância Z (%)", "perdas_cobre_w": "Perdas no cobre (W)",
    # quadro
    "identificacao": "Identificação", "local": "Local", "sistema_tensao": "Sistema (V)",
    "esquema_aterramento": "Esquema de aterramento", "fator_demanda_geral": "Fator de demanda geral",
    "fator_diversidade": "Fator de diversidade", "reserva_va_por_circuito": "Reserva por circuito reserva (VA)",
    "reserva_va_total": "Carga reserva global (VA)",
    "quadro_montante": "Quadro montante", "queda_acumulada_montante_pct": "Queda a montante (%)",
    # circuito
    "numero": "Nº", "descricao": "Descrição", "polos": "Polos", "fases": "Fases", "tem_neutro": "Neutro",
    "reserva": "Reserva", "quadro_alimentado": "Alimenta o quadro", "fator_demanda": "FD",
    "queda_admissivel_pct": "Queda adm. (%)",
    # linha
    "comprimento_m": "Comprimento (m)", "metodo_referencia": "Método", "isolacao": "Isolação",
    "tensao_isolamento": "Tensão de isolamento", "arranjo": "Arranjo", "reatancia_ohm_km": "X_L de catálogo (Ω/km)",
    "linha_subterranea": "Linha subterrânea", "temperatura_ambiente_c": "Temp. ambiente (°C)",
    "forma_agrupamento": "Agrupamento (Tab. 42)", "circuitos_agrupados": "Circuitos agrupados",
    "diretamente_enterrado": "Diretamente enterrado (Tab. 44)", "dutos_enterrados": "Dutos enterrados (Tab. 45)",
    "espacamento_dutos_m": "Espaçamento entre dutos (m)", "espacamento_cabos_enterrados": "Espaçamento entre cabos",
    "profundidade_m": "Profundidade (m)", "resistividade_termica_solo_kmw": "Resistividade térmica do solo (K·m/W)",
    "condutores_paralelo": "Condutores em paralelo por fase", "arranjo_simetrico_confirmado": "Arranjo simétrico confirmado",
    "tdh_terceira_harmonica_pct": "TDH 3ª harmônica (%)", "pe_enfeixado": "PE no mesmo conduto",
    "pe_protecao_mecanica": "PE com proteção mecânica", "permitir_neutro_reduzido": "Permitir neutro reduzido",
    "eletroduto_diametro_interno_mm": "Ø interno real do eletroduto (mm)",
    "eletroduto_trecho_max_m": "Maior trecho entre caixas (m)", "eletroduto_curvas_90": "Curvas de 90° no trecho",
    "eletroduto_area_externa": "Eletroduto em área externa", "raio_curvatura_disponivel_mm": "Raio de curvatura disponível (mm)",
    "diametro_externo_cabos_mm": "Ø externo dos cabos por seção (JSON)", "dispositivo": "Dispositivo",
    "curva": "Curva", "corrente_nominal_a": "I_n imposta (A)", "corrente_regulagem_a": "I_r (A)",
    "disparo_magnetico_multiplo": "Disparo magnético (× I_n)", "tempo_atuacao_s": "Tempo de atuação (s)",
    "icc_presumida_ka": "I_cc presumida no início (kA)", "impedancia_montante_ohm": "(R, X) a montante (Ω, JSON)",
    # carga
    "tipo": "Tipo", "potencia_w": "Potência (W)", "fator_potencia": "FP", "fator_potencia_presumido": "FP presumido",
    "rendimento": "Rendimento", "quantidade": "Qtd.", "tensao_nominal_v": "Tensão da carga (V)",
    # configuração
    "queda_max_alimentador_pct": "Queda máx. em alimentador (%)", "queda_max_circuito_pct": "Queda máx. em circuito (%)",
    "taxa_ocupacao_projeto_pct": "Ocupação máx. de projeto (%)", "desequilibrio_max_pct": "Desequilíbrio máx. (%)",
    "aplicar_piso_disjuntor_por_tipo": "Piso de disjuntor por tipo de carga", "piso_disjuntor_a": "Pisos de disjuntor (A, JSON)",
    "usar_temperatura_real_na_queda": "Queda com temperatura real (A.3.2)",
    "aplicar_correcao_profundidade": "Aplicar FCP (não normativo)", "situacao_choque": "Situação (Tabela 25)",
    "fca_minimo_aviso": "FCA mínimo antes de AVISO", "folga_piso_disjuntor_aviso_pct": "Folga do piso antes de AVISO (%)",
    "barramento_configuracao": "Barramento (barras por fase)", "corrente_alimentador": "Corrente do alimentador",
    "corrente_queda": "Corrente na queda de tensão", "margem_queda_aviso_pct": "Margem de queda para AVISO (%)",
    "piso_reativo_aviso_fracao": "Piso reativo para AVISO (fração do limite)",
    "tolerancia_tensao_carga_pct": "Tolerância de tensão da carga (%)",
}

ORIGENS = {"A": "A — transformador próprio", "B": "B — transformador da distribuidora",
           "C": "C — ponto de entrega em BT", "D": "D — gerador próprio"}
OPCOES_LEGIVEIS: dict[str, str] = {
    "disjuntor_nbr_nm_60898": "minidisjuntor (NBR NM 60898)", "disjuntor_iec_60947_2": "caixa moldada (IEC 60947-2)",
    "fusivel_gg": "fusível gG", "situacao_1": "situação 1", "situacao_2": "situação 2",
    "fase_mais_carregada": "fase mais carregada", "equilibrada": "S / (√3·V), como a planilha",
    "projeto": "I_b", "nominal": "I_n", "um_circuito_por_duto": "um circuito por duto",
    "um_condutor_por_duto": "um condutor por duto", "iluminacao": "iluminação", "tug": "TUG", "tue": "TUE",
    "ar_condicionado": "ar-condicionado", "motor": "motor", "quadro": "quadro", "reserva": "reserva",
    "trifolio": "trifólio", "multipolar": "multipolar", "justapostos_plano": "justapostos em plano",
    "espacados_horizontal": "espaçados na horizontal", "espacados_vertical": "espaçados na vertical",
}


def rotulo(campo: str) -> str:
    return ROTULOS.get(campo, campo.replace("_", " "))


def legivel(valor: Any, campo: str | None = None) -> str:
    """Texto de uma opção para a tela; o mapa depende do campo (a origem "B" não é a curva "B")."""
    if valor is None:
        return "—"
    v = str(valor.value if isinstance(valor, Enum) else valor)
    if campo == "origem_instalacao":
        return ORIGENS.get(v, v)
    return OPCOES_LEGIVEIS.get(v, v)


def de_legivel(texto: Any, opcoes: list[Any], campo: str | None = None) -> Any:
    """Inverso de legivel dentro das opções do campo."""
    return {legivel(o, campo): o for o in opcoes}.get(texto, texto)


# ---------------------------------------------------------------------- tipo de cada campo (para gerar o widget)

def tipo_campo(modelo: type[BaseModel], campo: str) -> tuple[str, bool, list[Any]]:
    """(tipo, opcional, opções). tipo ∈ numero | inteiro | booleano | opcoes | texto | json."""
    anot = modelo.model_fields[campo].annotation
    opcional = False
    if get_origin(anot) in (typing.Union, types.UnionType):
        args = [a for a in get_args(anot) if a is not type(None)]
        opcional = len(args) < len(get_args(anot))
        anot = args[0] if len(args) == 1 else anot
    if get_origin(anot) is Literal:
        return "opcoes", opcional, list(get_args(anot))
    if isinstance(anot, type) and issubclass(anot, Enum):
        return "opcoes", opcional, [m.value for m in anot]
    if anot is bool:
        return "booleano", opcional, []
    if anot is int:
        return "inteiro", opcional, []
    if anot is float:
        return "numero", opcional, []
    if anot is str:
        return "texto", opcional, []
    return "json", opcional, []


# ---------------------------------------------------------------------- grade de circuitos

COLUNAS_CIRCUITO = ["numero", "descricao", "polos", "fases", "tem_neutro", "reserva", "quadro_alimentado",
                    "metodo_referencia", "arranjo", "isolacao", "tensao_isolamento", "comprimento_m",
                    "queda_admissivel_pct", "fator_demanda", "temperatura_ambiente_c", "forma_agrupamento",
                    "circuitos_agrupados", "dispositivo", "curva", "corrente_nominal_a"]
COLUNAS_CARGA = ["circuito", "descricao", "tipo", "potencia_w", "quantidade", "fator_potencia",
                 "fator_potencia_presumido", "rendimento", "tensao_nominal_v"]
OPCIONAIS_GRADE = {c for c in COLUNAS_CIRCUITO if c in Circuito.model_fields and tipo_campo(Circuito, c)[1]}
# o que fica fora da grade e vai para "Detalhes da linha"
CAMPOS_AVANCADOS = [c for c in LinhaEletrica.model_fields if c not in COLUNAS_CIRCUITO
                    and c not in ("linha_subterranea",)]


def vazio(v: Any) -> bool:
    """None, NaN, pd.NA ou texto em branco (o que a grade devolve numa célula vazia)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return True
    if isinstance(v, (list, dict, tuple)):
        return False
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _limpo(v: Any) -> Any:
    if vazio(v):
        return None
    if hasattr(v, "item"):          # numpy → python
        v = v.item()
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return v                    # mantém float: comprimento 20.0 continua 20.0
    return v


def fases_texto(fases: list[str] | None) -> str:
    return "".join(fases or [])


def texto_fases(texto: Any) -> list[str]:
    if vazio(texto):
        return []
    return [f for f in str(texto).upper() if f in "ABC"]


def circuitos_para_linhas(circuitos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Uma linha por circuito; '_base' (coluna oculta) liga a linha ao circuito de origem."""
    linhas = []
    for i, c in enumerate(circuitos):
        linha = {"_base": i, **{campo: c.get(campo) for campo in COLUNAS_CIRCUITO}}
        linha["fases"] = fases_texto(c.get("fases"))
        linha["quadro_alimentado"] = c.get("quadro_alimentado") or ""
        linhas.append(linha)
    return linhas


def linhas_para_circuitos(linhas: list[dict[str, Any]], base: list[dict[str, Any]],
                          cargas: dict[int, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Grade editada → circuitos. A linha i da grade original guarda os campos avançados de base[i]; linha nova
    começa sem eles. 'linha_subterranea' segue o método (D ⇔ subterrânea, regra do modelo). Linhas totalmente
    vazias são ignoradas."""
    circuitos = []
    for i, linha in enumerate(linhas):
        valores = {campo: _limpo(linha.get(campo)) for campo in COLUNAS_CIRCUITO}
        if all(v is None or v is False for k, v in valores.items() if k != "fases") and not texto_fases(
                linha.get("fases")):
            continue
        origem = _limpo(linha.get("_base"))
        origem = int(origem) if isinstance(origem, (int, float)) and not isinstance(origem, bool) else None
        anterior = base[origem] if origem is not None and 0 <= origem < len(base) else {}
        c = {k: v for k, v in anterior.items() if k not in COLUNAS_CIRCUITO and k != "cargas"}
        for campo, v in valores.items():
            if v is not None:
                c[campo] = v
            elif campo in OPCIONAIS_GRADE:        # vazio na grade = "não informado", não o padrão do modelo
                c[campo] = None
        c["fases"] = texto_fases(linha.get("fases"))
        for campo in ("numero", "polos", "forma_agrupamento", "circuitos_agrupados"):
            if isinstance(c.get(campo), float) and c[campo].is_integer():
                c[campo] = int(c[campo])
        c["linha_subterranea"] = c.get("metodo_referencia") == MetodoReferencia.D.value
        c["cargas"] = cargas.get(c.get("numero"), [])
        circuitos.append(c)
    return circuitos


def cargas_para_linhas(circuitos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    linhas = []
    for c in circuitos:
        for k in c.get("cargas") or []:
            linhas.append({"circuito": c.get("numero"), **{campo: k.get(campo) for campo in COLUNAS_CARGA[1:]}})
    return linhas


def linhas_para_cargas(linhas: list[dict[str, Any]]) -> tuple[dict[int, list[dict[str, Any]]], list[str]]:
    """Grade de cargas → cargas por número de circuito, e avisos de linha sem circuito."""
    por_circuito: dict[int, list[dict[str, Any]]] = {}
    avisos = []
    for i, linha in enumerate(linhas, start=1):
        valores = {campo: _limpo(linha.get(campo)) for campo in COLUNAS_CARGA}
        if all(v is None for k, v in valores.items() if k != "fator_potencia_presumido"):
            continue
        n = valores.pop("circuito")
        if n is None:
            avisos.append(f"carga da linha {i} ('{valores.get('descricao') or 'sem descrição'}') sem circuito")
            continue
        n = int(n)
        carga = {k: v for k, v in valores.items() if v is not None}
        if isinstance(carga.get("quantidade"), float):
            carga["quantidade"] = int(carga["quantidade"])
        por_circuito.setdefault(n, []).append(carga)
    return por_circuito, avisos


# ---------------------------------------------------------------------- projetos novos e importados

def alimentador_vazio() -> dict[str, Any]:
    return {"comprimento_m": None, "metodo_referencia": None}


def quadro_vazio(identificacao: str, sistema: str = SistemaTensao.V127_220.value,
                 montante: str | None = None) -> dict[str, Any]:
    return {"identificacao": identificacao, "local": "", "sistema_tensao": sistema, "circuitos": [],
            "alimentador": alimentador_vazio(), "quadro_montante": montante}


def projeto_vazio() -> dict[str, Any]:
    return {"nome": "", "origem_instalacao": None, "transformador": None,
            "configuracao": ConfiguracaoProjeto().model_dump(mode="json"), "quadros": [quadro_vazio("QGBT")]}


def quadro_da_importacao(imp: Importacao) -> dict[str, Any]:
    """Quadro importado como está, para o editor: o que a planilha não traz fica vazio e a validação aponta."""
    circuitos = []
    for li in imp.circuitos:
        if li.vazia:
            continue
        dados = completar_linha(li, None)
        dados.setdefault("cargas", [])
        for campo in li.faltando:
            if campo not in ("cargas", "linha_subterranea"):
                dados.setdefault(campo, None)
        circuitos.append(dados)
    alim = {**alimentador_vazio(), **imp.alimentador}
    q = {"identificacao": imp.identificacao, "local": imp.local,
         "sistema_tensao": imp.sistema.value if imp.sistema else None,
         "circuitos": circuitos, "alimentador": alim, "quadro_montante": None, **imp.quadro}
    return q


# ---------------------------------------------------------------------- validação com mensagens em português

MENSAGENS = {
    "missing": "obrigatório",
    "string_too_short": "não pode ficar vazio",
    "too_short": "informe pelo menos um",
    "extra_forbidden": "campo desconhecido",
    "float_parsing": "número inválido", "float_type": "número inválido",
    "int_parsing": "número inteiro inválido", "int_type": "número inteiro inválido",
    "int_from_float": "deve ser inteiro",
    "bool_parsing": "sim ou não", "bool_type": "sim ou não",
    "string_type": "texto inválido", "list_type": "lista inválida", "dict_type": "objeto inválido",
}


def _texto_erro(e: dict[str, Any]) -> str:
    tipo, ctx = e["type"], e.get("ctx") or {}
    if tipo == "value_error":
        return str(e["msg"]).removeprefix("Value error, ")
    if e.get("input", "") is None or tipo == "missing":
        return "obrigatório"
    if tipo == "greater_than":
        return f"deve ser maior que {ctx['gt']:g}"
    if tipo == "greater_than_equal":
        return f"deve ser no mínimo {ctx['ge']:g}"
    if tipo == "less_than":
        return f"deve ser menor que {ctx['lt']:g}"
    if tipo == "less_than_equal":
        return f"deve ser no máximo {ctx['le']:g}"
    if tipo in ("enum", "literal_error"):
        return f"valor '{e.get('input')}' fora das opções ({str(ctx.get('expected', '')).replace(' or ', ' ou ')})"
    if tipo in ("none_required",) or (e.get("input") is None and tipo.endswith("_type")):
        return "obrigatório"
    return MENSAGENS.get(tipo, str(e["msg"]))


def _onde(loc: tuple, dados: dict[str, Any]) -> str:
    partes, atual = [], dados
    i = 0
    while i < len(loc):
        chave = loc[i]
        if chave == "quadros" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            atual = (dados.get("quadros") or [{}])[loc[i + 1]] if loc[i + 1] < len(dados.get("quadros") or []) else {}
            partes.append(f"quadro {atual.get('identificacao') or loc[i + 1] + 1}")
            i += 2
            continue
        if chave == "circuitos" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            circ = (atual.get("circuitos") or [])
            c = circ[loc[i + 1]] if loc[i + 1] < len(circ) else {}
            partes.append(f"circuito {c.get('numero') or loc[i + 1] + 1}")
            atual = c
            i += 2
            continue
        if chave == "cargas" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            ks = atual.get("cargas") or []
            k = ks[loc[i + 1]] if loc[i + 1] < len(ks) else {}
            partes.append(f"carga '{k.get('descricao') or loc[i + 1] + 1}'")
            i += 2
            continue
        if chave in ("alimentador", "transformador", "configuracao"):
            partes.append(chave)
        elif isinstance(chave, str):
            partes.append(rotulo(chave))
        i += 1
    return " › ".join(partes) if partes else "projeto"


def validar_projeto(dados: dict[str, Any]) -> tuple[Projeto | None, list[str]]:
    """Projeto válido, ou None e a lista do que corrigir (em português, com o lugar de cada coisa)."""
    try:
        return Projeto.model_validate(dados), []
    except ValidationError as e:
        vistos, erros = set(), []
        for x in e.errors():
            texto = f"{_onde(tuple(x['loc']), dados)}: {_texto_erro(x)}"
            if texto not in vistos:
                vistos.add(texto)
                erros.append(texto)
        return None, erros


# ---------------------------------------------------------------------- tabela de resultados

def linhas_resultado(projeto: Projeto, resultado: ResultadoProjeto, ident: str) -> list[dict[str, Any]]:
    q, rq = projeto.quadro(ident), resultado.quadros[ident]
    linhas = []
    pares = [("Alimentador", f"alimentador de {ident}", rq.alimentador)]
    pares += [(str(c.numero), c.descricao, rq.circuitos.get(c.numero)) for c in q.circuitos]
    for rot, desc, r in pares:
        if r is None:
            continue
        acum = r.criterios.get("queda_acumulada")
        linhas.append({
            "Circuito": rot, "Descrição": desc, "I_b (A)": r.corrente_projeto_a,
            "I_n (A)": r.protecao.valor if r.protecao else None,
            "Cabos": r.descricao_cabos if r.secao_fase else "—",
            "Critério dominante": nome_criterio(r.dominante),
            "ΔV trecho (%)": r.queda_trecho_pct, "ΔV acumulada (%)": acum.valor if acum else None,
            "Situação": r.status,
        })
    return linhas


__all__ = ["CAMPOS_AVANCADOS", "COLUNAS_CARGA", "COLUNAS_CIRCUITO", "Alimentador", "Carga", "Circuito",
           "Quadro", "Transformador", "alimentador_vazio", "cargas_para_linhas", "circuitos_para_linhas", "legivel",
           "linhas_para_cargas", "linhas_para_circuitos", "linhas_resultado", "projeto_vazio", "quadro_da_importacao",
           "quadro_vazio", "rotulo", "tipo_campo", "validar_projeto"]
