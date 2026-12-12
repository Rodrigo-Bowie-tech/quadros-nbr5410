"""Extrai do PDF da NBR 5410 as tabelas usadas como referência de conferência.

Uso:
    python -m quadros.io.extrair_norma "C:/.../NBR5410_comentada.pdf"

Grava em `quadros/dados/nbr5410/referencia/`:
    tabela_36.json, tabela_37.json, tabela_38.json, tabela_39.json  (ampacidade, cobre)
    tabela_40.json  (fatores de temperatura)
    tabela_48.json  (neutro reduzido)

As demais tabelas de referência (25, 30, 41 a 45, 47, 52 a 58) são curtas e foram
transcritas à mão para JSON no mesmo diretório, com a página do PDF citada em cada arquivo.

A extração localiza cada tabela pelo título ("Tabela 37 —"), não por número de página,
e trata o separador de milhar com espaço ("1 012"), que o texto do PDF não distingue de
dois números vizinhos: entre as combinações possíveis de junção, escolhe a única que dá o
número certo de colunas e mantém cada coluna crescente em relação à linha anterior.
"""

from __future__ import annotations

import hashlib
import itertools
import re
import sys
from pathlib import Path

from quadros.io.tabelas import PASTA_REFERENCIA, chave_secao, gravar_json

SECOES_TABELADAS = ["0.5", "0.75", "1", "1.5", "2.5", "4", "6", "10", "16", "25", "35", "50", "70",
                    "95", "120", "150", "185", "240", "300", "400", "500", "630", "800", "1000"]

COLUNAS_36_37 = ["A1-2", "A1-3", "A2-2", "A2-3", "B1-2", "B1-3", "B2-2", "B2-3", "C-2", "C-3", "D-2", "D-3"]
COLUNAS_38_39 = ["E-2", "E-3", "F-2", "F-3TRI", "F-3JUST", "G-3HOR", "G-3VER"]

TITULO = re.compile(r"Tabela (\d+) ?[—–-]")
CONCLUSAO = re.compile(r"Tabela (\d+) \(conclusão\)")


class ErroExtracao(Exception):
    pass


def _numero(token: str) -> float:
    valor = float(token.replace(",", "."))
    return int(valor) if valor.is_integer() else valor


def _texto_da_tabela(paginas: list[str], numero: int) -> tuple[str, list[int]]:
    """Junta o texto da tabela, do título até o fim, incluindo a página de conclusão."""
    for i, texto in enumerate(paginas):
        m = next((m for m in TITULO.finditer(texto) if int(m.group(1)) == numero), None)
        if m is None:
            continue
        trecho = texto[m.start():]
        # corta no título da próxima tabela, se houver na mesma página
        prox = next((t for t in TITULO.finditer(trecho) if int(t.group(1)) != numero), None)
        if prox:
            return trecho[:prox.start()], [i + 1]
        usadas = [i + 1]
        if i + 1 < len(paginas):
            seguinte = paginas[i + 1]
            c = next((c for c in CONCLUSAO.finditer(seguinte) if int(c.group(1)) == numero), None)
            if c:
                resto = seguinte[c.end():]
                prox = next((t for t in TITULO.finditer(resto) if int(t.group(1)) != numero), None)
                trecho += "\n" + (resto[:prox.start()] if prox else resto)
                usadas.append(i + 2)
        return trecho, usadas
    raise ErroExtracao(f"Tabela {numero} não encontrada no PDF")


def _separar_secao(tokens: list[str]) -> tuple[str, list[str]] | None:
    if len(tokens) >= 2 and tokens[0] == "1" and tokens[1] == "000":
        return "1000", tokens[2:]
    try:
        chave = chave_secao(tokens[0])
    except ValueError:
        return None
    return (chave, tokens[1:]) if chave in SECOES_TABELADAS else None


def _combinar_milhares(tokens: list[str], n: int, anterior: list[float] | None) -> list[float]:
    """Resolve '1 012' (milhar com espaço) escolhendo as junções que dão n valores crescentes."""
    if len(tokens) == n:
        return [_numero(t) for t in tokens]
    excesso = len(tokens) - n
    candidatos_pos = [i for i in range(len(tokens) - 1)
                      if tokens[i] == "1" and re.fullmatch(r"\d{3}", tokens[i + 1])]
    solucoes = []
    for juncoes in itertools.combinations(candidatos_pos, excesso):
        if any(b - a < 2 for a, b in zip(juncoes, juncoes[1:])):
            continue
        valores, i = [], 0
        while i < len(tokens):
            if i in juncoes:
                valores.append(_numero(tokens[i] + tokens[i + 1]))
                i += 2
            else:
                valores.append(_numero(tokens[i]))
                i += 1
        if anterior is None or all(v > a for v, a in zip(valores, anterior)):
            solucoes.append(valores)
    if len(solucoes) != 1:
        raise ErroExtracao(f"linha ambígua ou ilegível: {' '.join(tokens)} ({len(solucoes)} soluções)")
    return solucoes[0]


def _linhas_cobre(trecho: str, n_colunas: int) -> dict[str, list[float]]:
    linhas: dict[str, list[float]] = {}
    no_cobre = False
    anterior = None
    for linha in trecho.splitlines():
        rotulo = linha.strip()
        if rotulo == "Cobre":
            no_cobre = True
            continue
        if rotulo.startswith("Alumínio"):
            no_cobre = False
            continue
        if not no_cobre:
            continue
        tokens = rotulo.split()
        if not tokens:
            continue
        sep = _separar_secao(tokens)
        if sep is None:
            continue
        secao, resto = sep
        valores = _combinar_milhares(resto, n_colunas, anterior)
        linhas[secao] = valores
        anterior = valores
    faltantes = [s for s in SECOES_TABELADAS if s not in linhas]
    if faltantes:
        raise ErroExtracao(f"seções não encontradas: {faltantes}")
    return linhas


def extrair_ampacidade(paginas: list[str], numero: int) -> dict:
    colunas = COLUNAS_36_37 if numero in (36, 37) else COLUNAS_38_39
    trecho, usadas = _texto_da_tabela(paginas, numero)
    linhas = _linhas_cobre(trecho, len(colunas))
    isolacao = "PVC" if numero in (36, 38) else "EPR/XLPE"
    return {
        "tabela": f"Tabela {numero}",
        "condutor": "cobre",
        "isolacao": isolacao,
        "temperatura_condutor_c": 70 if isolacao == "PVC" else 90,
        "paginas_pdf": usadas,
        "colunas": colunas,
        "valores": {s: dict(zip(colunas, linhas[s])) for s in SECOES_TABELADAS},
        "origem": "extração automática do texto do PDF (quadros.io.extrair_norma)",
    }


def extrair_tabela_40(paginas: list[str]) -> dict:
    trecho, usadas = _texto_da_tabela(paginas, 40)
    blocos: dict[str, dict[str, dict[str, float | None]]] = {"ambiente": {}, "solo": {}}
    atual = None
    padrao = re.compile(r"^(\d{2}) ([\d,]+|[–-]) ([\d,]+)$")
    for linha in trecho.splitlines():
        t = linha.strip()
        if t == "Ambiente":
            atual = "ambiente"
            continue
        if t == "Do solo":
            atual = "solo"
            continue
        m = padrao.match(t)
        if atual and m:
            pvc = None if m.group(2) in ("–", "-") else _numero(m.group(2))
            blocos[atual][m.group(1)] = {"PVC": pvc, "EPR/XLPE": _numero(m.group(3))}
    if len(blocos["ambiente"]) < 14 or len(blocos["solo"]) < 14:
        raise ErroExtracao("Tabela 40 incompleta")
    return {"tabela": "Tabela 40", "paginas_pdf": usadas, "valores": blocos,
            "nota": "As linhas de referência (30 °C ar, 20 °C solo) não aparecem na norma: o fator é 1,00 por definição.",
            "origem": "extração automática do texto do PDF (quadros.io.extrair_norma)"}


def extrair_tabela_48(paginas: list[str]) -> dict:
    trecho, usadas = _texto_da_tabela(paginas, 48)
    pares: dict[str, float | str] = {}
    for linha in trecho.splitlines():
        t = linha.strip()
        m = re.match(r"^S ≤ (\d+) S$", t)
        if m:
            pares["ate_" + m.group(1)] = "igual_a_fase"
            continue
        m = re.match(r"^(\d+) (\d+)$", t)
        if m:
            pares[chave_secao(m.group(1))] = _numero(m.group(2))
    return {"tabela": "Tabela 48", "paginas_pdf": usadas, "valores": pares,
            "origem": "extração automática do texto do PDF (quadros.io.extrair_norma)"}


def main(caminho_pdf: str) -> None:
    import pdfplumber  # dependência só de desenvolvimento

    pdf_path = Path(caminho_pdf)
    sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    with pdfplumber.open(pdf_path) as pdf:
        paginas = [p.extract_text() or "" for p in pdf.pages]

    fonte = {"arquivo": pdf_path.name, "sha256": sha, "norma": "ABNT NBR 5410:2004"}
    saidas = {
        "tabela_36": extrair_ampacidade(paginas, 36),
        "tabela_37": extrair_ampacidade(paginas, 37),
        "tabela_38": extrair_ampacidade(paginas, 38),
        "tabela_39": extrair_ampacidade(paginas, 39),
        "tabela_40": extrair_tabela_40(paginas),
        "tabela_48": extrair_tabela_48(paginas),
    }
    for nome, conteudo in saidas.items():
        conteudo["fonte_pdf"] = fonte
        gravar_json(PASTA_REFERENCIA / f"{nome}.json", conteudo)
        print(f"ok  {nome}  (páginas {conteudo['paginas_pdf']})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: python -m quadros.io.extrair_norma <caminho do PDF da NBR 5410>")
    main(sys.argv[1])
