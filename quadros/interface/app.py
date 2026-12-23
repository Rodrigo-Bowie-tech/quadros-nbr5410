"""Interface gráfica (Streamlit) — mesma engine da linha de comando, nada calculado aqui.

    python -m quadros interface          (ou: python -m streamlit run quadros/interface/app.py)

O estado é o dicionário do projeto em st.session_state, salvo automaticamente em %USERPROFILE%\\.quadros\\
(ou na pasta de QUADROS_AUTOSAVE) para sobreviver a um recarregamento da página.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import tempfile
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from quadros.interface.grade import (CAMPOS_AVANCADOS, COLUNAS_CARGA, COLUNAS_CIRCUITO, Alimentador,
                                     Carga, Circuito, cargas_para_linhas, circuitos_para_linhas, de_legivel, legivel,
                                     linhas_para_cargas, linhas_para_circuitos, linhas_resultado, projeto_vazio,
                                     quadro_da_importacao, quadro_vazio, rotulo, tipo_campo, validar_projeto)
from quadros.io.tabelas import PASTA_DADOS, carregar, tabelas_calculo
from quadros.modelos import ConfiguracaoProjeto, Projeto, Quadro, Transformador
from quadros.nucleo.projeto import calcular_projeto
from quadros.nucleo.resultado import Nivel
from quadros.relatorio.comum import nome_criterio, num
from quadros.relatorio.memoria import memoria_linha

EXEMPLO = PASTA_DADOS / "exemplos" / "projeto_exemplo.json"
NO_NAVEGADOR = os.environ.get("QUADROS_NAVEGADOR") == "1"     # versão web (stlite/Pyodide)
PASTA_AUTOSAVE = Path(os.environ.get("QUADROS_AUTOSAVE", Path.home() / ".quadros"))
ARQUIVO_AUTOSAVE = PASTA_AUTOSAVE / "ultimo_projeto.json"
COR = {"OK": "green", "AVISO": "orange", "ERRO": "red", "NÃO VERIFICADO": "gray"}
ICONE = {"OK": "✅", "AVISO": "⚠️", "ERRO": "⛔", "NÃO VERIFICADO": "➖", "INFO": "ℹ️"}
# colunas principais do alimentador (o resto vai em "Detalhes")
CAMPOS_ALIMENTADOR = ["comprimento_m", "metodo_referencia", "arranjo", "isolacao", "tensao_isolamento",
                      "queda_admissivel_pct", "temperatura_ambiente_c", "forma_agrupamento", "circuitos_agrupados",
                      "dispositivo", "curva", "corrente_nominal_a"]
CAMPOS_QUADRO = ["local", "sistema_tensao", "esquema_aterramento", "fator_demanda_geral", "fator_diversidade",
                 "reserva_va_por_circuito", "reserva_va_total"]
ROTULO_GRADE = {"fases": "Fases (A, AB, ABC…)"}

ss = st.session_state


# ====================================================================== estado

@st.cache_resource
def tabelas():
    return tabelas_calculo()


@st.cache_resource(max_entries=8)
def calcular(texto: str):
    projeto = Projeto.model_validate_json(texto)
    return projeto, calcular_projeto(projeto, tabelas())


def iniciar() -> None:
    if "projeto" in ss:
        return
    dados = None
    if ARQUIVO_AUTOSAVE.exists():
        try:
            dados = json.loads(ARQUIVO_AUTOSAVE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            dados = None
    ss.projeto = dados or projeto_vazio()
    ss.versao = 0
    ss.quadro_ativo = 0
    ss.pendencias_importacao = {}
    ss.aviso_recuperado = dados is not None


def substituir_projeto(dados: dict[str, Any], *, pendencias: dict[str, list] | None = None) -> None:
    ss.projeto = dados
    ss.versao += 1
    ss.quadro_ativo = 0
    ss.pendencias_importacao = pendencias or {}
    ss.pop("saidas", None)


def reconstruir() -> None:
    """Mudança feita fora das grades: elas são recriadas a partir do projeto."""
    ss.versao += 1


def autosalvar() -> None:
    try:
        PASTA_AUTOSAVE.mkdir(parents=True, exist_ok=True)
        ARQUIVO_AUTOSAVE.write_text(json.dumps(ss.projeto, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:   # pragma: no cover - sem permissão de escrita: a interface segue sem autosalvar
        return
    if NO_NAVEGADOR:   # pragma: no cover - só no Pyodide
        gravar_no_navegador()


def gravar_no_navegador() -> None:   # pragma: no cover - só no Pyodide
    """Leva o autosave da memória para o IndexedDB. O stlite faz isso ao fim de cada execução, mas descarta o pedido
    se outro está em andamento, e assim a última edição se perdia ao recarregar a página."""
    import pyodide_js
    from pyodide.ffi import create_once_callable

    def fim(erro=None):
        if erro:
            print(f"autosave não gravado no navegador: {erro}")

    pyodide_js.FS.syncfs(False, create_once_callable(fim))


def chave(*partes: Any) -> str:
    return ".".join(str(p) for p in (*partes, ss.versao))


# ====================================================================== widget de um campo do modelo

def editar_campo(modelo, campo: str, dados: dict[str, Any], prefixo: str, cont=st) -> None:
    """Widget gerado pelo tipo do campo no modelo; grava o valor em dados[campo]."""
    tipo, opcional, opcoes = tipo_campo(modelo, campo)
    info = modelo.model_fields[campo]
    if campo in dados:
        atual = dados[campo]
    else:
        atual = None if info.is_required() else info.get_default(call_default_factory=True)
    if isinstance(atual, Enum):
        atual = atual.value
    k, label, ajuda = chave(prefixo, campo), rotulo(campo), info.description
    if tipo == "opcoes":
        ops = ([None] if opcional or atual is None else []) + opcoes
        novo = cont.selectbox(label, ops, index=ops.index(atual) if atual in ops else 0,
                              format_func=lambda v: legivel(v, campo), key=k, help=ajuda)
    elif tipo == "booleano" and opcional:
        ops = [None, True, False]
        novo = cont.selectbox(label, ops, index=ops.index(atual) if atual in ops else 0,
                              format_func=lambda v: {None: "não informado", True: "sim", False: "não"}[v],
                              key=k, help=ajuda)
    elif tipo == "booleano":
        novo = cont.checkbox(label, value=bool(atual), key=k, help=ajuda)
    elif tipo in ("inteiro", "numero"):
        # criado com value=None e o valor inicial no estado: assim o usuário consegue esvaziar o campo
        if k not in ss and atual is not None:
            ss[k] = int(atual) if tipo == "inteiro" else float(atual)
        if tipo == "inteiro":
            novo = cont.number_input(label, value=None, step=1, key=k, help=ajuda)
        else:
            novo = cont.number_input(label, value=None, format="%g", key=k, help=ajuda)
    elif tipo == "texto":
        novo = cont.text_input(label, value=atual or "", key=k, help=ajuda)
    else:
        texto = cont.text_input(label, value="" if atual is None else json.dumps(atual), key=k, help=ajuda)
        try:
            novo = json.loads(texto) if texto.strip() else None
        except json.JSONDecodeError:
            cont.error(f"{label}: JSON inválido")
            novo = atual
    dados[campo] = novo     # vazio num campo obrigatório fica vazio: a lista do que corrigir aponta, nada é presumido


def editar_campos(modelo, campos: list[str], dados: dict[str, Any], prefixo: str, colunas: int = 4) -> None:
    cols = st.columns(colunas)
    for i, campo in enumerate(campos):
        editar_campo(modelo, campo, dados, prefixo, cols[i % colunas])


# ====================================================================== barra lateral: arquivo e projeto

def ao_abrir_arquivo() -> None:
    arq = ss.get("arquivo_projeto")
    if arq is None:
        return
    try:
        dados = json.loads(arq.getvalue().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        ss.erro_abertura = f"{arq.name}: não é um JSON de projeto ({e})"
        return
    ss.erro_abertura = None
    substituir_projeto(dados)


def barra_lateral() -> None:
    sb = st.sidebar
    sb.header("Projeto")
    c1, c2 = sb.columns(2)
    if c1.button("Novo", width="stretch", help="Projeto vazio com um quadro"):
        substituir_projeto(projeto_vazio())
        st.rerun()
    if c2.button("Exemplo", width="stretch", help="QGBT alimentando o QD-40 (40 circuitos)"):
        substituir_projeto(json.loads(EXEMPLO.read_text(encoding="utf-8")))
        st.rerun()
    sb.file_uploader("Abrir projeto (.json)", type=["json"], key="arquivo_projeto", on_change=ao_abrir_arquivo)
    if ss.get("erro_abertura"):
        sb.error(ss.erro_abertura)
    nome_arq = (ss.projeto.get("nome") or "projeto").strip().replace(" ", "_")[:60]
    sb.download_button("Salvar projeto (.json)", json.dumps(ss.projeto, ensure_ascii=False, indent=2),
                       file_name=f"{nome_arq}.json", mime="application/json", width="stretch")
    if ss.get("aviso_recuperado"):
        sb.caption("Último projeto recuperado automaticamente.")

    p = ss.projeto
    sb.divider()
    editar_campo(Projeto, "nome", p, "proj", sb)
    editar_campo(Projeto, "origem_instalacao", p, "proj", sb)
    tem_trafo = sb.checkbox("Transformador do projeto (para o curto-circuito)", value=p.get("transformador") is not None,
                            key=chave("proj", "tem_trafo"))
    if tem_trafo:
        p["transformador"] = p.get("transformador") or {"potencia_kva": None, "impedancia_pct": None}
        for campo in ("potencia_kva", "impedancia_pct", "perdas_cobre_w"):
            editar_campo(Transformador, campo, p["transformador"], "trafo", sb)
    else:
        p["transformador"] = None
    with sb.expander("Premissas de projeto (não são regra da norma)"):
        p["configuracao"] = p.get("configuracao") or {}
        for campo in ConfiguracaoProjeto.model_fields:
            editar_campo(ConfiguracaoProjeto, campo, p["configuracao"], "cfg")


# ====================================================================== aba Quadros

def _ids() -> list[str]:
    return [q.get("identificacao") or f"(quadro {i + 1})" for i, q in enumerate(ss.projeto["quadros"])]


def _renomear(antigo: str, novo: str) -> None:
    for q in ss.projeto["quadros"]:
        if q.get("quadro_montante") == antigo:
            q["quadro_montante"] = novo
        for c in q.get("circuitos", []):
            if c.get("quadro_alimentado") == antigo:
                c["quadro_alimentado"] = novo


def gerenciar_quadros() -> int:
    ids = _ids()
    ss.quadro_ativo = min(ss.quadro_ativo, len(ids) - 1)
    c1, c2, c3 = st.columns([3, 2, 1])
    i = c1.selectbox("Quadro", range(len(ids)), index=ss.quadro_ativo, format_func=lambda j: ids[j],
                     key=chave("quadro_ativo"))
    ss.quadro_ativo = i
    with c2.popover("Adicionar quadro", width="stretch"):
        novo = st.text_input("Identificação do novo quadro", key=chave("novo_id"))
        montante = st.selectbox("Alimentado por", [None, *ids], format_func=lambda v: v or "nenhum (origem)",
                                key=chave("novo_montante"))
        if st.button("Criar", key=chave("criar_quadro")):
            if not novo.strip() or novo.strip() in ids:
                st.error("informe uma identificação nova")
            else:
                q = quadro_vazio(novo.strip(), montante=montante)
                if montante:
                    pai = ss.projeto["quadros"][ids.index(montante)]
                    q["sistema_tensao"] = pai.get("sistema_tensao")
                    numeros = [c.get("numero") or 0 for c in pai.get("circuitos", [])]
                    pai.setdefault("circuitos", []).append(
                        {"numero": max(numeros, default=0) + 1, "descricao": f"Alimentação {novo.strip()}",
                         "polos": 3, "fases": ["A", "B", "C"], "quadro_alimentado": novo.strip(), "cargas": []})
                ss.projeto["quadros"].append(q)
                ss.quadro_ativo = len(ss.projeto["quadros"]) - 1
                reconstruir()
                st.rerun()
    with c3.popover("Remover", width="stretch", disabled=len(ids) == 1):
        st.write(f"Remover o quadro **{ids[i]}** e o circuito que o alimenta?")
        if st.button("Remover", type="primary", key=chave("remover_quadro")):
            alvo = ids[i]
            del ss.projeto["quadros"][i]
            for q in ss.projeto["quadros"]:
                q["circuitos"] = [c for c in q.get("circuitos", []) if c.get("quadro_alimentado") != alvo]
                if q.get("quadro_montante") == alvo:
                    q["quadro_montante"] = None
            ss.quadro_ativo = 0
            reconstruir()
            st.rerun()
    return i


def _quem_alimenta(ident: str) -> tuple[str, Any] | None:
    for q in ss.projeto["quadros"]:
        for c in q.get("circuitos", []):
            if c.get("quadro_alimentado") == ident:
                return q.get("identificacao"), c.get("numero")
    return None


def editar_quadro(i: int) -> None:
    q = ss.projeto["quadros"][i]
    ident_antigo = q.get("identificacao")
    c1, c2 = st.columns([1, 3])
    editar_campo(Quadro, "identificacao", q, f"q{i}", c1)
    if q.get("identificacao") != ident_antigo and ident_antigo:
        _renomear(ident_antigo, q["identificacao"])
    with c2:
        editar_campos(Quadro, CAMPOS_QUADRO, q, f"q{i}", colunas=3)
    ids = [x for x in _ids() if x != q.get("identificacao")]
    c1, c2 = st.columns(2)
    atual = q.get("quadro_montante")
    ops = [None, *ids]
    q["quadro_montante"] = c1.selectbox(
        rotulo("quadro_montante"), ops, index=ops.index(atual) if atual in ops else 0,
        format_func=lambda v: v or "nenhum (quadro de origem)", key=chave(f"q{i}", "montante"),
        help="O circuito do quadro montante que alimenta este se marca na coluna 'Alimenta o quadro'")
    if q["quadro_montante"] is None:
        editar_campo(Quadro, "queda_acumulada_montante_pct", q, f"q{i}", c2)
    else:
        q.pop("queda_acumulada_montante_pct", None)
        c2.caption("A queda a montante de um quadro interno é calculada pelo programa.")

    pend = ss.pendencias_importacao.get(q.get("identificacao"), [])
    if pend:
        with st.expander(f"⚠️ {len(pend)} pendência(s) da importação da planilha — confira cada uma", expanded=True):
            st.caption("O que a planilha não traz ou traz incoerente. Resolva na grade e dispense a lista.")
            for p in pend:
                st.markdown(f"- {p}")
            if st.button("Já resolvi: dispensar a lista", key=chave("dispensar", i)):
                ss.pendencias_importacao.pop(q.get("identificacao"), None)
                st.rerun()

    st.subheader("Alimentador")
    alim = q.setdefault("alimentador", {})
    quem = _quem_alimenta(q.get("identificacao"))
    if quem:
        st.caption(f"É a mesma linha que o circuito {quem[1]} do {quem[0]}: os dados de cabo, instalação e "
                   "proteção valem para os dois.")
    editar_campos(Alimentador, CAMPOS_ALIMENTADOR, alim, f"q{i}.alim", colunas=6)
    alim["linha_subterranea"] = alim.get("metodo_referencia") == "D"
    with st.expander("Detalhes do alimentador (enterrado, paralelo, eletroduto, PE, curto)"):
        extras = [c for c in Alimentador.model_fields if c not in CAMPOS_ALIMENTADOR and c != "linha_subterranea"]
        editar_campos(Alimentador, extras, alim, f"q{i}.alim", colunas=3)

    st.subheader("Circuitos")
    editar_circuitos(i, q)


def _df(linhas: list[dict[str, Any]], colunas: list[str], modelo) -> pd.DataFrame:
    df = pd.DataFrame(linhas, columns=colunas)
    for col in colunas:
        if col in ("_base", "circuito"):
            df[col] = pd.array(pd.to_numeric(df[col], errors="coerce"), dtype="Int64")
            continue
        if col not in modelo.model_fields:
            continue
        tipo, _, opcoes = tipo_campo(modelo, col)
        if tipo == "inteiro" or (tipo == "opcoes" and opcoes and isinstance(opcoes[0], int)):
            df[col] = pd.array(pd.to_numeric(df[col], errors="coerce"), dtype="Int64")
        elif tipo == "numero":
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
        elif tipo == "booleano":
            padrao = modelo.model_fields[col].get_default()
            df[col] = df[col].map(lambda v, p=padrao: bool(p) if v is None or pd.isna(v) else bool(v)).astype(bool)
        elif tipo == "opcoes":
            df[col] = df[col].map(lambda v, c=col: legivel(v, c) if v is not None and not pd.isna(v) else None)
    return df


def _de_volta(df: pd.DataFrame, modelo) -> list[dict[str, Any]]:
    """Rótulos legíveis das colunas de opções → valores do modelo."""
    linhas = df.to_dict("records")
    for linha in linhas:
        for col, v in linha.items():
            if col in modelo.model_fields and isinstance(v, str) and tipo_campo(modelo, col)[0] == "opcoes":
                linha[col] = de_legivel(v, tipo_campo(modelo, col)[2], col)
    return linhas


def _config_colunas(modelo, colunas: list[str], outros_quadros: list[str]) -> dict[str, Any]:
    cc: dict[str, Any] = {"_base": None}
    for col in colunas:
        label = ROTULO_GRADE.get(col, rotulo(col))
        if col == "circuito":
            cc[col] = st.column_config.NumberColumn("Circuito", min_value=1, step=1, required=True)
            continue
        if col == "quadro_alimentado":
            cc[col] = st.column_config.SelectboxColumn(label, options=["", *outros_quadros])
            continue
        if col == "fases":
            cc[col] = st.column_config.TextColumn(label, validate=r"^[ABCabc]{0,3}$")
            continue
        tipo, _, opcoes = tipo_campo(modelo, col)
        ajuda = modelo.model_fields[col].description
        if tipo == "opcoes":
            cc[col] = st.column_config.SelectboxColumn(label, options=[legivel(o, col) for o in opcoes]
                                                       if not isinstance(opcoes[0], int) else opcoes, help=ajuda)
        elif tipo == "booleano":
            cc[col] = st.column_config.CheckboxColumn(label, help=ajuda)
        elif tipo == "inteiro":
            cc[col] = st.column_config.NumberColumn(label, step=1, help=ajuda)
        elif tipo == "numero":
            cc[col] = st.column_config.NumberColumn(label, help=ajuda, format="%g")
        else:
            cc[col] = st.column_config.TextColumn(label, help=ajuda)
    return cc


def editar_circuitos(i: int, q: dict[str, Any]) -> None:
    base_chave = chave("base", i)
    if base_chave not in ss:
        ss[base_chave] = copy.deepcopy(q.get("circuitos", []))
    base = ss[base_chave]
    outros = [x for x in _ids() if x != q.get("identificacao")]

    st.caption("Uma linha por circuito. Para acrescentar, use a última linha da grade; para apagar, selecione a "
               "linha e tecle Delete. Circuito que alimenta outro quadro: escolha o quadro em 'Alimenta o quadro' — "
               "os dados de linha dele vêm do alimentador daquele quadro.")
    df_c = st.data_editor(_df(circuitos_para_linhas(base), ["_base", *COLUNAS_CIRCUITO], Circuito),
                          column_config=_config_colunas(Circuito, COLUNAS_CIRCUITO, outros), num_rows="dynamic",
                          hide_index=True, width="stretch", key=chave("grade_circuitos", i))
    st.markdown("**Cargas**")
    st.caption("Uma linha por carga; a coluna Circuito liga a carga ao circuito. Circuito reserva não precisa de carga.")
    df_k = st.data_editor(_df(cargas_para_linhas(base), COLUNAS_CARGA, Carga),
                          column_config=_config_colunas(Carga, COLUNAS_CARGA, []), num_rows="dynamic",
                          hide_index=True, width="stretch", key=chave("grade_cargas", i))
    cargas, avisos = linhas_para_cargas(_de_volta(df_k, Carga))
    q["circuitos"] = linhas_para_circuitos(_de_volta(df_c, Circuito), base, cargas)
    numeros = {c.get("numero") for c in q["circuitos"]}
    for n in sorted(set(cargas) - numeros):
        avisos.append(f"cargas do circuito {n}, que não existe na grade de circuitos")
    for a in avisos:
        st.warning(a)

    with st.expander("Detalhes de um circuito (enterrado, paralelo, eletroduto, PE, curto, carga em V)"):
        if not q["circuitos"]:
            st.caption("Nenhum circuito.")
            return
        rotulos = {j: f"{c.get('numero')} — {c.get('descricao') or ''}" for j, c in enumerate(q["circuitos"])}
        j = st.selectbox("Circuito", list(rotulos), format_func=rotulos.get, key=f"det_{i}")
        c = copy.deepcopy(q["circuitos"][j])
        with st.form(f"form_det_{i}_{j}_{ss.versao}"):
            cols = st.columns(3)
            for n, campo in enumerate(CAMPOS_AVANCADOS):
                editar_campo(Circuito, campo, c, f"det{i}.{j}", cols[n % 3])
            if st.form_submit_button("Aplicar"):
                q["circuitos"][j] = c
                reconstruir()
                st.rerun()


# ====================================================================== aba Resultados

def mostrar_mensagens(rotulo_linha: str, mensagens) -> None:
    for m in mensagens:
        if m.nivel == Nivel.INFO:
            continue
        texto = f"**{rotulo_linha}** — {m.texto}" + (f" *({m.item_norma})*" if m.item_norma else "")
        if m.sugestao:
            texto += f"  \n→ **sugestão:** {m.sugestao}"
        (st.error if m.nivel == Nivel.ERRO else st.warning)(texto)


def aba_resultados(projeto: Projeto, res) -> None:
    st.markdown(f"### {ICONE.get(res.status, '')} {projeto.nome}: :{COR.get(res.status, 'gray')}[{res.status}]")
    ident = st.radio("Quadro", res.ordem[::-1], horizontal=True, key="res_quadro")
    rq = res.quadros[ident]
    a = rq.alimentador
    m = st.columns(5)
    m[0].metric("Demanda", f"{num(rq.demanda.valor / 1000, 1)} kVA")
    m[1].metric("I_b do alimentador", f"{num(rq.corrente_alimentador_a, 1)} A")
    m[2].metric("Disjuntor geral", f"{num(a.protecao.valor, 0)} A" if a and a.protecao and a.protecao.valor else "—")
    m[3].metric("Queda no barramento", f"{num(rq.queda_no_barramento_pct, 2)} %")
    m[4].metric("Desequilíbrio entre fases", f"{num(rq.balanceamento.valor, 1)} %"
                if rq.balanceamento.valor is not None else "—")
    partes = [f"**Alimentador:** {a.descricao_cabos if a and a.secao_fase else 'sem seção adotada'}"
              f" ({nome_criterio(a.dominante) if a else '—'})"]
    if rq.barramento is not None and rq.barramento.valor is not None:
        mb = rq.barramento.memoria
        partes.append(f"**Barramento:** {mb['dimensao_mm']} mm por fase ({mb['configuracao'].replace('_', ' ')}), "
                      f"{num(mb['capacidade_a'], 0)} A de catálogo")
    st.markdown(" · ".join(partes))

    tabela = pd.DataFrame(linhas_resultado(projeto, res, ident))
    if not tabela.empty:
        for col in ("I_b (A)", "I_n (A)"):
            tabela[col] = tabela[col].map(lambda v: num(v, 1) if v is not None and not pd.isna(v) else "—")
        for col in ("ΔV trecho (%)", "ΔV acumulada (%)"):
            tabela[col] = tabela[col].map(lambda v: num(v, 2) if v is not None and not pd.isna(v) else "—")
        tabela["Situação"] = tabela["Situação"].map(lambda s: f"{ICONE.get(s, '')} {s}")
        st.dataframe(tabela, hide_index=True, width="stretch")

    st.markdown("#### Erros e avisos")
    linhas = [("Alimentador", a)] + [(f"Circuito {n}", r) for n, r in sorted(rq.circuitos.items())]
    algum = False
    for rot, r in linhas:
        if r is not None and any(x.nivel != Nivel.INFO for x in r.mensagens):
            algum = True
            mostrar_mensagens(rot, r.mensagens)
    if any(x.nivel != Nivel.INFO for x in rq.mensagens_quadro):
        algum = True
        mostrar_mensagens("Quadro", rq.mensagens_quadro)
    if not algum:
        st.success("Nenhum erro ou aviso neste quadro.")

    st.markdown("#### Memória de cálculo")
    opcoes = {rot: r for rot, r in linhas if r is not None}
    escolha = st.selectbox("Linha", list(opcoes), key="mem_linha")
    for b in memoria_linha(opcoes[escolha]):
        with st.expander(f"{ICONE.get(b.veredito, '')} {b.titulo} — {b.veredito}"):
            st.caption(" · ".join(x for x in (b.item_norma, b.tabela) if x))
            if b.formula:
                st.code(b.formula, language=None)
            for v in b.valores:
                st.markdown(f"- {v}")
            st.markdown(f"**Resultado:** {b.resultado}")
            for msg in b.mensagens:
                st.caption(msg)

    st.markdown("#### Unifilar")
    from quadros.relatorio.unifilar import unifilar_svg
    svg = base64.b64encode(unifilar_svg(projeto, res, ident).encode("utf-8")).decode("ascii")
    st.html(f'<div style="overflow-x:auto;background:#fff;border-radius:6px;padding:8px">'
            f'<img src="data:image/svg+xml;base64,{svg}" style="max-width:none"></div>')


# ====================================================================== aba Saídas

def aba_saidas(projeto: Projeto, res, texto: str) -> None:
    from quadros.relatorio.materiais import lista_materiais
    mat = lista_materiais(projeto, res, carregar("eletrodutos"), carregar("materiais"))
    impressao = hashlib.sha1(texto.encode("utf-8")).hexdigest()
    st.write("O Excel, o modelo QLF e o PDF são gerados a partir do projeto como está agora. As duas planilhas "
             "trazem a aba **MEMÓRIA DE CÁLCULO**: tabelas, equações com a referência da norma e o cálculo refeito "
             "em fórmulas do Excel ao lado do valor do programa, para auditoria.")
    if res.status == "ERRO":
        st.warning("Há ERRO normativo: o PDF sai marcado PRELIMINAR.")
    if st.button("Gerar Excel, modelo QLF e PDF", type="primary"):
        from quadros.io.exportar_excel import exportar_excel
        from quadros.io.exportar_qlf import ErroExportacao, exportar_qlf
        from quadros.relatorio.pdf import exportar_pdf
        with st.spinner("Gerando…"), tempfile.TemporaryDirectory() as pasta:
            xlsx = exportar_excel(projeto, res, mat, Path(pasta) / "quadro_de_cargas.xlsx")
            pdf = exportar_pdf(projeto, res, mat, Path(pasta) / "memoria_de_calculo.pdf")
            ss.saidas = {"impressao": impressao, "xlsx": Path(xlsx).read_bytes(), "pdf": Path(pdf).read_bytes(),
                         "qlf": None, "qlf_avisos": [], "qlf_erro": None}
            try:
                exp = exportar_qlf(projeto, res, Path(pasta) / "quadro_de_cargas_QLF.xlsx")
                ss.saidas.update(qlf=Path(exp.caminho).read_bytes(), qlf_avisos=exp.avisos)
            except ErroExportacao as e:
                ss.saidas["qlf_erro"] = str(e)
    saidas = ss.get("saidas")
    if saidas and saidas["impressao"] == impressao:
        xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        c1, c2, c3 = st.columns(3)
        c1.download_button("Baixar quadro de cargas (.xlsx)", saidas["xlsx"], file_name="quadro_de_cargas.xlsx",
                           mime=xlsx_mime, width="stretch")
        if saidas.get("qlf"):
            c2.download_button("Baixar no modelo QLF (.xlsx)", saidas["qlf"], file_name="quadro_de_cargas_QLF.xlsx",
                               mime=xlsx_mime, width="stretch")
        elif saidas.get("qlf_erro"):
            c2.error(f"Modelo QLF não gerado: {saidas['qlf_erro']}")
        c3.download_button("Baixar memória de cálculo (.pdf)", saidas["pdf"], file_name="memoria_de_calculo.pdf",
                           mime="application/pdf", width="stretch")
        if saidas.get("qlf_avisos"):
            with st.expander(f"Avisos do modelo QLF ({len(saidas['qlf_avisos'])})"):
                for a in saidas["qlf_avisos"]:
                    st.caption(a)
    elif saidas:
        st.caption("O projeto mudou desde a última geração: gere de novo.")

    from quadros.relatorio.unifilar import unifilar_svg
    cols = st.columns(max(1, len(res.ordem)))
    for col, ident in zip(cols, res.ordem):
        col.download_button(f"Unifilar {ident} (.svg)", unifilar_svg(projeto, res, ident),
                            file_name=f"unifilar_{ident}.svg", mime="image/svg+xml", width="stretch")

    st.markdown("#### Lista de materiais")
    if mat.cabos:
        st.markdown("**Cabos**")
        st.dataframe(pd.DataFrame(mat.cabos), hide_index=True, width="stretch")
    if mat.disjuntores:
        st.markdown("**Dispositivos de proteção**")
        st.dataframe(pd.DataFrame(mat.disjuntores), hide_index=True, width="stretch")
    if mat.eletrodutos:
        st.markdown("**Eletrodutos**")
        st.dataframe(pd.DataFrame(mat.eletrodutos), hide_index=True, width="stretch")
    st.caption(f"Cobre: {num(mat.peso_cobre_kg, 1)} kg")
    for o in mat.observacoes:
        st.caption(o)


# ====================================================================== abas de planilha

def _salvar_temporario(arquivo) -> Path:
    pasta = Path(tempfile.mkdtemp(prefix="quadros_"))
    caminho = pasta / Path(arquivo.name).name
    caminho.write_bytes(arquivo.getvalue())
    return caminho


def escolher_planilha(prefixo: str) -> Path | None:
    """Upload ou caminho colado do Explorer (com ou sem aspas)."""
    if NO_NAVEGADOR:           # no navegador não há disco do computador: só upload
        arq = st.file_uploader("Planilha (.xlsx)", type=["xlsx", "xlsm"], key=f"{prefixo}_upload")
        return _salvar_temporario(arq) if arq is not None else None
    c1, c2 = st.columns(2)
    arq = c1.file_uploader("Planilha (.xlsx)", type=["xlsx", "xlsm"], key=f"{prefixo}_upload")
    texto = c2.text_input("ou caminho do arquivo neste computador", key=f"{prefixo}_caminho",
                          placeholder=r"C:\...\QUADRO DE CARGA.xlsx").strip().strip('"')
    if arq is not None:
        return _salvar_temporario(arq)
    if texto:
        caminho = Path(texto)
        if caminho.is_file() and caminho.suffix.lower() in (".xlsx", ".xlsm"):
            return caminho
        c2.error("arquivo .xlsx não encontrado nesse caminho")
    return None


def aba_importar() -> None:
    from quadros.io.importar_qlf import abas_qlf, importar_planilha_quadro, modelo_da_planilha, projeto_gravado
    from quadros.io.importar_quadro import BLOQUEANTE
    st.write("Lê a aba **QUADRO DE CARGA** (layout da rev12) ou uma aba **QUADROS DE CARGAS** do modelo QLF; o "
             "modelo é reconhecido pelo cabeçalho. O que a planilha não traz fica em branco no editor e aparece na "
             "lista do que corrigir: nada é presumido além das premissas listadas abaixo.")
    caminho = escolher_planilha("importar")
    ident = st.text_input("Identificação do quadro (opcional)", key="ident_importar")
    if caminho is None:
        return
    try:
        salvo = projeto_gravado(caminho)
        modelo = modelo_da_planilha(caminho)
    except Exception as e:     # arquivo que não abre como planilha: mostra e segue
        st.error(f"Não foi possível ler a planilha: {e}")
        return
    if salvo is not None:
        st.info("Este arquivo foi exportado pelo programa e guarda o projeto completo. Abrir o projeto gravado "
                "recupera tudo como foi exportado; importar uma aba lê o que foi editado nela.")
        if st.button("Abrir o projeto completo gravado neste arquivo", type="primary"):
            substituir_projeto(salvo)
            st.toast("Projeto gravado no arquivo aberto.")
            st.rerun()
    aba = None
    if modelo == "qlf":
        abas = abas_qlf(caminho)
        aba = st.selectbox("Aba do modelo QLF", abas, key="aba_qlf") if len(abas) > 1 else abas[0]
        st.caption(f"Modelo QLF — aba **{aba}**")
    try:
        imp = importar_planilha_quadro(caminho, aba=aba, identificacao=ident.strip() or None)
    except Exception as e:     # planilha fora do layout: mostra e segue
        st.error(f"Não foi possível ler a planilha: {e}")
        return
    st.markdown(f"**{imp.identificacao}** — {len([c for c in imp.circuitos if not c.vazia])} circuito(s), "
                f"sistema {imp.sistema.value if imp.sistema else 'não informado'}")
    if imp.pendencias:
        st.dataframe(pd.DataFrame([{"Nível": p.nivel, "Onde": p.onde, "Célula": p.celula or "", "Texto": p.texto}
                                   for p in imp.pendencias]), hide_index=True, width="stretch")
    quadro = quadro_da_importacao(imp)
    pend = {quadro["identificacao"]: [f"{p.onde}: {p.texto}" for p in imp.pendencias
                                      if p.nivel == BLOQUEANTE and p.onde != "projeto"]}
    c1, c2 = st.columns(2)
    if c1.button("Abrir como projeto novo", type="primary" if salvo is None else "secondary", width="stretch"):
        dados = projeto_vazio()
        dados.update(imp.projeto)
        dados["quadros"] = [quadro]
        substituir_projeto(dados, pendencias=pend)
        st.toast("Planilha importada: complete o que falta na aba Quadros.")
        st.rerun()
    if c2.button("Acrescentar ao projeto atual", width="stretch"):
        if quadro["identificacao"] in _ids():
            st.error(f"Já existe o quadro {quadro['identificacao']}: informe outra identificação.")
        else:
            ss.projeto["quadros"].append(quadro)
            ss.pendencias_importacao.update(pend)
            ss.quadro_ativo = len(ss.projeto["quadros"]) - 1
            reconstruir()
            st.rerun()


def aba_validar() -> None:
    from quadros.io.importar_quadro import ErroImportacao
    from quadros.io.validar_planilha import SITUACOES, validar_planilha
    from quadros.relatorio.validacao import relatorio_validacao
    st.write("Calcula o quadro da planilha com o programa e compara número a número, explicando cada divergência "
             "pelos itens da seção 8 do roteiro.")
    caminho = escolher_planilha("validar")
    c1, c2 = st.columns(2)
    origem = c1.selectbox(rotulo("origem_instalacao"), [None, "A", "B", "C", "D"],
                          format_func=lambda v: legivel(v, "origem_instalacao"),
                          key="origem_validar", help="A planilha não informa; sem ela nada é dimensionado")
    resol = c2.file_uploader("Resoluções (.json, opcional)", type=["json"], key="resolucoes_validar",
                             help="Mesmo formato de validacao/rev12_resolucoes.json")
    if caminho is None or not st.button("Validar", type="primary"):
        if "validacao" in ss and caminho is not None:
            _mostrar_validacao(ss.validacao, SITUACOES)
        return
    resolucoes = json.loads(resol.getvalue().decode("utf-8")) if resol else {}
    if origem:
        resolucoes.setdefault("projeto", {})["origem_instalacao"] = origem
    try:
        val = validar_planilha(caminho, resolucoes, tab=tabelas())
    except ErroImportacao as e:
        st.error(str(e))
        return
    ss.validacao = {"contagem": val.contagem(), "md": relatorio_validacao(val), "observacoes": val.observacoes,
                    "linhas": [{"Onde": c.onde, "Grandeza": c.grandeza, "Célula": c.celula or "",
                                "Planilha": "" if c.planilha is None else str(c.planilha),
                                "Programa": "" if c.programa is None else (
                                    num(c.programa, 2) if isinstance(c.programa, float) else str(c.programa)),
                                "Situação": c.situacao, "Explicação": c.explicacao} for c in val.comparacoes]}
    _mostrar_validacao(ss.validacao, SITUACOES)


def _mostrar_validacao(v: dict[str, Any], situacoes) -> None:
    cols = st.columns(len(situacoes))
    for col, s in zip(cols, situacoes):
        col.metric(s, v["contagem"][s])
    for o in v["observacoes"]:
        st.info(o)
    filtro = st.multiselect("Mostrar", list(situacoes), default=[s for s in situacoes if s != "igual"],
                            key="filtro_validacao")
    df = pd.DataFrame(v["linhas"])
    st.dataframe(df[df["Situação"].isin(filtro)], hide_index=True, width="stretch")
    st.download_button("Baixar relatório (.md)", v["md"], file_name="VALIDACAO.md", mime="text/markdown")
    with st.expander("Relatório completo"):
        st.markdown(v["md"])


# ====================================================================== página

def principal() -> None:
    st.set_page_config(page_title="Quadros NBR 5410", page_icon="⚡", layout="wide")
    iniciar()
    barra_lateral()
    st.title("Quadros elétricos — NBR 5410")

    abas = st.tabs(["Quadros", "Resultados", "Saídas", "Importar planilha", "Validar planilha"])
    with abas[0]:
        topo = st.container()          # preenchido depois da edição, com a lista do que corrigir
        i = gerenciar_quadros()
        editar_quadro(i)

    projeto, erros = validar_projeto(ss.projeto)
    autosalvar()
    texto = projeto.model_dump_json() if projeto else ""
    with topo:
        if erros:
            with st.expander(f"⛔ {len(erros)} item(ns) a corrigir antes do cálculo", expanded=True):
                for e in erros:
                    st.markdown(f"- {e}")
        else:
            st.success("Entrada completa: o cálculo está na aba Resultados.")
    with abas[1]:
        if projeto is None:
            st.info("Complete o projeto na aba Quadros e na barra lateral: a lista do que falta está no topo da aba "
                    "Quadros.")
        else:
            projeto, res = calcular(texto)
            aba_resultados(projeto, res)
    with abas[2]:
        if projeto is None:
            st.info("As saídas ficam disponíveis quando o projeto estiver completo.")
        else:
            projeto, res = calcular(texto)
            aba_saidas(projeto, res, texto)
    with abas[3]:
        aba_importar()
    with abas[4]:
        aba_validar()


principal()
