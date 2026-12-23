"""Site do navegador (docs/): o que garante a abertura sem internet."""

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).parents[1]
DOCS = RAIZ / "docs"
sys.path.insert(0, str(RAIZ / "web"))

import construir  # noqa: E402
import hospedar  # noqa: E402


def _lista_do_sw() -> dict[str, str]:
    texto = (DOCS / "sw.js").read_text(encoding="utf-8")
    return json.loads(re.search(r"const ARQUIVOS = (\{.*?\});", texto, re.S).group(1))


def test_service_worker_corresponde_ao_site():
    """Arquivo fora da lista ou com outro hash impediria a instalação: rode python web/construir.py."""
    assert _lista_do_sw() == construir.arquivos_do_site()


def test_pacote_publicado_corresponde_ao_codigo():
    with zipfile.ZipFile(DOCS / "quadros.zip") as z:
        no_zip = {n: z.read(n).replace(b"\r\n", b"\n") for n in z.namelist()}
    no_codigo = {a.relative_to(RAIZ).as_posix(): a.read_bytes().replace(b"\r\n", b"\n")
                 for a in (RAIZ / "quadros").rglob("*")
                 if a.is_file() and "__pycache__" not in a.parts and a.suffix != ".pyc"}
    assert no_zip.keys() == no_codigo.keys()
    assert [n for n in no_zip if no_zip[n] != no_codigo[n]] == []


def test_nenhuma_dependencia_vem_do_pypi():
    """Todo pacote exigido está no pyodide-lock.json, com o arquivo hospedado, ou em docs/wheels/."""
    pacotes = {hospedar.norm(k): v for k, v in
               json.loads((DOCS / "pyodide" / "pyodide-lock.json").read_text(encoding="utf-8"))["packages"].items()}
    avulsos = {hospedar.norm(w.name.split("-")[0]): w for w in (DOCS / "wheels").glob("*.whl")}
    fila = ["pydantic", "pandas", "micropip", *avulsos]
    for whl in (DOCS / "stlite" / "wheels").glob("*.whl"):
        fila += hospedar.requisitos_wheel(whl)
    vistos = set()
    while fila:
        nome = hospedar.norm(fila.pop())
        if nome in vistos:
            continue
        vistos.add(nome)
        if nome in avulsos:
            fila += hospedar.requisitos_wheel(avulsos[nome])
            continue
        assert nome in pacotes, f"{nome} viria do PyPI: ponha o wheel em web/wheels/ e rode web/hospedar.py"
        arq = DOCS / "pyodide" / pacotes[nome]["file_name"]
        assert hashlib.sha256(arq.read_bytes()).hexdigest() == pacotes[nome]["sha256"], nome
        fila += pacotes[nome]["depends"]
