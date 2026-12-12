"""Monta a versão do app que roda no navegador (stlite/Pyodide) na pasta docs/.

Uso:  python web/construir.py
Saída: docs/index.html, docs/quadros.zip, docs/manifest.webmanifest, docs/icone.svg
O GitHub Pages publica a pasta docs/ do ramo main.
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
WEB = RAIZ / "web"
DOCS = RAIZ / "docs"
IGNORAR = {"__pycache__", ".pytest_cache"}


def empacotar() -> Path:
    destino = DOCS / "quadros.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for arq in sorted((RAIZ / "quadros").rglob("*")):
            if arq.is_dir() or IGNORAR & set(arq.parts) or arq.suffix == ".pyc":
                continue
            z.write(arq, arq.relative_to(RAIZ).as_posix())
    return destino


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    zipado = empacotar()
    for nome in ("index.html", "manifest.webmanifest", "icone.svg"):
        shutil.copyfile(WEB / nome, DOCS / nome)
    (DOCS / ".nojekyll").write_text("")
    print(f"docs/ pronto: {zipado.stat().st_size / 1024:.0f} KB de código e tabelas")


if __name__ == "__main__":
    main()
