"""Memória de cálculo em PDF (roteiro 10.2), com reportlab.

Havendo qualquer ERRO, o documento sai marcado como PRELIMINAR em todas as páginas (roteiro 9: ERRO impede a
emissão do relatório final).
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from quadros.modelos import Projeto
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.nucleo.resultado import Nivel
from quadros.relatorio.comum import ERRO, linhas_do_projeto, nome_criterio, num, texto_premissa
from quadros.relatorio.materiais import ListaMateriais
from quadros.relatorio.memoria import Bloco, consolidacao, memoria_linha

COR_VEREDITO = {"OK": "#1e7b34", "AVISO": "#9a6700", "ERRO": "#c00000", "NÃO VERIFICADO": "#666666"}
FONTES_CANDIDATAS = [("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
                     ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                     ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf")]


def _registrar_fonte() -> tuple[str, str]:
    """Fonte TrueType com Δ, θ, φ, √, ≤ (Helvetica não tem); sem ela, Helvetica."""
    for normal, negrito in FONTES_CANDIDATAS:
        if Path(normal).exists() and Path(negrito).exists():
            pdfmetrics.registerFont(TTFont("Texto", normal))
            pdfmetrics.registerFont(TTFont("Texto-Negrito", negrito))
            return "Texto", "Texto-Negrito"
    return "Helvetica", "Helvetica-Bold"   # pragma: no cover — depende das fontes do sistema


def _estilos(fonte: str, negrito: str) -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=fonte, fontSize=8.5, leading=11)
    return {"base": base,
            "pequeno": ParagraphStyle("pequeno", parent=base, fontSize=7.5, leading=9.5),
            "h1": ParagraphStyle("h1", parent=base, fontName=negrito, fontSize=16, leading=20, spaceAfter=8),
            "h2": ParagraphStyle("h2", parent=base, fontName=negrito, fontSize=12, leading=15, spaceBefore=4,
                                 spaceAfter=6),
            "h3": ParagraphStyle("h3", parent=base, fontName=negrito, fontSize=9.5, leading=12),
            "alerta": ParagraphStyle("alerta", parent=base, fontName=negrito, fontSize=11, leading=14,
                                     textColor=colors.HexColor("#c00000"))}


def _p(texto: str, estilo: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(texto).replace("\n", "<br/>"), estilo)


def _bloco(b: Bloco, st: dict[str, ParagraphStyle]) -> KeepTogether:
    cor = COR_VEREDITO.get(b.veredito, "#222222")
    titulo = Paragraph(f'{escape(b.titulo)} — <font color="{cor}">{escape(b.veredito)}</font>', st["h3"])
    ref = b.item_norma + (f" ; {b.tabela}" if b.tabela else "")
    linhas = [("Fórmula", b.formula), ("Valores", "\n".join(b.valores) or "—"), ("Resultado", b.resultado or "—"),
              ("Referência", ref)]
    if b.mensagens:
        linhas.append(("Mensagens", "\n".join(b.mensagens)))
    tabela = Table([[_p(k, st["pequeno"]), _p(v, st["pequeno"])] for k, v in linhas], colWidths=[22 * mm, 156 * mm])
    tabela.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bbbbbb")),
                                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f2f2f2")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return KeepTogether([titulo, Spacer(1, 2), tabela, Spacer(1, 6)])


def _tabela_simples(linhas: list[tuple], st, larguras) -> Table:
    t = Table([[_p(str(c), st["pequeno"]) for c in linha] for linha in linhas], colWidths=larguras)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bbbbbb")),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ddebf7"))]))
    return t


def exportar_pdf(projeto: Projeto, resultado: ResultadoProjeto, materiais: ListaMateriais,
                 caminho: str | Path) -> Path:
    fonte, negrito = _registrar_fonte()
    st = _estilos(fonte, negrito)
    preliminar = resultado.status == ERRO
    caminho = Path(caminho)

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont(fonte, 7)
        canvas.drawString(15 * mm, 10 * mm, f"{projeto.nome} — memória de cálculo (NBR 5410:2004)")
        canvas.drawRightString(195 * mm, 10 * mm, f"página {doc.page}")
        if preliminar:
            canvas.setFillColor(colors.HexColor("#c00000"))
            canvas.setFont(negrito, 9)
            canvas.drawCentredString(105 * mm, 290 * mm, "PRELIMINAR — contém não-conformidades normativas (ERRO)")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(caminho), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=16 * mm, title=f"Memória de cálculo — {projeto.nome}")
    h: list = [_p(f"Memória de cálculo — {projeto.nome}", st["h1"]),
               _p(f"Origem da instalação: alínea {projeto.origem_instalacao.value} de 6.2.7.1 ; "
                  f"status geral: {resultado.status}", st["base"])]
    if preliminar:
        erros = sum(1 for linha in linhas_do_projeto(projeto, resultado) for m in linha.resultado.mensagens
                    if m.nivel == Nivel.ERRO)
        h += [Spacer(1, 6), _p(f"Documento PRELIMINAR: {erros} não-conformidade(s) normativa(s). Corrija os ERROs "
                               "antes de emitir o relatório final.", st["alerta"])]
    h += [Spacer(1, 8), _p("Premissas de projeto (não são regra normativa)", st["h2"])]
    cfg = projeto.configuracao.model_dump(mode="json")
    h.append(_tabela_simples([("Premissa", "Valor")] + [(k.replace("_", " "), texto_premissa(v))
                                                         for k, v in cfg.items()], st, [80 * mm, 98 * mm]))
    h.append(Spacer(1, 6))
    h.append(_p("Convenção: ERRO = não-conformidade normativa ; AVISO = conforme a norma, fora do critério de projeto ; "
                "NÃO VERIFICADO = falta dado (nada é presumido).", st["pequeno"]))

    for ident in resultado.ordem:
        q, rq = projeto.quadro(ident), resultado.quadros[ident]
        d, b = rq.demanda.memoria, rq.balanceamento.memoria
        h += [PageBreak(), _p(f"Quadro {ident} — {q.sistema_tensao.value} V, {q.esquema_aterramento.value} — "
                              f"{rq.status}", st["h1"])]
        h.append(_tabela_simples([
            ("Grandeza", "Valor"),
            ("Potência instalada", num(d["S_instalada_va"], 0, "VA")),
            (f"Reserva ({d['n_reservas']} circuitos)", num(d["S_reserva_va"], 0, "VA")),
            ("FD geral / diversidade", f"{num(d['fator_demanda_geral'], 2)} / {num(d['fator_diversidade'], 2)}"),
            ("Potência demandada", f"{num(d['S_demandada_va'], 0, 'VA')} (FP {num(d['FP'], 3)})"),
            ("Corrente do alimentador", f"{num(rq.alimentador.corrente_projeto_a, 2, 'A')} (equilibrada "
                                        f"{num(rq.corrente_memoria['I_equilibrada_a'], 2)} A ; fase mais carregada "
                                        f"{num(rq.corrente_memoria['I_fase_mais_carregada_a'], 2)} A)"),
            ("Cargas por fase", " ; ".join(f"{f}: {num(v, 0)} VA" for f, v in b["S_por_fase_va"].items())),
            ("Desequilíbrio", f"{num(rq.balanceamento.valor, 1, '%')} (meta de projeto {num(b['meta_projeto_pct'], 0)} %)"),
            ("Alimentador", f"{rq.alimentador.descricao_cabos} ; disjuntor geral "
                            f"{num(rq.alimentador.protecao.valor if rq.alimentador.protecao else None, 0)} A"),
            ("Queda acumulada no barramento", num(rq.queda_no_barramento_pct, 2, "%")),
            ("I_cc trifásica no barramento", num(rq.icc3_barramento_a, 0, "A")),
            ("Barramento", f"{rq.barramento.memoria.get('dimensao_mm', '—')} mm, "
                           f"{rq.barramento.memoria.get('configuracao')} — {num(rq.barramento.valor, 0, 'A')}"),
        ], st, [55 * mm, 123 * mm]))
        h.append(Spacer(1, 6))
        h += [_p(str(m), st["pequeno"]) for m in rq.mensagens]
        h.append(Spacer(1, 6))
        h.append(_tabela_simples(
            [("Circuito", "Descrição", "I_b (A)", "I_n (A)", "Cabos", "Dominante", "Status")]
            + [(c.numero, c.descricao, num(rq.circuitos[c.numero].corrente_projeto_a, 2),
                num(rq.circuitos[c.numero].protecao.valor if rq.circuitos[c.numero].protecao else None, 0),
                rq.circuitos[c.numero].descricao_cabos, nome_criterio(rq.circuitos[c.numero].dominante),
                rq.circuitos[c.numero].status) for c in q.circuitos],
            st, [15 * mm, 45 * mm, 15 * mm, 14 * mm, 45 * mm, 28 * mm, 16 * mm]))

    for linha in linhas_do_projeto(projeto, resultado):
        r = linha.resultado
        h += [PageBreak(), _p(f"{linha.rotulo}: {r.descricao}", st["h2"]),
              _p(f"I_b = {num(r.corrente_projeto_a, 2)} A ; FP = {num(r.fator_potencia, 3)} ; {r.polos} polo(s) ; "
                 f"{num(linha.entrada.comprimento_m, 1)} m ; status {r.status}", st["base"]), Spacer(1, 6)]
        blocos = memoria_linha(r)
        h += [_bloco(bl, st) for bl in blocos]
        if r.secao_fase is not None:
            h += [_p("Consolidação", st["h3"])] + [_p("• " + t, st["base"]) for t in consolidacao(r)]
        else:
            h += [_p(str(m), st["base"]) for m in r.mensagens]

    h += [PageBreak(), _p("Lista de materiais", st["h1"]),
          _tabela_simples([("Isolação", "Função", "Seção (mm²)", "Metros")]
                          + [(c["isolacao"], c["funcao"], c["secao"], num(c["metros"], 1)) for c in materiais.cabos],
                          st, [50 * mm, 40 * mm, 45 * mm, 43 * mm]),
          Spacer(1, 6),
          _tabela_simples([("Dispositivo", "I_n (A)", "Polos", "Curva", "Qtd.")]
                          + [(d["dispositivo"], num(d["corrente_nominal_a"], 0), d["polos"], d["curva"], d["quantidade"])
                             for d in materiais.disjuntores], st, [70 * mm, 27 * mm, 27 * mm, 27 * mm, 27 * mm]),
          Spacer(1, 6),
          _tabela_simples([("Eletroduto", "Metros")] + [(e["bitola"], num(e["metros"], 1)) for e in materiais.eletrodutos],
                          st, [89 * mm, 89 * mm]),
          Spacer(1, 6), _p(f"Peso total de cobre: {num(materiais.peso_cobre_kg, 1, 'kg')}", st["h3"])]
    h += [_p(o, st["pequeno"]) for o in materiais.observacoes]
    doc.build(h, onFirstPage=rodape, onLaterPages=rodape)
    return caminho
