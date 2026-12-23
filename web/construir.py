"""Monta a versão do app que roda no navegador (stlite/Pyodide) na pasta docs/.

Uso:  python web/construir.py
Saída: docs/index.html, docs/quadros.zip, docs/manifest.webmanifest, docs/icone.svg e docs/sw.js
O sw.js leva o SHA-256 de cada arquivo de docs/: rode este script depois de qualquer mudança nessa pasta.
O GitHub Pages publica a pasta docs/ do ramo main.
"""
from __future__ import annotations

import hashlib
import json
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
            # data fixa: sem mudança no código, o pacote sai idêntico e ninguém baixa de novo
            info = zipfile.ZipInfo(arq.relative_to(RAIZ).as_posix(), (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, arq.read_bytes())
    return destino


def arquivos_do_site() -> dict[str, str]:
    """{caminho: SHA-256} de tudo o que o service worker guarda para o uso sem internet."""
    return {arq.relative_to(DOCS).as_posix(): hashlib.sha256(arq.read_bytes()).hexdigest()
            for arq in sorted(DOCS.rglob("*"))
            if arq.is_file() and arq.name not in ("sw.js", ".nojekyll")}


def escrever_sw() -> int:
    arquivos = arquivos_do_site()
    modelo = (WEB / "sw.js").read_text(encoding="utf-8")
    marca = "{/*ARQUIVOS*/}"
    if modelo.count(marca) != 1:
        raise SystemExit("web/sw.js: marca da lista de arquivos não encontrada")
    (DOCS / "sw.js").write_bytes(modelo.replace(marca, json.dumps(arquivos, indent=0)).encode("utf-8"))
    return len(arquivos)


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    zipado = empacotar()
    for nome in ("index.html", "manifest.webmanifest", "icone.svg"):
        shutil.copyfile(WEB / nome, DOCS / nome)
    (DOCS / ".nojekyll").write_text("")
    n = escrever_sw()     # por último: leva o hash de todos os outros
    print(f"docs/ pronto: {zipado.stat().st_size / 1024:.0f} KB de código e tabelas; {n} arquivos para uso sem internet")


if __name__ == "__main__":
    main()
