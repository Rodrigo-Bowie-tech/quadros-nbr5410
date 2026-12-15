"""Importa um quadro do layout da aba 'QUADRO DE CARGA' (rev12 e planilha 'baixado') para o modelo do programa.

As colunas são achadas pelo cabeçalho (`dados/planilha/layout_quadro.json`), não pela letra.

O importador não presume nada em silêncio:
- dado que o cálculo exige e que falta (comprimento, método, potência unitária, sistema, origem da instalação)
  → pendência BLOQUEANTE. Quem completa é o usuário, num JSON (`completar`), nunca o importador;
- dado incoerente (linha marcada SUBTERRÂNEA com método que não é D) → pendência BLOQUEANTE;
- premissa que o programa tem como padrão editável (isolação dos circuitos, neutro, FP por grupo de colunas,
  esquema de aterramento) → PREMISSA, listada no relatório de importação.

Os valores que a planilha calculou (corrente, disjuntor, seções…) são guardados à parte, só para a validação.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter

from quadros.io.tabelas import PASTA_DADOS, carregar, ler_json, normalizar_texto
from quadros.modelos import (Alimentador, Carga, Circuito, ConfiguracaoProjeto, MetodoReferencia, Projeto, Quadro,
                             SistemaTensao, TipoCarga, TipoDispositivo, Transformador)
from quadros.nucleo.potencia import composicao_vetorial, corrente_projeto, potencia_carga
from quadros.nucleo.protecao import serie_do_dispositivo

BLOQUEANTE, PREMISSA, AVISO = "bloqueante", "premissa", "aviso"
FASES = ("A", "B", "C")


class ErroImportacao(ValueError):
    """A planilha não tem o que o cálculo exige, e o arquivo de complemento não supriu."""

    def __init__(self, pendencias: list["Pendencia"]):
        self.pendencias = pendencias
        linhas = "\n".join(f"  - {p}" for p in pendencias)
        super().__init__(f"{len(pendencias)} pendência(s) bloqueante(s):\n{linhas}")


@dataclass(frozen=True)
class Pendencia:
    nivel: str           # bloqueante | premissa | aviso
    onde: str            # "circuito 2", "alimentador", "quadro", "projeto"
    texto: str
    celula: str | None = None
    campo: str | None = None

    def __str__(self) -> str:
        cel = f" ({self.celula})" if self.celula else ""
        return f"[{self.nivel}] {self.onde}{cel}: {self.texto}"


@dataclass
class LinhaImportada:
    numero: int
    linha_planilha: int
    dados: dict[str, Any]                       # argumentos do Circuito (sem os que faltam)
    faltando: list[str] = field(default_factory=list)
    vazia: bool = False


@dataclass
class Importacao:
    arquivo: str
    identificacao: str
    local: str
    sistema: SistemaTensao | None
    circuitos: list[LinhaImportada]
    alimentador: dict[str, Any]
    alimentador_faltando: list[str]
    quadro: dict[str, Any]
    pendencias: list[Pendencia]
    calculados: dict[str, dict[str, Any]]       # "1", "2"…, "TOTAL", "RODAPE" → valores e células da planilha
    celulas: dict[str, dict[str, str]]          # mesma chave → campo → célula
    projeto: dict[str, Any] = field(default_factory=dict)   # dados de projeto que a planilha informa (origem…)

    @property
    def bloqueantes(self) -> list[Pendencia]:
        return [p for p in self.pendencias if p.nivel == BLOQUEANTE]

    def linha(self, numero: int) -> LinhaImportada:
        return next(c for c in self.circuitos if c.numero == numero)

    def modelo_completar(self) -> dict[str, Any]:
        """Esqueleto do JSON de complemento: só o que falta, com null para o usuário preencher."""
        modelo: dict[str, Any] = {"projeto": {"nome": None, "origem_instalacao": None, **self.projeto}}
        circ = {str(c.numero): dict.fromkeys(c.faltando) for c in self.circuitos if c.faltando and not c.vazia}
        if circ:
            modelo["circuitos"] = circ
        if self.alimentador_faltando:
            modelo["alimentador"] = dict.fromkeys(self.alimentador_faltando)
        if self.sistema is None:
            modelo["quadro"] = {"sistema_tensao": None}
        modelo["_ajuda"] = {
            "origem_instalacao": "A (trafo próprio), B (trafo da distribuidora), C (ponto de entrega em BT) ou "
                                 "D (gerador próprio) — NBR 5410, 6.2.7.1",
            "metodo_referencia": "A1, A2, B1, B2, C, D, E, F ou G",
            "linha_subterranea": "true só com método D",
            "cargas": "lista de cargas [{descricao, tipo, potencia_w, fator_potencia, quantidade}] ou, no lugar, "
                      "\"reserva\": true",
            "pendencias": [str(p) for p in self.bloqueantes],
        }
        return modelo

    # ------------------------------------------------------------------ montagem do projeto

    def montar_projeto(self, completar: dict[str, Any] | None = None, *,
                       configuracao: ConfiguracaoProjeto | None = None) -> Projeto:
        """Projeto com um quadro, a partir da planilha + complemento. Falta algo → ErroImportacao."""
        comp = copy.deepcopy(completar or {})
        faltas: list[Pendencia] = []
        proj = {**self.projeto, **_sem_comentarios(comp.get("projeto"))}
        for campo in ("nome", "origem_instalacao"):
            if proj.get(campo) in (None, ""):
                faltas.append(Pendencia(BLOQUEANTE, "projeto", f"informe '{campo}' no complemento", campo=campo))
        sistema = comp.get("quadro", {}).get("sistema_tensao") or (self.sistema.value if self.sistema else None)
        if sistema is None:
            faltas.append(Pendencia(BLOQUEANTE, "quadro", "sistema de tensão não informado", campo="sistema_tensao"))

        circuitos = []
        comp_circ = {str(k): v for k, v in comp.get("circuitos", {}).items()}
        for c in self.circuitos:
            if c.vazia:
                continue
            dados = completar_linha(c, comp_circ.get(str(c.numero)))
            faltas += [Pendencia(BLOQUEANTE, f"circuito {c.numero}", f"falta '{campo}'", campo=campo)
                       for campo in campos_faltando(c, dados)]
            circuitos.append(dados)

        alim = {**self.alimentador, **_sem_comentarios(comp.get("alimentador"))}
        for campo in self.alimentador_faltando:
            if alim.get(campo) is None:
                faltas.append(Pendencia(BLOQUEANTE, "alimentador", f"falta '{campo}'", campo=campo))
        if faltas:
            raise ErroImportacao(faltas)

        quadro = Quadro(identificacao=self.identificacao, local=self.local, sistema_tensao=sistema,
                        circuitos=[Circuito(**d) for d in circuitos], alimentador=Alimentador(**alim),
                        **{**self.quadro, **{k: v for k, v in _sem_comentarios(comp.get("quadro")).items()
                                             if k != "sistema_tensao"}})
        trafo = _sem_comentarios(proj.get("transformador"))
        return Projeto(nome=proj["nome"], origem_instalacao=proj["origem_instalacao"],
                       transformador=Transformador(**trafo) if trafo else None,
                       configuracao=configuracao or ConfiguracaoProjeto(**_sem_comentarios(proj.get("configuracao"))),
                       quadros=[quadro])


def completar_linha(linha: LinhaImportada, complemento: dict[str, Any] | None) -> dict[str, Any]:
    """Dados do circuito lidos da planilha + o que o usuário completou (null no complemento não conta)."""
    return {**linha.dados, **_sem_comentarios(complemento)}


def _sem_comentarios(complemento: dict[str, Any] | None) -> dict[str, Any]:
    """Chaves iniciadas por '_' são comentário no JSON de complemento; null não conta como dado."""
    return {k: v for k, v in (complemento or {}).items() if not k.startswith("_") and v is not None}


def campos_faltando(linha: LinhaImportada, dados: dict[str, Any]) -> list[str]:
    """O que ainda falta. 'cargas' se resolve com uma lista de cargas ou marcando reserva = true."""
    faltam = []
    for campo in linha.faltando:
        if campo == "cargas":
            if not dados.get("cargas") and not dados.get("reserva"):
                faltam.append(campo)
        elif dados.get(campo) is None:
            faltam.append(campo)
    return faltam


# ---------------------------------------------------------------------- leitura da planilha

def layout() -> dict[str, Any]:
    return ler_json(PASTA_DADOS / "planilha" / "layout_quadro.json")


def _texto(v: Any) -> str:
    return normalizar_texto(str(v)) if v not in (None, "") else ""


def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def _erro_excel(v: Any) -> bool:
    return isinstance(v, str) and v.startswith("#")


def _achar_colunas(ws, spec: dict[str, Any]) -> dict[str, list[int]]:
    """campo → colunas (1 ou 3) pelo texto do cabeçalho."""
    achadas: dict[str, list[int]] = {}
    for campo, s in spec.items():
        alvos = s["cabecalho"] if isinstance(s["cabecalho"], list) else [s["cabecalho"]]
        alvos = [normalizar_texto(a) for a in alvos]
        for col in range(1, ws.max_column + 1):
            t = _texto(ws.cell(s["linha"], col).value)
            if not t:
                continue
            casa = any(t == a for a in alvos) if s.get("exato") else any(t.startswith(a) for a in alvos)
            if casa:
                achadas[campo] = list(range(col, col + s.get("colunas", 1)))
                break
    return achadas


def _grupos_de_carga(ws, lay: dict[str, Any]) -> list[tuple[dict[str, Any], list[int]]]:
    """Cada grupo vai da coluna do seu cabeçalho até a coluna antes do próximo cabeçalho não vazio."""
    lin = lay["linha_cabecalho"]
    preenchidas = [c for c in range(1, ws.max_column + 1) if ws.cell(lin, c).value not in (None, "")]
    grupos = []
    for g in lay["grupos_carga"]:
        alvo = normalizar_texto(g["cabecalho"])
        inicio = next((c for c in preenchidas if _texto(ws.cell(lin, c).value) == alvo), None)
        if inicio is None:
            continue
        fim = next((c for c in preenchidas if c > inicio), ws.max_column + 1)
        grupos.append((g, list(range(inicio, fim))))
    return grupos


def _valor_do_rotulo(ws, linha: int, col: int, merges: dict[tuple[int, int], int]) -> tuple[Any, str]:
    """Valor à direita de um rótulo do rodapé: a célula logo após o bloco mesclado do rótulo."""
    alvo = merges.get((linha, col), col) + 1
    v = ws.cell(linha, alvo).value
    if isinstance(v, str) and v.strip().endswith(":"):
        v = None
    return v, f"{get_column_letter(alvo)}{linha}"


def _metodo(texto: str, lay: dict[str, Any]) -> tuple[MetodoReferencia | None, str | None, int | None]:
    """'B1 - 3' → (B1, None, 3) ; 'F - 3TRI' → (F, trifolio, 3) ; 'f' → (F, None, None)."""
    m = re.fullmatch(r"\s*([A-G][12]?)\s*(?:-\s*(\d)\s*([A-Z]*))?\s*", texto.upper())
    if not m:
        return None, None, None
    try:
        metodo = MetodoReferencia(m.group(1))
    except ValueError:
        return None, None, None
    arranjo = lay["metodos"]["arranjos"].get(m.group(3) or "")
    return metodo, arranjo, int(m.group(2)) if m.group(2) else None


def _por_chave(texto: str, mapa: dict[str, Any]) -> Any:
    for chave, valor in mapa.items():
        if normalizar_texto(chave) in texto:
            return valor
    return None


def _forma_agrupamento(texto: str) -> int | None:
    for ref, dados in carregar("tabela_42_agrupamento")["valores"].items():
        forma = normalizar_texto(dados["forma"])
        if texto and (forma.startswith(texto[:30]) or texto.startswith(forma[:30])):
            return int(ref)
    return None


def _ler_linha_eletrica(ws, linha: int, cols: dict[str, list[int]], lay: dict[str, Any], onde: str,
                        pend: list[Pendencia], *, exige_metodo: bool) -> tuple[dict[str, Any], list[str]]:
    """Campos de LinhaEletrica presentes na linha; devolve (dados, faltando)."""
    dados: dict[str, Any] = {}
    faltando: list[str] = []

    def cel(campo):
        return f"{get_column_letter(cols[campo][0])}{linha}" if campo in cols else None

    def val(campo):
        return ws.cell(linha, cols[campo][0]).value if campo in cols else None

    comp = _numero(val("comprimento"))
    if comp is not None and comp > 0:
        dados["comprimento_m"] = comp
    elif exige_metodo:
        faltando.append("comprimento_m")
        pend.append(Pendencia(BLOQUEANTE, onde, "comprimento não informado", cel("comprimento"), "comprimento_m"))

    metodo = arranjo = None
    texto_metodo = val("metodo")
    if texto_metodo not in (None, ""):
        metodo, arranjo, _ = _metodo(str(texto_metodo), lay)
        if metodo is None:
            pend.append(Pendencia(BLOQUEANTE, onde, f"método '{texto_metodo}' não reconhecido", cel("metodo"),
                                  "metodo_referencia"))
    if metodo is not None:
        dados["metodo_referencia"] = metodo.value
        if arranjo:
            dados["arranjo"] = arranjo
        elif metodo in (MetodoReferencia.F, MetodoReferencia.G):
            pend.append(Pendencia(PREMISSA, onde, f"método {metodo.value} sem arranjo na planilha: adotado o "
                                                  "padrão do programa (trifólio)" if metodo == MetodoReferencia.F
                                  else f"método G exige arranjo espaçado: informe 'arranjo'", cel("metodo")))
            if metodo == MetodoReferencia.G:
                faltando.append("arranjo")
    elif exige_metodo:
        faltando.append("metodo_referencia")
        if texto_metodo in (None, ""):
            pend.append(Pendencia(BLOQUEANTE, onde, "método de instalação não informado", cel("metodo"),
                                  "metodo_referencia"))

    iso = _por_chave(_texto(val("isolacao")), lay["isolacoes"]) if val("isolacao") not in (None, "") else None
    if iso:
        dados["isolacao"] = iso
    tensao_iso = (_por_chave(_texto(val("tensao_isolamento")), lay["tensoes_isolamento"])
                  if val("tensao_isolamento") not in (None, "") else None)
    if tensao_iso:
        dados["tensao_isolamento"] = tensao_iso

    forma_txt = _texto(val("forma_agrupamento"))
    if forma_txt:
        forma = _forma_agrupamento(forma_txt)
        if forma is None:
            pend.append(Pendencia(BLOQUEANTE, onde, f"forma de agrupamento '{val('forma_agrupamento')}' não "
                                                    "corresponde a nenhuma referência da Tabela 42",
                                  cel("forma_agrupamento"), "forma_agrupamento"))
            faltando.append("forma_agrupamento")
        else:
            dados["forma_agrupamento"] = forma
    n_agr = _numero(val("circuitos_agrupados"))
    if n_agr is not None:
        dados["circuitos_agrupados"] = int(n_agr)
    temp = _numero(val("temperatura"))
    if temp is not None:
        dados["temperatura_ambiente_c"] = temp

    tipo_linha = _texto(val("tipo_linha"))
    subterranea = lay["tipos_linha"].get(tipo_linha) if tipo_linha else None
    if subterranea is not None and metodo is not None:
        if subterranea != (metodo == MetodoReferencia.D):
            faltando.append("linha_subterranea")
            pend.append(Pendencia(
                BLOQUEANTE, onde,
                f"tipo de linha '{val('tipo_linha')}' incoerente com o método {metodo.value}: linha subterrânea é "
                "método D (NBR 5410, Tabela 33). Informe linha_subterranea = false (mantém o método) ou "
                "metodo_referencia = 'D' com linha_subterranea = true", cel("tipo_linha"), "linha_subterranea"))
        elif subterranea:
            dados["linha_subterranea"] = True
    return dados, faltando


def _cargas(ws, linha: int, grupos, lay, onde: str, pend: list[Pendencia]) -> list[dict[str, Any]]:
    lin_unit = lay["linha_potencia_unitaria"]
    cargas = []
    for g, colunas in grupos:
        for col in colunas:
            qtd = _numero(ws.cell(linha, col).value)
            if not qtd:
                continue
            celula = f"{get_column_letter(col)}{linha}"
            unit = _numero(ws.cell(lin_unit, col).value)
            if not unit or unit <= 0:
                pend.append(Pendencia(BLOQUEANTE, onde, f"quantidade {qtd:g} sem potência unitária na linha "
                                                        f"{lin_unit} ({get_column_letter(col)}{lin_unit} vazia): "
                                                        "informe a potência ou apague a quantidade", celula,
                                      "cargas"))
                continue
            if qtd != int(qtd) or qtd < 0:
                pend.append(Pendencia(BLOQUEANTE, onde, f"quantidade {qtd:g} não é um número inteiro de cargas",
                                      celula, "cargas"))
                continue
            fp = g["fator_potencia"]
            potencia_w = unit * fp if g["unidade"] == "VA" else unit
            cargas.append({"descricao": f"{g['rotulo']} {unit:g} {g['unidade']} ({celula})", "tipo": g["tipo"],
                           "potencia_w": potencia_w, "fator_potencia": fp, "fator_potencia_presumido": True,
                           "quantidade": int(qtd)})
    return cargas


def _dispositivo(cargas: list[dict[str, Any]], polos: int, sistema: SistemaTensao | None, fd: float,
                 onde: str, pend: list[Pendencia]) -> dict[str, Any]:
    """Minidisjuntor (NBR NM 60898) até o maior da série; acima, caixa moldada — como a aba DISJUNTORES."""
    if not cargas or sistema is None:
        return {}
    s = composicao_vetorial(potencia_carga(Carga(**c)) for c in cargas).aparente_va * fd
    i_b = corrente_projeto(s, polos, sistema).valor
    serie, _ = serie_do_dispositivo(TipoDispositivo.DISJUNTOR_NBR_NM_60898, carregar("disjuntores"),
                                    carregar("dispositivos_protecao"))
    if i_b <= max(serie):
        return {}
    pend.append(Pendencia(PREMISSA, onde, f"I_b = {i_b:.1f} A acima do maior minidisjuntor da série "
                                          f"({max(serie):g} A): disjuntor em caixa moldada (NBR IEC 60947-2), como "
                                          "na aba DISJUNTORES. Sem o ajuste do disparo magnético, curto-circuito e "
                                          "choque ficam 'não verificado'"))
    return {"dispositivo": TipoDispositivo.DISJUNTOR_IEC_60947_2.value, "curva": None}


def _ler_calculados(ws, linha: int, cols: dict[str, list[int]]) -> tuple[dict[str, Any], dict[str, str]]:
    valores, celulas = {}, {}
    for campo, colunas in cols.items():
        if len(colunas) == 1:
            valores[campo] = ws.cell(linha, colunas[0]).value
            celulas[campo] = f"{get_column_letter(colunas[0])}{linha}"
        else:
            for f, col in zip(FASES, colunas):
                valores[f"{campo}_{f}"] = ws.cell(linha, col).value
                celulas[f"{campo}_{f}"] = f"{get_column_letter(col)}{linha}"
    return valores, celulas


def importar_quadro(caminho: str | Path, *, identificacao: str | None = None) -> Importacao:
    lay = layout()
    wb = openpyxl.load_workbook(caminho, data_only=True)
    nome_aba = next((n for n in wb.sheetnames if normalizar_texto(n) == normalizar_texto(lay["aba"])), None)
    if nome_aba is None:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", f"aba '{lay['aba']}' não encontrada")])
    ws = wb[nome_aba]
    merges = {(r.min_row, r.min_col): r.max_col for r in ws.merged_cells.ranges}
    pend: list[Pendencia] = []

    cols_in = _achar_colunas(ws, lay["campos_entrada"])
    cols_calc = _achar_colunas(ws, lay["campos_calculados"])
    grupos = _grupos_de_carga(ws, lay)
    if "fases" not in cols_in or not grupos:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", "cabeçalho não reconhecido (faltam FASES ou as "
                                                                "colunas de carga)")])

    # linha TOTAL e rodapé
    total = next((r for r in range(lay["primeira_linha_circuito"], ws.max_row + 1)
                  if _texto(ws.cell(r, 1).value) == lay["rotulo_total"]), None)
    if total is None:
        raise ErroImportacao([Pendencia(BLOQUEANTE, "planilha", "linha TOTAL não encontrada")])
    rodape, cel_rodape = {}, {}
    for r in range(total + 1, min(total + 12, ws.max_row) + 1):
        for c in range(1, ws.max_column + 1):
            t = _texto(ws.cell(r, c).value)
            if not t:
                continue
            for campo, rotulo in lay["rodape"].items():
                if campo not in rodape and t.startswith(normalizar_texto(rotulo)):
                    rodape[campo], cel_rodape[campo] = _valor_do_rotulo(ws, r, c, merges)
    cabecalho = {}
    for r in range(1, lay["linha_cabecalho"]):
        for c in range(1, ws.max_column + 1):
            t = _texto(ws.cell(r, c).value)
            for campo, rotulo in lay["cabecalho_quadro"].items():
                if t == normalizar_texto(rotulo):
                    v, _ = _valor_do_rotulo(ws, r, c, merges)
                    cabecalho[campo] = "" if v is None else str(v).strip()

    texto_sistema = str(rodape.get("sistema") or "").strip()
    try:
        sistema = SistemaTensao(texto_sistema)
    except ValueError:
        sistema = None
        problema = f"'{texto_sistema}' não reconhecido" if texto_sistema else "não informado"
        pend.append(Pendencia(BLOQUEANTE, "quadro", f"sistema de tensão {problema} (127/220, 220/380 ou 254/440)",
                              cel_rodape.get("sistema"), "sistema_tensao"))

    calculados: dict[str, dict[str, Any]] = {}
    celulas: dict[str, dict[str, str]] = {}
    circuitos: list[LinhaImportada] = []
    for r in range(lay["primeira_linha_circuito"], total):
        numero = _numero(ws.cell(r, 1).value)
        if numero is None:
            continue
        numero = int(numero)
        onde = f"circuito {numero}"
        pend_linha: list[Pendencia] = []
        cargas = _cargas(ws, r, grupos, lay, onde, pend_linha)
        fases = [f for f, col in zip(FASES, cols_in["fases"]) if ws.cell(r, col).value not in (None, "")]
        descricao = ws.cell(r, cols_in["descricao"][0]).value if "descricao" in cols_in else None
        descricao = str(descricao).strip() if descricao not in (None, "") else ""
        reserva = _texto(descricao) == lay["rotulo_reserva"]
        qtds = any(_numero(ws.cell(r, c).value) for _, cs in grupos for c in cs)
        if not cargas and not fases and not descricao and not qtds:
            continue    # linha vazia do formulário
        valores, cels = _ler_calculados(ws, r, cols_calc)
        calculados[str(numero)], celulas[str(numero)] = valores, cels

        dados: dict[str, Any] = {"numero": numero, "descricao": descricao or f"Circuito {numero}",
                                 "cargas": cargas, "reserva": reserva}
        faltando: list[str] = []
        if not fases:
            faltando += ["polos", "fases"]
            pend_linha.append(Pendencia(BLOQUEANTE, onde, "nenhuma fase marcada", campo="fases"))
        else:
            dados.update(polos=len(fases), fases=fases, tem_neutro=True)
            if len(fases) > 1:
                pend_linha.append(Pendencia(PREMISSA, onde, "circuito com neutro, como na descrição de cabos da "
                                                            "planilha (coluna S: '…+N…'); informe tem_neutro = false "
                                                            "se não houver"))
        if not cargas and not reserva and not any(p.campo == "cargas" for p in pend_linha):
            faltando.append("cargas")
            pend_linha.append(Pendencia(BLOQUEANTE, onde, "sem carga e não marcado como RESERVA", campo="cargas"))
        elif any(p.campo == "cargas" for p in pend_linha):
            faltando.append("cargas")

        fd = _numero(ws.cell(r, cols_in["fator_demanda"][0]).value) if "fator_demanda" in cols_in else None
        if fd is not None:
            if 0 < fd <= 1:
                dados["fator_demanda"] = fd
            else:
                faltando.append("fator_demanda")
                pend_linha.append(Pendencia(BLOQUEANTE, onde, f"fator de demanda {fd:g} fora de (0, 1]",
                                            campo="fator_demanda"))
        queda = _numero(ws.cell(r, cols_in["queda_admissivel"][0]).value) if "queda_admissivel" in cols_in else None
        if queda:
            dados["queda_admissivel_pct"] = queda

        precisa_linha = bool(cargas) or any(p.campo == "cargas" for p in pend_linha)
        dados_linha, falt_linha = _ler_linha_eletrica(ws, r, cols_in, lay, onde, pend_linha, exige_metodo=True)
        dados.update(dados_linha)
        faltando += falt_linha
        if "isolacao" not in dados and precisa_linha:
            pend_linha.append(Pendencia(PREMISSA, onde, "isolação não informada: PVC 450/750 V (premissa da planilha, "
                                                        "roteiro 7)"))
        if "polos" in dados and sistema is not None:
            dados.update(_dispositivo(cargas, dados["polos"], sistema, dados.get("fator_demanda", 1.0), onde,
                                      pend_linha))
        pend += pend_linha
        circuitos.append(LinhaImportada(numero, r, dados, sorted(set(faltando))))

    # alimentador: rodapé + entradas da linha TOTAL (agrupamento, tipo de linha, temperatura, isolação)
    pend_alim: list[Pendencia] = []
    cols_total = {k: v for k, v in cols_in.items() if k not in ("comprimento", "metodo", "queda_admissivel")}
    alim, alim_faltando = _ler_linha_eletrica(ws, total, cols_total, lay, "alimentador", pend_alim,
                                              exige_metodo=False)
    comp = _numero(rodape.get("comprimento"))
    if comp and comp > 0:
        alim["comprimento_m"] = comp
    else:
        alim_faltando.append("comprimento_m")
        pend_alim.append(Pendencia(BLOQUEANTE, "alimentador", "comprimento não informado",
                                   cel_rodape.get("comprimento"), "comprimento_m"))
    if rodape.get("metodo") not in (None, ""):
        metodo, arranjo, _ = _metodo(str(rodape["metodo"]), lay)
        if metodo is None:
            alim_faltando.append("metodo_referencia")
            pend_alim.append(Pendencia(BLOQUEANTE, "alimentador", f"método '{rodape['metodo']}' não reconhecido",
                                       cel_rodape.get("metodo"), "metodo_referencia"))
        else:
            alim["metodo_referencia"] = metodo.value
            if arranjo:
                alim["arranjo"] = arranjo
            elif metodo == MetodoReferencia.F:
                pend_alim.append(Pendencia(PREMISSA, "alimentador", "método F sem arranjo: adotado trifólio "
                                                                    "(padrão do programa)", cel_rodape.get("metodo")))
    else:
        alim_faltando.append("metodo_referencia")
        pend_alim.append(Pendencia(BLOQUEANTE, "alimentador", "método de instalação não informado",
                                   cel_rodape.get("metodo"), "metodo_referencia"))
    queda = _numero(rodape.get("queda_admissivel"))
    if queda:
        alim["queda_admissivel_pct"] = queda
    if "isolacao" not in alim:
        pend_alim.append(Pendencia(PREMISSA, "alimentador", "isolação não informada: EPR/XLPE 0,6/1 kV "
                                                            "(premissa da planilha, roteiro 7)"))
    if "linha_subterranea" in alim_faltando and alim.get("metodo_referencia") == "D":
        alim_faltando.remove("linha_subterranea")
        alim["linha_subterranea"] = True
    fases_total = [f for f, col in zip(FASES, cols_in["fases"]) if ws.cell(total, col).value not in (None, "")]
    if fases_total and len(fases_total) != 3:
        pend_alim.append(Pendencia(AVISO, "alimentador", f"a linha TOTAL marca {len(fases_total)} fase(s) "
                                                         f"({', '.join(fases_total)}): a planilha calcula o "
                                                         "alimentador com esse número de polos; o programa calcula "
                                                         "o alimentador do quadro como trifásico"))
    pend += pend_alim

    quadro: dict[str, Any] = {}
    fd_geral = _numero(rodape.get("fator_demanda_geral"))
    if fd_geral is not None:
        if 0 < fd_geral <= 1:
            quadro["fator_demanda_geral"] = fd_geral
        else:
            pend.append(Pendencia(BLOQUEANTE, "quadro", f"fator de demanda geral {fd_geral:g}: a planilha "
                                                        "multiplica a carga direto por ele (célula da carga "
                                                        "demandada); informe a fração entre 0 e 1",
                                  cel_rodape.get("fator_demanda_geral"), "fator_demanda_geral"))
    pend.append(Pendencia(PREMISSA, "quadro", "esquema de aterramento não está na planilha: TN-S (padrão do "
                                              "programa) — confirme; muda a verificação de choque"))
    pend.append(Pendencia(BLOQUEANTE, "projeto", "origem da instalação (NBR 5410, 6.2.7.1: A, B, C ou D) não está "
                                                 "na planilha; define o limite total de queda de tensão",
                          campo="origem_instalacao"))

    valores_total, cel_total = _ler_calculados(ws, total, cols_calc)
    calculados["TOTAL"], celulas["TOTAL"] = valores_total, cel_total
    calculados["RODAPE"], celulas["RODAPE"] = rodape, cel_rodape

    ident = identificacao or cabecalho.get("identificacao") or "QD"
    return Importacao(arquivo=str(caminho), identificacao=ident, local=cabecalho.get("local", ""),
                      sistema=sistema, circuitos=circuitos, alimentador=alim,
                      alimentador_faltando=sorted(set(alim_faltando)), quadro=quadro, pendencias=pend,
                      calculados=calculados, celulas=celulas)


def relatorio_importacao(imp: Importacao) -> str:
    """Texto curto para a CLI e para o relatório de validação."""
    linhas = [f"Planilha: {Path(imp.arquivo).name}",
              f"Quadro {imp.identificacao} — sistema {imp.sistema.value if imp.sistema else '?'} — "
              f"{sum(1 for c in imp.circuitos if not c.vazia)} circuito(s) lido(s)"]
    for nivel, titulo in ((BLOQUEANTE, "Pendências bloqueantes (o cálculo não roda sem elas)"),
                          (AVISO, "Avisos"), (PREMISSA, "Premissas adotadas (editáveis)")):
        itens = [p for p in imp.pendencias if p.nivel == nivel]
        if itens:
            linhas.append(f"\n{titulo}:")
            linhas += [f"  - {p.onde}{f' ({p.celula})' if p.celula else ''}: {p.texto}" for p in itens]
    return "\n".join(linhas)


__all__ = ["AVISO", "BLOQUEANTE", "ErroImportacao", "Importacao", "LinhaImportada", "PREMISSA", "Pendencia",
           "campos_faltando", "completar_linha", "importar_quadro", "layout", "relatorio_importacao",
           "sem_comentarios"]

sem_comentarios = _sem_comentarios
