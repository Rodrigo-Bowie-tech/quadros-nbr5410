"""Relatório da validação contra a planilha (Markdown), roteiro Fase 9."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from quadros.io.importar_quadro import AVISO, PREMISSA
from quadros.io.validar_planilha import (DIVERGE, ERRO_PLANILHA, IGUAL, NAO_COMPARAVEL, SITUACOES, SO_PROGRAMA,
                                         Validacao)
from quadros.relatorio.comum import nome_criterio, num, secao

ITENS_SECAO_8 = {
    "8.1": "fatores de correção não entram na escolha da seção",
    "8.2": "referências deslizantes nas tabelas de correção",
    "8.3": "neutro e terra travados no circuito 1",
    "8.4": "tensão fixa no cálculo de corrente",
    "8.5": "base de corrente inconsistente entre linhas",
    "8.6": "fator de potência binário",
    "8.7": "queda de tensão sem reatância e sem correção de temperatura",
    "8.8": "verificações ausentes",
    "8.9": "defeitos menores",
}
OUTRAS_CAUSAS = {
    "falta": "consequência de dado que falta na planilha",
    "entrada": "dado de entrada incoerente, resolvido explicitamente",
    "planilha": "outros defeitos da planilha",
    "modelo": "diferença de modelo do programa",
}
MARCA = {IGUAL: "✔ igual", DIVERGE: "≠ diverge", ERRO_PLANILHA: "✖ erro na planilha", SO_PROGRAMA: "+ só no programa",
         NAO_COMPARAVEL: "— não comparável"}


def _valor(v: Any, unidade: str) -> str:
    if v is None or v == "":
        return "vazio"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        casas = 0 if abs(v) >= 1000 or float(v).is_integer() else 3 if abs(v) < 10 else 2
        return f"{num(v, casas)}{' ' + unidade if unidade else ''}"
    return f"`{v}`" if str(v).startswith("#") else str(v)


def _celula(texto: str) -> str:
    return texto.replace("|", "\\|").replace("\n", " ")


def relatorio_validacao(val: Validacao) -> str:
    imp = val.importacao
    cont = val.contagem()
    linhas = [f"# Validação número a número — {Path(imp.arquivo).name}", "",
              "Roteiro, Fase 9: o quadro da planilha calculado pelo programa, com cada divergência explicada pelo "
              "item da seção 8 do roteiro.", "",
              "## Resumo", "",
              "| Situação | Quantidade |", "|---|---:|"]
    linhas += [f"| {MARCA[s]} | {cont[s]} |" for s in SITUACOES]
    linhas += ["", "- **igual**: mesmo número, dentro do arredondamento da planilha.",
               "- **diverge**: os dois calcularam e o número é outro; a explicação diz por quê.",
               "- **erro na planilha**: a célula tem erro (#N/D, #NOME?, #VALOR!) ou texto no lugar do número.",
               "- **só no programa**: a planilha não calcula essa grandeza.",
               "- **não comparável**: falta à planilha o dado de entrada; o programa não presume.", ""]

    # resoluções e premissas
    linhas += ["## Dados que a planilha não traz", "",
               "Resoluções explícitas usadas nesta validação (arquivo de resoluções):", ""]
    resol = val.resolucoes
    proj = resol.get("projeto", {})
    if proj.get("origem_instalacao"):
        linhas.append(f"- Origem da instalação: **{proj['origem_instalacao']}**. {proj.get('_origem_instalacao', '')}")
    for n, dados in resol.get("circuitos", {}).items():
        for campo, valor in dados.items():
            if not campo.startswith("_"):
                linhas.append(f"- Circuito {n}: `{campo}` = **{valor}**. {dados.get('_' + campo, '')}")
    for campo, valor in resol.get("alimentador", {}).items():
        if not campo.startswith("_"):
            linhas.append(f"- Alimentador: `{campo}` = **{valor}**.")
    faltam = [(n, l.faltando) for n, l in val.linhas.items() if l.faltando]
    if faltam:
        linhas += ["", "Circuitos que ficam sem dimensionamento por falta de dado na planilha (o programa não "
                       "presume):", ""]
        linhas += [f"- Circuito {n}: falta {', '.join(f)}" for n, f in faltam]
    prem = [p for p in imp.pendencias if p.nivel in (PREMISSA, AVISO)]
    if prem:
        linhas += ["", "Premissas e avisos da importação:", ""]
        linhas += [f"- {p.onde}{f' ({p.celula})' if p.celula else ''}: {p.texto}" for p in prem]
    linhas += [f"- {o}" for o in val.observacoes]
    linhas.append("")

    # comparações por bloco
    linhas += ["## Comparação", ""]
    por_onde: dict[str, list] = defaultdict(list)
    for c in val.comparacoes:
        por_onde[c.onde].append(c)
    for onde, comps in por_onde.items():
        linhas += [f"### {onde}", "", "| Grandeza | Célula | Planilha | Programa | Situação | Explicação |",
                   "|---|---|---:|---:|---|---|"]
        for c in comps:
            linhas.append(f"| {c.grandeza} | {c.celula or ''} | {_valor(c.planilha, c.unidade)} | "
                          f"{_valor(c.programa, c.unidade)} | {MARCA[c.situacao]} | {_celula(c.explicacao)} |")
        linhas.append("")

    # por item da seção 8
    por_item: dict[str, list] = defaultdict(list)
    for c in val.comparacoes:
        if c.situacao in (DIVERGE, ERRO_PLANILHA):
            for it in c.itens:
                por_item[it].append(c)
    linhas += ["## Divergências por item da seção 8", ""]
    for it in sorted(ITENS_SECAO_8):
        comps = por_item.get(it, [])
        celulas = ", ".join(sorted({c.celula for c in comps if c.celula}, key=lambda s: (len(s), s)))
        linhas.append(f"- **{it} — {ITENS_SECAO_8[it]}**: "
                      + (f"{len(comps)} valor(es): {celulas}" if comps else "sem efeito visível neste quadro"))
    linhas += ["", "Fora da seção 8:", ""]
    for tag, titulo in OUTRAS_CAUSAS.items():
        comps = por_item.get(tag, [])
        if comps:
            linhas.append(f"- **{titulo}**: " + ", ".join(f"{c.celula} ({c.grandeza[0].lower() + c.grandeza[1:]})"
                                                          for c in comps if c.celula))
    sem_item = [c for c in val.comparacoes if c.situacao in (DIVERGE, ERRO_PLANILHA) and not c.itens]
    if sem_item:
        linhas.append("- **Sem causa classificada**: " + ", ".join(c.celula for c in sem_item if c.celula))
    linhas.append("")

    # mensagens do programa nas linhas dimensionadas
    linhas += ["## O que o programa diz das linhas que conseguiu dimensionar", ""]
    blocos = ([("Alimentador", val.alimentador)] if val.alimentador else []) + [
        (f"Circuito {n}", l.resultado) for n, l in val.linhas.items() if l.resultado]
    for titulo, r in blocos:
        exig = ", ".join(f"{nome_criterio(k)} {secao(v)} mm²" if v else f"{nome_criterio(k)}: nenhuma"
                         for k, v in r.exigencias.items())
        linhas += [f"**{titulo}** — I_b = {num(r.corrente_projeto_a, 1)} A; "
                   f"I_n = {num(r.protecao.valor, 0) if r.protecao and r.protecao.valor else '—'} A; "
                   f"seção adotada: {secao(r.secao_fase) + ' mm²' if r.secao_fase else 'nenhuma'}; "
                   f"exigências: {exig or '—'}", ""]
        linhas += [f"- {m.nivel.value}: {m.texto}" + (f" → *{m.sugestao}*" if m.sugestao else "")
                   for m in r.mensagens if m.nivel.value != "INFO"]
        linhas.append("")
    return "\n".join(linhas)


__all__ = ["relatorio_validacao"]
