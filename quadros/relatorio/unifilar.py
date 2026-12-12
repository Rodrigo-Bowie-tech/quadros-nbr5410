"""Diagrama unifilar em SVG (roteiro 10.4): um ramo por circuito com disjuntor, seção, descrição e fases.

Desenho esquemático, gerado sem biblioteca externa. Ramos com ERRO saem em vermelho; reservas, tracejadas.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from quadros.modelos import Projeto
from quadros.nucleo.dimensionamento import ResultadoLinha
from quadros.nucleo.projeto import ResultadoProjeto
from quadros.relatorio.comum import circuito_que_alimenta, entrada_efetiva, num, secao

PASSO = 64          # distância entre ramos (px)
MARGEM = 90
Y_BARRA = 230
LARGURA_MINIMA = 720
LIMITE_TEXTO = 34   # caracteres por rótulo girado
COR = {"OK": "#222", "AVISO": "#9a6700", "ERRO": "#c00000"}


def _txt(x: float, y: float, texto: str, *, tam: int = 11, ancora: str = "start", girar: bool = False,
         peso: str = "normal", cor: str = "#222") -> str:
    rot = f' transform="rotate(-90 {x:.0f} {y:.0f})"' if girar else ""
    return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{tam}" text-anchor="{ancora}" font-weight="{peso}" '
            f'fill="{cor}"{rot}>{escape(texto)}</text>')


def _disjuntor(x: float, y: float, r: ResultadoLinha, cor: str, curva: str | None) -> list[str]:
    """Símbolo: segmento com 'x' e o retângulo do dispositivo; rótulo com I_n, polos e curva."""
    i_n = r.protecao.valor if r.protecao and r.protecao.valor else None
    rotulo = f"{num(i_n, 0)} A" if i_n else "sem disjuntor"
    rotulo += f" {r.polos}P" + (f" {curva}" if curva else "")
    return [f'<rect x="{x - 7:.0f}" y="{y:.0f}" width="14" height="24" fill="white" stroke="{cor}" stroke-width="1.6"/>',
            f'<line x1="{x - 7:.0f}" y1="{y:.0f}" x2="{x + 7:.0f}" y2="{y + 24:.0f}" stroke="{cor}" stroke-width="1.2"/>',
            _txt(x + 11, y + 16, rotulo, tam=10, cor=cor)]


def unifilar_svg(projeto: Projeto, resultado: ResultadoProjeto, ident: str) -> str:
    q, rq = projeto.quadro(ident), resultado.quadros[ident]
    n = max(len(q.circuitos), 1)
    largura = max(MARGEM * 2 + PASSO * (n - 1) + 160, LARGURA_MINIMA)
    altura = Y_BARRA + 420
    x0 = MARGEM
    el: list[str] = []
    # cabeçalho e alimentação
    origem = circuito_que_alimenta(projeto, ident)
    de = f"de {origem[0].identificacao}, circuito {origem[1].numero}" if origem else "origem da instalação"
    el.append(_txt(x0, 28, f"Diagrama unifilar — {ident}", tam=16, peso="bold"))
    el.append(_txt(x0, 46, f"{q.sistema_tensao.value} V — {q.esquema_aterramento.value} — status {rq.status}", tam=11))
    a = rq.alimentador
    cor_a = COR.get(a.status, "#222")
    xa = x0 + 20
    el.append(f'<line x1="{xa}" y1="70" x2="{xa}" y2="{Y_BARRA}" stroke="{cor_a}" stroke-width="2"/>')
    el.append(_txt(xa + 12, 76, f"Alimentação: {de}", tam=10))
    el += _disjuntor(xa, 96, a, cor_a, q.alimentador.curva.value if q.alimentador.curva else None)
    el.append(_txt(xa + 12, 146, f"{a.descricao_cabos} — {num(q.alimentador.comprimento_m, 0)} m", tam=10, cor=cor_a))
    el.append(_txt(xa + 12, 160, f"I_b = {num(a.corrente_projeto_a, 1)} A ; ΔV no barramento = "
                                 f"{num(rq.queda_no_barramento_pct, 2)} %", tam=10))
    if rq.icc3_barramento_a:
        el.append(_txt(xa + 12, 174, f"I_cc3 no barramento = {num(rq.icc3_barramento_a / 1000, 2)} kA", tam=10))
    # barramento
    fim = x0 + PASSO * (n - 1) + 40
    el.append(f'<line x1="{x0 - 10}" y1="{Y_BARRA}" x2="{fim + 10}" y2="{Y_BARRA}" stroke="#222" stroke-width="5"/>')
    bar = rq.barramento.memoria.get("dimensao_mm") if rq.barramento else None
    el.append(_txt(fim + 16, Y_BARRA + 4, f"Barramento {bar or '—'} mm ({secao(rq.barramento.valor) if rq.barramento else '—'} A)",
                   tam=10))
    # ramos
    for i, c in enumerate(q.circuitos):
        c = entrada_efetiva(projeto, c)
        r = rq.circuitos[c.numero]
        x = x0 + 40 + PASSO * i
        cor = COR.get(r.status, "#222")
        traco = ' stroke-dasharray="5,4"' if r.secao_fase is None else ""
        el.append(f'<g class="circuito" data-numero="{c.numero}" data-status="{r.status}">')
        el.append(f'<line x1="{x}" y1="{Y_BARRA}" x2="{x}" y2="{Y_BARRA + 280}" stroke="{cor}" stroke-width="1.6"{traco}/>')
        if r.protecao is not None:
            el += _disjuntor(x, Y_BARRA + 22, r, cor, c.curva.value if c.curva else None)
        el.append(_txt(x - 5, Y_BARRA + 272, f"{r.descricao_cabos}", tam=10, girar=True, cor=cor))
        rotulo = f"{c.numero} — {c.descricao}"
        rotulo = rotulo if len(rotulo) <= LIMITE_TEXTO else rotulo[:LIMITE_TEXTO - 1] + "…"
        rotulo += f" → {c.quadro_alimentado}" if c.quadro_alimentado else ""
        el.append(_txt(x + 12, Y_BARRA + 272, rotulo, tam=10, girar=True, cor=cor))
        el.append(_txt(x, Y_BARRA + 298, "".join(c.fases), tam=10, ancora="middle", peso="bold"))
        el.append(_txt(x, Y_BARRA + 312, f"{num(r.corrente_projeto_a, 1)} A", tam=9, ancora="middle"))
        el.append("</g>")
    el.append(_txt(x0, altura - 16, "Legenda: preto OK · âmbar AVISO · vermelho ERRO · tracejado = reserva sem "
                                    "carga. Desenho esquemático gerado pelo programa.", tam=9))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura:.0f}" height="{altura}" '
            f'viewBox="0 0 {largura:.0f} {altura}" font-family="Arial, Helvetica, sans-serif">'
            f'<rect width="100%" height="100%" fill="white"/>' + "".join(el) + "</svg>")
