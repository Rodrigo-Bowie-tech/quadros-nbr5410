"""Entidades de entrada do programa (pydantic v2).

Seguem a seção 4 do roteiro, com os acréscimos que o Anexo A e a interligação de quadros exigem:
- `Projeto` reúne vários quadros e valida a árvore de alimentação (montante → jusante);
- `Circuito.quadro_alimentado` liga um circuito ao quadro que ele alimenta;
- dispositivo de proteção, curva, regulagem I_r, arranjo dos cabos, reatância de catálogo,
  profundidade e espaçamento de dutos enterrados, PE enfeixado ou não;
- `Transformador` para o cálculo da corrente de curto-circuito (Anexo A, A.7.3).

Nenhuma constante normativa mora aqui: os modelos só validam forma e coerência da entrada.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, use_enum_values=False)


# --------------------------------------------------------------------------------------
# Enumerações
# --------------------------------------------------------------------------------------

class SistemaTensao(str, Enum):
    V127_220 = "127/220"
    V220_380 = "220/380"
    V254_440 = "254/440"

    @property
    def tensao_fase(self) -> float:
        return float(self.value.split("/")[0])

    @property
    def tensao_linha(self) -> float:
        return float(self.value.split("/")[1])


class MetodoReferencia(str, Enum):
    A1 = "A1"
    A2 = "A2"
    B1 = "B1"
    B2 = "B2"
    C = "C"
    D = "D"
    E = "E"
    F = "F"
    G = "G"


class Isolacao(str, Enum):
    PVC = "PVC"            # 70 °C
    EPR_XLPE = "EPR/XLPE"  # 90 °C


class TensaoIsolamento(str, Enum):
    V450_750 = "450/750V"
    KV0_6_1 = "0,6/1kV"


class TipoCarga(str, Enum):
    ILUMINACAO = "iluminacao"
    TUG = "tug"
    TUE = "tue"
    AR_CONDICIONADO = "ar_condicionado"
    MOTOR = "motor"
    QUADRO = "quadro"
    RESERVA = "reserva"


class ArranjoCabos(str, Enum):
    """Disposição física; define a coluna F/G da tabela de ampacidade e a reatância padrão."""
    MULTIPOLAR = "multipolar"
    TRIFOLIO = "trifolio"
    JUSTAPOSTOS_PLANO = "justapostos_plano"
    ESPACADOS_HORIZONTAL = "espacados_horizontal"
    ESPACADOS_VERTICAL = "espacados_vertical"


class TipoDispositivo(str, Enum):
    DISJUNTOR_NBR_NM_60898 = "disjuntor_nbr_nm_60898"
    DISJUNTOR_IEC_60947_2 = "disjuntor_iec_60947_2"
    FUSIVEL_GG = "fusivel_gg"


class CurvaDisparo(str, Enum):
    B = "B"
    C = "C"
    D = "D"


class OrigemInstalacao(str, Enum):
    """Alíneas de 6.2.7.1 — definem o limite total de queda de tensão."""
    A_TRAFO_PROPRIO = "A"
    B_TRAFO_DISTRIBUIDORA = "B"
    C_PONTO_ENTREGA_BT = "C"
    D_GERADOR_PROPRIO = "D"


class EsquemaAterramento(str, Enum):
    TN_S = "TN-S"
    TN_C_S = "TN-C-S"
    TN_C = "TN-C"
    TT = "TT"
    IT = "IT"


class SituacaoChoque(str, Enum):
    """Situações 1 e 2 do anexo C da NBR 5410 (Tabela 25)."""
    SITUACAO_1 = "situacao_1"
    SITUACAO_2 = "situacao_2"


Fase = Literal["A", "B", "C"]


# --------------------------------------------------------------------------------------
# Cargas e circuitos
# --------------------------------------------------------------------------------------

class Carga(Base):
    descricao: str = Field(min_length=1)
    tipo: TipoCarga
    potencia_w: float = Field(gt=0, description="Potência ativa (W). Para motor: potência no eixo.")
    fator_potencia: float = Field(default=0.92, gt=0, le=1)
    fator_potencia_presumido: bool = Field(
        default=True, description="True se o FP não veio de dado do equipamento (vai como premissa no relatório).")
    rendimento: float = Field(default=1.0, gt=0, le=1)
    quantidade: int = Field(default=1, ge=1)
    tensao_nominal_v: float | None = Field(default=None, gt=0)


class LinhaEletrica(Base):
    """Campos comuns a circuito terminal e alimentador: como o cabo está instalado."""
    comprimento_m: float = Field(gt=0)
    metodo_referencia: MetodoReferencia
    isolacao: Isolacao
    tensao_isolamento: TensaoIsolamento
    arranjo: ArranjoCabos = ArranjoCabos.TRIFOLIO
    reatancia_ohm_km: float | None = Field(
        default=None, gt=0, description="X_L de catálogo; se vazio, usa o padrão do arranjo.")
    linha_subterranea: bool = False
    temperatura_ambiente_c: float = 30
    forma_agrupamento: int = Field(default=1, ge=1, le=5, description="Referência 1 a 5 da Tabela 42")
    circuitos_agrupados: int = Field(default=1, ge=1)
    diretamente_enterrado: bool = Field(
        default=False, description="Método D sem eletroduto (Tabela 44); False = em eletroduto enterrado (Tabela 45)")
    dutos_enterrados: Literal["um_circuito_por_duto", "um_condutor_por_duto"] = Field(
        default="um_circuito_por_duto",
        description="Tabela 45: cada circuito (cabo multipolar ou trifólio) num duto, ou cada condutor num duto")
    espacamento_dutos_m: Literal["nulo", "0.25", "0.5", "1.0"] | None = Field(
        default=None, description="Tabela 45 (eletrodutos enterrados)")
    espacamento_cabos_enterrados: Literal["nula", "um_diametro", "0.125", "0.25", "0.5"] | None = Field(
        default=None, description="Tabela 44 (cabos diretamente enterrados)")
    profundidade_m: float | None = Field(default=None, gt=0)
    resistividade_termica_solo_kmw: float | None = Field(default=None, gt=0)
    condutores_paralelo: int = Field(default=1, ge=1)
    arranjo_simetrico_confirmado: bool = Field(
        default=False, description="Obrigatório para condutores em paralelo (Anexo A, A.4.4 e A.6.3)")
    tdh_terceira_harmonica_pct: float = Field(default=0.0, ge=0, le=100)
    pe_enfeixado: bool = Field(default=True, description="PE no mesmo cabo/conduto das fases")
    pe_protecao_mecanica: bool | None = Field(
        default=None, description="PE fora do conduto das fases: tem proteção mecânica? (6.4.3.1.4)")
    permitir_neutro_reduzido: bool = Field(
        default=True, description="Projetista declara circuito equilibrado e neutro protegido (6.2.6.2.6)")
    eletroduto_diametro_interno_mm: float | None = Field(
        default=None, gt=0, description="Diâmetro interno real do eletroduto (não a designação comercial)")
    eletroduto_trecho_max_m: float | None = Field(
        default=None, gt=0, description="Maior trecho contínuo de eletroduto entre caixas")
    eletroduto_curvas_90: int | None = Field(default=None, ge=0, description="Curvas de 90° nesse trecho")
    eletroduto_area_externa: bool = Field(default=False, description="Linha em área externa à edificação")
    raio_curvatura_disponivel_mm: float | None = Field(default=None, gt=0)
    diametro_externo_cabos_mm: dict[str, float] | None = Field(
        default=None, description="Ø externo de catálogo por seção (chave '2.5', '185'...); substitui o padrão")
    dispositivo: TipoDispositivo = TipoDispositivo.DISJUNTOR_NBR_NM_60898
    curva: CurvaDisparo | None = CurvaDisparo.C
    corrente_nominal_a: float | None = Field(
        default=None, gt=0, description="I_n imposta pelo usuário; se vazio, o programa seleciona")
    corrente_regulagem_a: float | None = Field(default=None, gt=0, description="I_r da unidade térmica ajustável")
    disparo_magnetico_multiplo: float | None = Field(
        default=None, gt=0, description="Ajuste do disparo magnético (× I_n) em disjuntor de caixa moldada")
    tempo_atuacao_s: float | None = Field(
        default=None, gt=0, le=5, description="Tempo de atuação da proteção para a I_cc máxima (verificação térmica)")

    @model_validator(mode="after")
    def _coerencia_linha(self):
        if self.condutores_paralelo > 1 and not self.arranjo_simetrico_confirmado:
            raise ValueError(
                "condutores em paralelo exigem confirmação de arranjo simétrico "
                "(arranjo_simetrico_confirmado = True) — Anexo A, A.4.4 e A.6.3")
        if self.metodo_referencia == MetodoReferencia.D and not self.linha_subterranea:
            raise ValueError("método de referência D é linha subterrânea: marque linha_subterranea = True")
        if self.linha_subterranea and self.metodo_referencia != MetodoReferencia.D:
            raise ValueError("linha subterrânea deve usar o método de referência D")
        if self.metodo_referencia == MetodoReferencia.G and self.arranjo not in (
                ArranjoCabos.ESPACADOS_HORIZONTAL, ArranjoCabos.ESPACADOS_VERTICAL):
            raise ValueError("método G exige arranjo espaçado (horizontal ou vertical)")
        if self.metodo_referencia == MetodoReferencia.E and self.arranjo != ArranjoCabos.MULTIPOLAR:
            raise ValueError("método E é de cabo multipolar: use arranjo = multipolar (unipolares ao ar livre → F)")
        if self.metodo_referencia == MetodoReferencia.F and self.arranjo not in (
                ArranjoCabos.TRIFOLIO, ArranjoCabos.JUSTAPOSTOS_PLANO):
            raise ValueError("método F é de cabos unipolares em trifólio ou justapostos (espaçados → G)")
        if self.diretamente_enterrado and not self.linha_subterranea:
            raise ValueError("diretamente_enterrado exige linha subterrânea (método D)")
        if self.dispositivo == TipoDispositivo.DISJUNTOR_NBR_NM_60898 and self.curva is None:
            raise ValueError("disjuntor NBR NM 60898 exige a curva de disparo (B, C ou D)")
        if self.dispositivo != TipoDispositivo.DISJUNTOR_IEC_60947_2 and self.corrente_regulagem_a is not None:
            raise ValueError("regulagem I_r só existe em disjuntor com unidade térmica ajustável (IEC 60947-2)")
        if (self.corrente_regulagem_a is not None and self.corrente_nominal_a is not None
                and self.corrente_regulagem_a > self.corrente_nominal_a):
            raise ValueError("I_r não pode superar I_n")
        return self


class Circuito(LinhaEletrica):
    numero: int = Field(ge=1)
    descricao: str = Field(min_length=1)
    cargas: list[Carga] = Field(default_factory=list)
    polos: Literal[1, 2, 3]
    fases: list[Fase]
    tem_neutro: bool = True
    fator_demanda: float = Field(default=1.0, gt=0, le=1)
    isolacao: Isolacao = Isolacao.PVC
    tensao_isolamento: TensaoIsolamento = TensaoIsolamento.V450_750
    queda_admissivel_pct: float = Field(
        default=4.0, gt=0, description="Critério de projeto; o limite normativo de 4% é verificado à parte")
    quadro_alimentado: str | None = Field(
        default=None, description="Identificação do quadro que este circuito alimenta (interligação)")
    reserva: bool = False

    @field_validator("fases")
    @classmethod
    def _fases_distintas(cls, v):
        if len(set(v)) != len(v):
            raise ValueError("fase repetida no circuito")
        return v

    @model_validator(mode="after")
    def _coerencia_circuito(self):
        if len(self.fases) != self.polos:
            raise ValueError(f"circuito {self.numero}: {self.polos} polo(s) mas {len(self.fases)} fase(s) marcada(s)")
        if self.polos == 1 and not self.tem_neutro:
            raise ValueError(f"circuito {self.numero}: circuito de 1 polo exige neutro (F+N)")
        tem_carga_quadro = any(c.tipo == TipoCarga.QUADRO for c in self.cargas)
        if self.quadro_alimentado and self.cargas:
            raise ValueError(f"circuito {self.numero}: circuito que alimenta quadro tira a carga do quadro "
                             "a jusante; não informe cargas avulsas")
        if tem_carga_quadro and not self.quadro_alimentado:
            raise ValueError(f"circuito {self.numero}: carga do tipo 'quadro' exige quadro_alimentado")
        if not self.cargas and not self.quadro_alimentado and not self.reserva:
            raise ValueError(f"circuito {self.numero}: sem cargas — marque reserva = True ou informe as cargas")
        return self


class Alimentador(LinhaEletrica):
    isolacao: Isolacao = Isolacao.EPR_XLPE
    tensao_isolamento: TensaoIsolamento = TensaoIsolamento.KV0_6_1
    queda_admissivel_pct: float = Field(default=2.0, gt=0)
    dispositivo: TipoDispositivo = TipoDispositivo.DISJUNTOR_IEC_60947_2
    curva: CurvaDisparo | None = None
    icc_presumida_ka: float | None = Field(
        default=None, gt=0, description="Corrente de curto no início do alimentador, se conhecida")
    impedancia_montante_ohm: tuple[float, float] | None = Field(
        default=None, description="(R, X) da fonte até o início deste alimentador, se conhecida")


class Transformador(Base):
    potencia_kva: float = Field(gt=0)
    impedancia_pct: float = Field(gt=0, lt=100)
    perdas_cobre_w: float | None = Field(default=None, gt=0)


# --------------------------------------------------------------------------------------
# Quadro e projeto
# --------------------------------------------------------------------------------------

class Quadro(Base):
    identificacao: str = Field(min_length=1, description="Código único, ex.: QGBT, QD-01")
    local: str = ""
    sistema_tensao: SistemaTensao
    esquema_aterramento: EsquemaAterramento = EsquemaAterramento.TN_S
    circuitos: list[Circuito] = Field(default_factory=list)
    alimentador: Alimentador
    fator_demanda_geral: float = Field(default=1.0, gt=0, le=1)
    fator_diversidade: float = Field(default=1.0, ge=1, description="Entre grupos de cargas (Anexo A, A.2.4)")
    reserva_va_por_circuito: float = Field(default=1000, ge=0)
    reserva_va_total: float | None = Field(
        default=None, ge=0, description="Carga reserva global do quadro (VA), como no rodapé das planilhas; se "
                                        "informada, substitui n.º de circuitos reserva × reserva por circuito")
    quadro_montante: str | None = Field(default=None, description="Quadro que alimenta este; None = origem")
    queda_acumulada_montante_pct: float | None = Field(
        default=None, ge=0, description="Só para quadro raiz alimentado por instalação fora do projeto")

    @model_validator(mode="after")
    def _circuitos_unicos(self):
        numeros = [c.numero for c in self.circuitos]
        repetidos = sorted({n for n in numeros if numeros.count(n) > 1})
        if repetidos:
            raise ValueError(f"quadro {self.identificacao}: número de circuito repetido {repetidos}")
        if self.quadro_montante == self.identificacao:
            raise ValueError(f"quadro {self.identificacao} não pode alimentar a si mesmo")
        return self


class ConfiguracaoProjeto(Base):
    """Premissas de projeto (roteiro, seção 7). Editáveis; não são regra normativa."""
    queda_max_alimentador_pct: float = 2.0
    queda_max_circuito_pct: float = 4.0
    taxa_ocupacao_projeto_pct: float | None = Field(default=None, gt=0, le=53)
    desequilibrio_max_pct: float = 10.0
    aplicar_piso_disjuntor_por_tipo: bool = False
    piso_disjuntor_a: dict[TipoCarga, float] = Field(
        default_factory=lambda: {TipoCarga.ILUMINACAO: 16, TipoCarga.TUG: 20, TipoCarga.AR_CONDICIONADO: 25})
    usar_temperatura_real_na_queda: bool = Field(
        default=False, description="Anexo A, A.3.2 — deixa de ser conservador; desligado por padrão")
    aplicar_correcao_profundidade: bool = Field(
        default=False, description="FCP: regra prática, não normativa (relatório de extração, item 8)")
    situacao_choque: SituacaoChoque = SituacaoChoque.SITUACAO_1
    fca_minimo_aviso: float = Field(default=0.6, gt=0, le=1, description="Roteiro 9: FCA abaixo disso → revisar arranjo")
    folga_piso_disjuntor_aviso_pct: float = Field(
        default=25.0, ge=0, description="Roteiro 9: piso de disjuntor forçou I_n acima de I_b em mais que isso")
    barramento_configuracao: Literal["1_nua", "1_pintada", "2_nuas", "2_pintadas", "3_nuas", "3_pintadas",
                                     "4_nuas", "4_pintadas"] = Field(
        default="1_nua", description="Barras por fase e acabamento usados na seleção do barramento (catálogo)")
    corrente_alimentador: Literal["fase_mais_carregada", "equilibrada"] = Field(
        default="fase_mais_carregada",
        description="I_b do alimentador: pela fase mais carregada (padrão) ou S/(√3·V) como na planilha (roteiro 6.11)")
    corrente_queda: Literal["projeto", "nominal"] = Field(
        default="projeto", description="Corrente usada na queda de tensão: I_b (padrão) ou I_n (roteiro 11.2)")
    margem_queda_aviso_pct: float = Field(
        default=10.0, ge=0, lt=100, description="Roteiro 9: ΔV% entre (100 − x)% e 100% do limite → sem margem")
    piso_reativo_aviso_fracao: float = Field(
        default=0.7, gt=0, le=1, description="Anexo A, A.4.3/A.10: piso reativo acima dessa fração do limite → AVISO")
    tolerancia_tensao_carga_pct: float = Field(
        default=5.0, ge=0, description="Diferença aceita entre a tensão nominal da carga e a do circuito")


class Projeto(Base):
    nome: str = Field(min_length=1)
    origem_instalacao: OrigemInstalacao
    transformador: Transformador | None = None
    configuracao: ConfiguracaoProjeto = Field(default_factory=ConfiguracaoProjeto)
    quadros: list[Quadro] = Field(min_length=1)

    @model_validator(mode="after")
    def _arvore_valida(self):
        ids = [q.identificacao for q in self.quadros]
        repetidos = sorted({i for i in ids if ids.count(i) > 1})
        if repetidos:
            raise ValueError(f"identificação de quadro repetida: {repetidos}")
        por_id = {q.identificacao: q for q in self.quadros}
        for q in self.quadros:
            if q.quadro_montante is not None and q.quadro_montante not in por_id:
                raise ValueError(f"quadro {q.identificacao}: quadro montante '{q.quadro_montante}' não existe")
            if q.quadro_montante is not None and q.queda_acumulada_montante_pct is not None:
                raise ValueError(f"quadro {q.identificacao}: a queda a montante de um quadro interno é "
                                 "calculada pelo programa; não informe queda_acumulada_montante_pct")
        # ciclos
        for q in self.quadros:
            visitados, atual = set(), q
            while atual.quadro_montante is not None:
                if atual.identificacao in visitados:
                    raise ValueError(f"ciclo na alimentação dos quadros envolvendo {sorted(visitados)}")
                visitados.add(atual.identificacao)
                atual = por_id[atual.quadro_montante]
        # circuito que alimenta quadro ↔ quadro_montante
        alimentados: dict[str, tuple[str, int]] = {}
        for q in self.quadros:
            for c in q.circuitos:
                if c.quadro_alimentado is None:
                    continue
                if c.quadro_alimentado not in por_id:
                    raise ValueError(f"quadro {q.identificacao}, circuito {c.numero}: alimenta "
                                     f"'{c.quadro_alimentado}', que não existe")
                if c.quadro_alimentado in alimentados:
                    origem = alimentados[c.quadro_alimentado]
                    raise ValueError(f"quadro {c.quadro_alimentado} alimentado por dois circuitos "
                                     f"({origem[0]}/{origem[1]} e {q.identificacao}/{c.numero})")
                alimentados[c.quadro_alimentado] = (q.identificacao, c.numero)
                jusante = por_id[c.quadro_alimentado]
                if jusante.quadro_montante != q.identificacao:
                    raise ValueError(f"quadro {jusante.identificacao}: alimentado pelo circuito {c.numero} de "
                                     f"{q.identificacao}, mas quadro_montante = {jusante.quadro_montante!r}")
                if jusante.sistema_tensao != q.sistema_tensao:
                    raise ValueError(f"quadro {jusante.identificacao}: sistema {jusante.sistema_tensao.value} "
                                     f"diferente do montante {q.identificacao} ({q.sistema_tensao.value}) "
                                     "sem transformador intermediário")
        for q in self.quadros:
            if q.quadro_montante is not None and q.identificacao not in alimentados:
                raise ValueError(f"quadro {q.identificacao}: tem quadro_montante = {q.quadro_montante!r} mas "
                                 "nenhum circuito desse quadro o alimenta (use quadro_alimentado)")
        return self

    def quadro(self, identificacao: str) -> Quadro:
        for q in self.quadros:
            if q.identificacao == identificacao:
                return q
        raise KeyError(identificacao)

    def ordem_de_calculo(self) -> list[str]:
        """Quadros do mais a jusante para a origem: a carga de cada um sobe para o montante."""
        profundidade = {}
        for q in self.quadros:
            n, atual = 0, q
            while atual.quadro_montante is not None:
                n += 1
                atual = self.quadro(atual.quadro_montante)
            profundidade[q.identificacao] = n
        return sorted(profundidade, key=lambda i: (-profundidade[i], i))

    def raizes(self) -> list[str]:
        return [q.identificacao for q in self.quadros if q.quadro_montante is None]
