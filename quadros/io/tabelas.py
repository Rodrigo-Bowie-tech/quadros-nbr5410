"""Acesso às tabelas de dados do programa.

Este módulo é a única porta de entrada para os arquivos de `quadros/dados/`.
O núcleo de cálculo recebe as tabelas já carregadas (funções puras); quem lê
disco é a camada `io`.

Convenções dos arquivos JSON:
- seções nominais são chaves de texto no formato de `chave_secao` ("0.5", "2.5", "185");
- todo arquivo canônico tem os campos `tabela`, `titulo`, `item_norma`, `fonte` e `natureza`
  (`normativa`, `catalogo` ou `criterio_de_projeto`).
"""

from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

PASTA_DADOS = Path(__file__).resolve().parent.parent / "dados"
PASTA_NBR = PASTA_DADOS / "nbr5410"
PASTA_REFERENCIA = PASTA_NBR / "referencia"
PASTA_PLANILHA = PASTA_DADOS / "planilha_rev12"


def chave_secao(secao: float | int | str) -> str:
    """Normaliza uma seção nominal (mm²) para a chave usada nos JSON.

    >>> chave_secao(2.5), chave_secao(185.0), chave_secao("1 000"), chave_secao("0,75")
    ('2.5', '185', '1000', '0.75')
    """
    if isinstance(secao, str):
        secao = float(secao.replace(" ", "").replace(",", "."))
    return format(float(secao), "g")


def normalizar_texto(texto: str) -> str:
    """Remove acentos, símbolos de grau e espaços extras; caixa alta. Usado para casar nomes de abas."""
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    sem_acento = sem_acento.replace("º", "").replace("°", "").replace("ª", "")
    return " ".join(sem_acento.upper().split())


def ler_json(caminho: Path) -> dict[str, Any]:
    with caminho.open(encoding="utf-8") as f:
        return json.load(f)


def gravar_json(caminho: Path, conteudo: dict[str, Any]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(conteudo, f, ensure_ascii=False, indent=2)
        f.write("\n")


@lru_cache(maxsize=None)
def carregar(nome: str) -> dict[str, Any]:
    """Carrega uma tabela canônica de `dados/nbr5410/` pelo nome do arquivo (sem extensão)."""
    caminho = PASTA_NBR / f"{nome}.json"
    if not caminho.exists():
        raise FileNotFoundError(f"Tabela '{nome}' não encontrada em {PASTA_NBR}")
    return ler_json(caminho)


def carregar_referencia(nome: str) -> dict[str, Any]:
    """Carrega a transcrição da norma usada na conferência (`dados/nbr5410/referencia/`)."""
    return ler_json(PASTA_REFERENCIA / f"{nome}.json")


def listar_tabelas() -> list[str]:
    return sorted(p.stem for p in PASTA_NBR.glob("*.json"))


@lru_cache(maxsize=None)
def tabelas_ampacidade():
    """Conjunto de tabelas que `quadros.nucleo.ampacidade` consulta."""
    from quadros.nucleo.ampacidade import TabelasAmpacidade
    return TabelasAmpacidade(
        ampacidade_pvc=carregar("tabela_36_ampacidade_pvc"),
        ampacidade_epr=carregar("tabela_37_ampacidade_epr_xlpe"),
        temperatura=carregar("tabela_40_temperatura"),
        resistividade_solo=carregar("tabela_41_resistividade_solo"),
        agrupamento=carregar("tabela_42_agrupamento"),
        agrupamento_enterrados=carregar("tabela_44_agrupamento_diretamente_enterrados"),
        agrupamento_dutos=carregar("tabela_45_agrupamento_dutos_enterrados"),
        condutores_carregados=carregar("tabela_46_condutores_carregados"),
        profundidade=carregar("correcao_profundidade"),
        secoes=carregar("secoes_comerciais"),
    )


@lru_cache(maxsize=None)
def tabelas_condutor():
    """R, X e temperaturas que `quadros.nucleo.condutor` e `queda_tensao` consultam."""
    from quadros.nucleo.condutor import TabelasCondutor
    return TabelasCondutor(resistencia_reatancia=carregar("resistencia_reatancia"),
                           temperaturas=carregar("tabela_35_temperaturas"))


def tabelas_criterios() -> dict[str, dict[str, Any]]:
    """Tabelas da Fase 5: seção mínima, curto, dispositivos, tempos de seccionamento."""
    return {"t47": carregar("tabela_47_secao_minima"), "cc": carregar("curto_circuito"),
            "tdisp": carregar("dispositivos_protecao"), "t25": carregar("tabela_25_tempos_seccionamento"),
            "t46": carregar("tabela_46_condutores_carregados"), "t48": carregar("tabela_48_neutro"),
            "t58": carregar("tabela_58_protecao"), "eletroduto": carregar("eletroduto_regras"),
            "diametros": carregar("diametros_externos")}


def tabelas_calculo():
    """Tudo o que o dimensionamento completo (Fase 7) consulta."""
    from quadros.nucleo.dimensionamento import Tabelas
    return Tabelas(ampacidade=tabelas_ampacidade(), condutor=tabelas_condutor(), criterios=tabelas_criterios(),
                   limites_queda=carregar("queda_tensao_limites"), disjuntores=carregar("disjuntores"),
                   barramentos=carregar("barramentos"), secoes=secoes_comerciais())


def secoes_comerciais() -> list[float]:
    return [float(s) for s in carregar("secoes_comerciais")["secoes"]]


def serie_protecao(dispositivo) -> tuple[list[float], str]:
    """Série de correntes nominais do tipo de dispositivo (catálogo da planilha ou série gG)."""
    from quadros.nucleo.protecao import serie_do_dispositivo
    return serie_do_dispositivo(dispositivo, carregar("disjuntores"), carregar("dispositivos_protecao"))
