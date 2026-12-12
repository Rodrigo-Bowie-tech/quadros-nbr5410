"""Cenários de teste reutilizados pelas fases (roteiro, seção 11)."""

from quadros.modelos import (Alimentador, ArranjoCabos, Carga, Circuito, Isolacao, MetodoReferencia, Quadro,
                             SistemaTensao, TensaoIsolamento, TipoCarga, TipoDispositivo)


def carga(desc, tipo, w, fp, qtd=1, eta=1.0, presumido=False, tensao=None):
    return Carga(descricao=desc, tipo=tipo, potencia_w=w, fator_potencia=fp, quantidade=qtd, rendimento=eta,
                 fator_potencia_presumido=presumido, tensao_nominal_v=tensao)


FLUORESCENTE = dict(desc="Luminária fluorescente 2x40W (reator)", tipo=TipoCarga.ILUMINACAO, w=80, fp=0.52)
LED = dict(desc="Luminária LED T8 2x18W", tipo=TipoCarga.ILUMINACAO, w=36, fp=0.94)
TUG = dict(desc="TUG", tipo=TipoCarga.TUG, w=100, fp=0.92, presumido=True)
SPLIT_24000 = dict(desc="Split 24000 BTU/h", tipo=TipoCarga.AR_CONDICIONADO, w=2150, fp=0.92, presumido=True)
CHUVEIRO = dict(desc="Chuveiro elétrico", tipo=TipoCarga.TUE, w=5500, fp=1.0)


def alimentador_11_1():
    """Alimentador do caso 11.1 / A.11: 150 m, método D, 2 circuitos em dutos a 0,25 m, XLPE."""
    return Alimentador(comprimento_m=150, metodo_referencia=MetodoReferencia.D, linha_subterranea=True,
                       circuitos_agrupados=2, espacamento_dutos_m="0.25", temperatura_ambiente_c=30,
                       queda_admissivel_pct=3.0, corrente_nominal_a=200)


def quadro_40_circuitos(sistema=SistemaTensao.V220_380) -> Quadro:
    """Caso 11.6: 40 circuitos variados.

    Ciclo de 8 tipos (iluminação fluorescente, LED, TUG, split bifásico, chuveiro bifásico, motor trifásico,
    misto fluorescente+LED, reserva) repetido 5 vezes. O circuito 40 é a reserva do último ciclo; o circuito
    39 (misto) e o 38 (motor) servem de sentinela para os defeitos 8.2/8.3 nas fases seguintes.
    """
    circuitos = []
    for n in range(1, 41):
        tipo = (n - 1) % 8
        comum = dict(numero=n, comprimento_m=10 + n, metodo_referencia=MetodoReferencia.B1,
                     forma_agrupamento=1, circuitos_agrupados=1 + (n % 6), temperatura_ambiente_c=30 + (n % 3) * 5)
        if tipo == 0:
            c = Circuito(descricao=f"Iluminação fluorescente {n}", polos=1, fases=["ABC"[n % 3]],
                         cargas=[carga(**FLUORESCENTE, qtd=6)], **comum)
        elif tipo == 1:
            c = Circuito(descricao=f"Iluminação LED {n}", polos=1, fases=["ABC"[n % 3]],
                         cargas=[carga(**LED, qtd=12)], **comum)
        elif tipo == 2:
            c = Circuito(descricao=f"TUG {n}", polos=1, fases=["ABC"[n % 3]], cargas=[carga(**TUG, qtd=8)], **comum)
        elif tipo == 3:
            c = Circuito(descricao=f"Split {n}", polos=2, fases=["A", "B"], tem_neutro=False,
                         cargas=[carga(**SPLIT_24000)], **comum)
        elif tipo == 4:
            c = Circuito(descricao=f"Chuveiro {n}", polos=2, fases=["B", "C"], tem_neutro=False,
                         cargas=[carga(**CHUVEIRO)], **comum)
        elif tipo == 5:
            c = Circuito(descricao=f"Motor 10 cv {n}", polos=3, fases=["A", "B", "C"], tem_neutro=False,
                         isolacao=Isolacao.EPR_XLPE, tensao_isolamento=TensaoIsolamento.KV0_6_1,
                         arranjo=ArranjoCabos.MULTIPOLAR,
                         cargas=[carga("Motor 10 cv", TipoCarga.MOTOR, 10 * 735.5, 0.85, eta=0.88)], **comum)
        elif tipo == 6:
            c = Circuito(descricao=f"Iluminação mista {n}", polos=1, fases=["ABC"[n % 3]],
                         cargas=[carga(**FLUORESCENTE, qtd=10), carga(**LED, qtd=10)], **comum)
        else:
            c = Circuito(descricao=f"Reserva {n}", polos=1, fases=["ABC"[n % 3]], reserva=True, **comum)
        circuitos.append(c)
    return Quadro(identificacao="QD-40", sistema_tensao=sistema, circuitos=circuitos,
                  alimentador=Alimentador(comprimento_m=30, metodo_referencia=MetodoReferencia.B1,
                                          dispositivo=TipoDispositivo.DISJUNTOR_IEC_60947_2))


def projeto_dois_niveis(sistema=SistemaTensao.V220_380, transformador=True, **config):
    """Fase 7: QGBT na origem (trafo 300 kVA, 4%, alimentador de 20 m) com dois circuitos terminais e o
    circuito 3 alimentando o QD-40 (30 m)."""
    from quadros.modelos import ConfiguracaoProjeto, OrigemInstalacao, Projeto, Transformador
    qd40 = quadro_40_circuitos(sistema).model_copy(update={"quadro_montante": "QGBT"})
    comum = dict(metodo_referencia=MetodoReferencia.B1, comprimento_m=25)
    qgbt = Quadro(identificacao="QGBT", sistema_tensao=sistema, circuitos=[
        Circuito(numero=1, descricao="Chuveiros", polos=2, fases=["A", "B"], tem_neutro=False,
                 cargas=[carga(**CHUVEIRO)], **comum),
        Circuito(numero=2, descricao="Iluminação externa", polos=1, fases=["C"], cargas=[carga(**LED, qtd=20)],
                 **comum),
        Circuito(numero=3, descricao="Alimentação QD-40", polos=3, fases=["A", "B", "C"], quadro_alimentado="QD-40",
                 isolacao=Isolacao.EPR_XLPE, tensao_isolamento=TensaoIsolamento.KV0_6_1,
                 metodo_referencia=MetodoReferencia.B1, comprimento_m=30),
    ], alimentador=Alimentador(comprimento_m=20, metodo_referencia=MetodoReferencia.B1))
    return Projeto(nome="Fase 7", origem_instalacao=OrigemInstalacao.A_TRAFO_PROPRIO,
                   transformador=Transformador(potencia_kva=300, impedancia_pct=4.5) if transformador else None,
                   configuracao=ConfiguracaoProjeto(**config), quadros=[qd40, qgbt])
