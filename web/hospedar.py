"""Copia o stlite e a parte necessária do Pyodide para docs/, para o site não depender de CDN.

Uso:  python web/hospedar.py <pasta 'package' do @stlite/browser> <pasta 'pyodide' da release do Pyodide>
Copia: docs/stlite/   (build do stlite, sem .map)
       docs/pyodide/  (núcleo + pacotes que o app usa, fechados pelas dependências do pyodide-lock.json)
As dependências do stlite que não estão no Pyodide vêm de web/wheels/ e entram no pyodide-lock.json; se faltar
alguma, o script para (senão o app a buscaria no PyPI a cada abertura e não abriria sem internet).
Depois dele, rode web/construir.py.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
WHEELS = Path(__file__).resolve().parent / "wheels"
NUCLEO = ["pyodide.js", "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip",
          "pyodide-lock.json", "package.json"]
NO_INDEX = {"openpyxl", "reportlab"}     # docs/wheels/, instalados pelo index.html
APP = ["pydantic", "pandas", "openpyxl", "reportlab", "micropip", "packaging"]


def norm(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome).lower()


def requisitos_wheel(whl: Path) -> list[str]:
    with zipfile.ZipFile(whl) as z:
        meta = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
        linhas = z.read(meta).decode().splitlines()
    nomes = []
    for ln in linhas:
        if ln.startswith("Requires-Dist:") and "extra ==" not in ln:
            nomes.append(re.match(r"Requires-Dist:\s*([A-Za-z0-9_.\-]+)", ln).group(1))
    return nomes


def incluir_no_lock(pasta: Path, faltam: set[str]) -> None:
    """Copia de web/wheels/ os pacotes puros que faltam no Pyodide e os registra no pyodide-lock.json."""
    wheels = {norm(w.name.split("-")[0]): w for w in WHEELS.glob("*-py3-none-any.whl")}
    if ausentes := faltam - wheels.keys():
        raise SystemExit(f"baixe para web/wheels/ (pip download --no-deps): {', '.join(sorted(ausentes))}")
    arq_lock = pasta / "pyodide-lock.json"
    lock = json.loads(arq_lock.read_text(encoding="utf-8"))
    for nome in sorted(faltam):
        whl = wheels[nome]
        shutil.copyfile(whl, pasta / whl.name)
        with zipfile.ZipFile(whl) as z:
            modulos = sorted({n.split("/")[0] for n in z.namelist() if n.endswith("/__init__.py")})
        lock["packages"][nome] = {
            "depends": [norm(d) for d in requisitos_wheel(whl)], "file_name": whl.name, "imports": modulos,
            "install_dir": "site", "name": nome, "package_type": "package",
            "sha256": hashlib.sha256(whl.read_bytes()).hexdigest(), "unvendored_tests": False,
            "version": whl.name.split("-")[1]}
    arq_lock.write_bytes(json.dumps(lock).encode("utf-8"))


def main(stlite: Path, pyodide: Path) -> None:
    destino_st = DOCS / "stlite"
    if destino_st.exists():
        shutil.rmtree(destino_st)
    shutil.copytree(stlite / "build", destino_st, ignore=shutil.ignore_patterns("*.map"))

    lock = json.loads((pyodide / "pyodide-lock.json").read_text(encoding="utf-8"))
    pacotes = {norm(k): v for k, v in lock["packages"].items()}
    pedidos = list(APP)
    for whl in (stlite / "build" / "wheels").glob("*.whl"):
        pedidos += requisitos_wheel(whl)

    fechado, fora, fila = set(), set(), [norm(p) for p in pedidos]
    while fila:
        p = fila.pop()
        if p in fechado or p in fora:
            continue
        if p not in pacotes:
            fora.add(p)
            continue
        fechado.add(p)
        fila += [norm(d) for d in pacotes[p].get("depends", [])]

    destino_py = DOCS / "pyodide"
    if destino_py.exists():
        shutil.rmtree(destino_py)
    destino_py.mkdir(parents=True)
    for nome in NUCLEO:
        shutil.copyfile(pyodide / nome, destino_py / nome)
    total = 0
    for p in sorted(fechado):
        arq = pyodide / pacotes[p]["file_name"]
        shutil.copyfile(arq, destino_py / arq.name)
        total += arq.stat().st_size
    print(f"pacotes do Pyodide copiados ({len(fechado)}, {total / 2**20:.1f} MB):", ", ".join(sorted(fechado)))
    incluir_no_lock(destino_py, fora - NO_INDEX)
    print("incluídos de web/wheels/:", ", ".join(sorted(fora - NO_INDEX)) or "nenhum")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
