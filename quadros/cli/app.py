"""Linha de comando (roteiro, Fase 9).

    python -m quadros importar  PLANILHA.xlsx  [-a aba] [-c complemento.json] [-s projeto.json] [--gravado]
    python -m quadros calcular  projeto.json   [-s pasta_de_saida] [--sem-qlf]
    python -m quadros validar   PLANILHA.xlsx  [-r resolucoes.json] [-s VALIDACAO.md]
    python -m quadros tabelas
    python -m quadros interface        (interface gráfica no navegador)

Códigos de saída: 0 = sem ERRO; 1 = há ERRO normativo (relatório preliminar); 2 = falta dado de entrada.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from pydantic import ValidationError

from quadros.io.importar_qlf import abas_qlf, importar_planilha_quadro, modelo_da_planilha, projeto_gravado
from quadros.io.importar_quadro import ErroImportacao, relatorio_importacao
from quadros.io.tabelas import carregar, gravar_json, ler_json, listar_tabelas, tabelas_calculo
from quadros.modelos import Projeto
from quadros.nucleo.projeto import calcular_projeto
from quadros.relatorio.comum import nome_criterio, num

app = typer.Typer(help="Quadros NBR 5410 — circuitos, alimentadores e quadros interligados.",
                  no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)

SEM_ERRO, COM_ERRO, FALTA_DADO = 0, 1, 2


def _ler_json(caminho: Path) -> dict:
    try:
        return ler_json(caminho)
    except json.JSONDecodeError as e:
        typer.echo(f"{caminho.name}: JSON inválido (linha {e.lineno}, coluna {e.colno}): {e.msg}", err=True)
        raise typer.Exit(FALTA_DADO) from e


def _mensagens_de_erro(e: ValidationError) -> str:
    return "\n".join(f"  - {'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in e.errors())


@app.command()
def importar(
        planilha: Path = typer.Argument(..., exists=True, dir_okay=False,
                                        help="Planilha QUADRO DE CARGA (rev12) ou QUADROS DE CARGAS (modelo QLF)"),
        complemento: Optional[Path] = typer.Option(None, "--completar", "-c", exists=True, dir_okay=False,
                                                   help="JSON com os dados que a planilha não traz"),
        saida: Path = typer.Option(Path("projeto.json"), "--saida", "-s", help="Projeto JSON gerado"),
        quadro: Optional[str] = typer.Option(None, "--quadro", "-q", help="Identificação do quadro (ex.: QD-01)"),
        aba: Optional[str] = typer.Option(None, "--aba", "-a", help="Aba do modelo QLF (padrão: a primeira)"),
        gravado: bool = typer.Option(False, "--gravado",
                                     help="Arquivo exportado pelo programa: grava o projeto completo guardado nele, "
                                          "sem ler as abas (edições feitas na planilha ficam de fora)")):
    """Importa a planilha para um projeto JSON. Nada é presumido: o que falta vai para um complemento."""
    salvo = projeto_gravado(planilha)
    if gravado:
        if salvo is None:
            typer.echo(f"{planilha.name}: não tem projeto gravado (só arquivos exportados pelo programa têm)", err=True)
            raise typer.Exit(FALTA_DADO)
        projeto = Projeto.model_validate(salvo)
        saida.write_text(projeto.model_dump_json(indent=2), encoding="utf-8")
        typer.echo(f"Projeto gravado no arquivo ({len(projeto.quadros)} quadro(s)) salvo em {saida}")
        return
    modelo = modelo_da_planilha(planilha)
    if modelo == "qlf":
        abas = abas_qlf(planilha)
        typer.echo(f"Modelo QLF — abas: {', '.join(abas)}; lendo '{aba or abas[0]}'")
    try:
        imp = importar_planilha_quadro(planilha, aba=aba, identificacao=quadro)
    except ErroImportacao as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(FALTA_DADO) from e
    typer.echo(relatorio_importacao(imp))
    if salvo is not None:
        typer.echo("\nEste arquivo foi exportado pelo programa e guarda o projeto completo: use --gravado para "
                   "reabri-lo como foi exportado.")
    comp = _ler_json(complemento) if complemento else None
    try:
        projeto = imp.montar_projeto(comp)
    except ErroImportacao as e:
        modelo = saida.with_name(f"{saida.stem}_completar.json")
        esqueleto = imp.modelo_completar()
        if comp:   # preserva o que o usuário já preencheu
            for bloco, dados in comp.items():
                if isinstance(dados, dict) and isinstance(esqueleto.get(bloco), dict):
                    for chave, valor in dados.items():
                        if isinstance(valor, dict) and isinstance(esqueleto[bloco].get(chave), dict):
                            esqueleto[bloco][chave].update({k: v for k, v in valor.items() if v is not None})
                        elif valor is not None:
                            esqueleto[bloco][chave] = valor
        gravar_json(modelo, esqueleto)
        typer.echo(f"\n{e}\n\nPreencha {modelo} e rode de novo com --completar {modelo}", err=True)
        raise typer.Exit(FALTA_DADO) from e
    except ValidationError as e:
        typer.echo(f"\nDados incoerentes depois do complemento:\n{_mensagens_de_erro(e)}", err=True)
        raise typer.Exit(FALTA_DADO) from e
    saida.write_text(projeto.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(f"\nProjeto gravado em {saida}")


@app.command()
def calcular(
        projeto: Path = typer.Argument(..., exists=True, dir_okay=False, help="Projeto JSON"),
        saida: Path = typer.Option(Path("saidas"), "--saida", "-s", help="Pasta das saídas"),
        excel: bool = typer.Option(True, help="Quadro de cargas em Excel, com a aba MEMÓRIA DE CÁLCULO"),
        qlf: bool = typer.Option(True, help="Quadro de cargas no modelo QLF (planilha com fórmulas + auditoria)"),
        pdf: bool = typer.Option(True, help="Memória de cálculo em PDF"),
        unifilar: bool = typer.Option(True, help="Diagrama unifilar (SVG) de cada quadro")):
    """Calcula o projeto e gera as saídas (Excel, PDF, unifilar, lista de materiais)."""
    try:
        proj = Projeto.model_validate_json(projeto.read_text(encoding="utf-8"))
    except ValidationError as e:
        typer.echo(f"{projeto.name}: entrada inválida\n{_mensagens_de_erro(e)}", err=True)
        raise typer.Exit(FALTA_DADO) from e
    res = calcular_projeto(proj, tabelas_calculo())
    from quadros.relatorio.materiais import lista_materiais
    mat = lista_materiais(proj, res, carregar("eletrodutos"), carregar("materiais"))
    saida.mkdir(parents=True, exist_ok=True)
    gerados = []
    if excel:
        from quadros.io.exportar_excel import exportar_excel
        exportar_excel(proj, res, mat, saida / "quadro_de_cargas.xlsx")
        gerados.append("quadro_de_cargas.xlsx")
    if qlf:
        from quadros.io.exportar_qlf import ErroExportacao, exportar_qlf
        try:
            exp = exportar_qlf(proj, res, saida / "quadro_de_cargas_QLF.xlsx")
            gerados.append("quadro_de_cargas_QLF.xlsx")
            for a in exp.avisos:
                typer.echo(f"modelo QLF: {a}")
        except ErroExportacao as e:
            typer.echo(f"modelo QLF não gerado: {e}", err=True)
    if pdf:
        from quadros.relatorio.pdf import exportar_pdf
        exportar_pdf(proj, res, mat, saida / "memoria_de_calculo.pdf")
        gerados.append("memoria_de_calculo.pdf")
    if unifilar:
        from quadros.relatorio.unifilar import unifilar_svg
        for ident in res.ordem:
            (saida / f"unifilar_{ident}.svg").write_text(unifilar_svg(proj, res, ident), encoding="utf-8")
            gerados.append(f"unifilar_{ident}.svg")
    typer.echo(resumo_calculo(proj, res))
    typer.echo(f"\nSaídas em {saida}: {', '.join(gerados) or 'nenhuma'}")
    if res.status == "ERRO":
        typer.echo("Há ERRO normativo: o relatório sai marcado PRELIMINAR. Corrija os itens acima.", err=True)
        raise typer.Exit(COM_ERRO)


def resumo_calculo(proj: Projeto, res) -> str:
    linhas = [f"Projeto {proj.nome} — {res.status}"]
    for ident in res.ordem:
        rq = res.quadros[ident]
        a = rq.alimentador
        cabo = a.descricao_cabos if a else "—"
        i_n = num(a.protecao.valor, 0) if a and a.protecao and a.protecao.valor else "—"
        linhas.append(f"\n{ident}: {rq.status} — demanda {num(rq.demanda.valor / 1000, 1)} kVA, "
                      f"I_b {num(rq.corrente_alimentador_a, 1)} A, alimentador {cabo}, disjuntor {i_n} A, "
                      f"queda no barramento {num(rq.queda_no_barramento_pct, 2)}%")
        if a and a.dominante:
            linhas.append(f"  alimentador: seção pela {nome_criterio(a.dominante).lower()}")
        for rotulo, r in [("alimentador", a), *((f"circuito {n}", r) for n, r in sorted(rq.circuitos.items()))]:
            if r is None:
                continue
            for m in r.mensagens:
                if m.nivel.value == "ERRO":
                    sug = f"\n      sugestão: {m.sugestao}" if m.sugestao else ""
                    linhas.append(f"  ERRO {rotulo}: {m.texto}{sug}")
        for m in rq.mensagens:
            if m.nivel.value == "ERRO":
                linhas.append(f"  ERRO quadro: {m.texto}" + (f"\n      sugestão: {m.sugestao}" if m.sugestao else ""))
    return "\n".join(linhas)


@app.command()
def validar(
        planilha: Path = typer.Argument(..., exists=True, dir_okay=False, help="Planilha no layout QUADRO DE CARGA"),
        resolucoes: Optional[Path] = typer.Option(None, "--resolucoes", "-r", exists=True, dir_okay=False,
                                                  help="JSON com origem da instalação e resoluções de incoerências"),
        saida: Path = typer.Option(Path("VALIDACAO.md"), "--saida", "-s", help="Relatório Markdown")):
    """Compara número a número o cálculo da planilha com o do programa, explicando cada divergência."""
    from quadros.io.validar_planilha import validar_planilha
    from quadros.relatorio.validacao import relatorio_validacao
    try:
        val = validar_planilha(planilha, _ler_json(resolucoes) if resolucoes else None)
    except ErroImportacao as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(FALTA_DADO) from e
    saida.write_text(relatorio_validacao(val), encoding="utf-8")
    cont = val.contagem()
    typer.echo(" ; ".join(f"{k}: {v}" for k, v in cont.items()))
    for o in val.observacoes:
        typer.echo(f"observação: {o}")
    typer.echo(f"Relatório em {saida}")


@app.command()
def tabelas():
    """Lista as tabelas de dados, com o item da norma e a natureza (normativa, catálogo, critério)."""
    for nome in listar_tabelas():
        t = carregar(nome)
        typer.echo(f"{nome:48} {t.get('natureza', ''):12} {t.get('item_norma') or t.get('tabela', '')}")


@app.command()
def interface(porta: int = typer.Option(8501, "--porta", "-p", help="Porta local do servidor")):
    """Abre a interface gráfica no navegador. Só este computador acessa (localhost)."""
    import subprocess
    import sys
    script = Path(__file__).resolve().parents[1] / "interface" / "app.py"
    comando = [sys.executable, "-m", "streamlit", "run", str(script), "--server.address", "localhost",
               "--server.port", str(porta), "--browser.gatherUsageStats", "false"]
    typer.echo(f"Interface em http://localhost:{porta}  (Ctrl+C encerra)")
    raise typer.Exit(subprocess.call(comando))


def main() -> None:   # pragma: no cover - ponto de entrada do executável
    app()


__all__ = ["app", "interface", "main", "resumo_calculo"]
