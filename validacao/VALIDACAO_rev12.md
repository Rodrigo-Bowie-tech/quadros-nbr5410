# Validação número a número — QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx

Roteiro, Fase 9: o quadro da planilha calculado pelo programa, com cada divergência explicada pelo item da seção 8 do roteiro.

## Resumo

| Situação | Quantidade |
|---|---:|
| ✔ igual | 38 |
| ≠ diverge | 6 |
| ✖ erro na planilha | 44 |
| + só no programa | 3 |
| — não comparável | 3 |

- **igual**: mesmo número, dentro do arredondamento da planilha.
- **diverge**: os dois calcularam e o número é outro; a explicação diz por quê.
- **erro na planilha**: a célula tem erro (#N/D, #NOME?, #VALOR!) ou texto no lugar do número.
- **só no programa**: a planilha não calcula essa grandeza.
- **não comparável**: falta à planilha o dado de entrada; o programa não presume.

## Dados que a planilha não traz

Resoluções explícitas usadas nesta validação (arquivo de resoluções):

- Origem da instalação: **A**. A planilha não informa a origem. 'A' (transformador próprio) dá o limite total de 7% de 6.2.7.1, o mesmo número que a planilha usa como queda admissível do circuito 1.
- Circuito 1: `linha_subterranea` = **False**. A planilha marca SUBTERRÂNEA com o método B1. Mantido o método (é com a coluna B1-3 que a própria planilha procura a seção); a linha passa a ser não subterrânea e os 20 °C passam a ser temperatura do ar.

Circuitos que ficam sem dimensionamento por falta de dado na planilha (o programa não presume):

- Circuito 2: falta comprimento_m, metodo_referencia
- Circuito 3: falta comprimento_m, metodo_referencia
- Circuito 4: falta cargas, comprimento_m, metodo_referencia
- Circuito 98: falta cargas, comprimento_m, metodo_referencia
- Circuito 99: falta cargas, comprimento_m, metodo_referencia
- Circuito 100: falta cargas, comprimento_m, metodo_referencia

Premissas e avisos da importação:

- circuito 1: circuito com neutro, como na descrição de cabos da planilha (coluna S: '…+N…'); informe tem_neutro = false se não houver
- circuito 1: I_b = 797.8 A acima do maior minidisjuntor da série (125 A): disjuntor em caixa moldada (NBR IEC 60947-2), como na aba DISJUNTORES. Sem o ajuste do disparo magnético, curto-circuito e choque ficam 'não verificado'
- circuito 2: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- circuito 2: I_b = 157.5 A acima do maior minidisjuntor da série (125 A): disjuntor em caixa moldada (NBR IEC 60947-2), como na aba DISJUNTORES. Sem o ajuste do disparo magnético, curto-circuito e choque ficam 'não verificado'
- circuito 3: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- circuito 3: I_b = 236.2 A acima do maior minidisjuntor da série (125 A): disjuntor em caixa moldada (NBR IEC 60947-2), como na aba DISJUNTORES. Sem o ajuste do disparo magnético, curto-circuito e choque ficam 'não verificado'
- circuito 4: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- circuito 98: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- circuito 99: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- circuito 100: isolação não informada: PVC 450/750 V (premissa da planilha, roteiro 7)
- alimentador (BI108): método F sem arranjo: adotado trifólio (padrão do programa)
- alimentador: isolação não informada: EPR/XLPE 0,6/1 kV (premissa da planilha, roteiro 7)
- alimentador: a linha TOTAL marca 2 fase(s) (A, B): a planilha calcula o alimentador com esse número de polos; o programa calcula o alimentador do quadro como trifásico
- quadro: esquema de aterramento não está na planilha: TN-S (padrão do programa) — confirme; muda a verificação de choque

## Comparação

### Circuito 1

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Potência ativa | AP5 | 304.000 W | 304.000 W | ✔ igual | a planilha soma W e VA na mesma coluna (QUADROS em VA entra como W); igual porque o FP dessas cargas é 1 |
| Fator de potência | AQ5 | 1 | 1 | ✔ igual | mesmo FP porque a importação usa o FP por grupo de colunas da própria planilha (premissa): a grade não identifica o equipamento. O programa aceita o FP de cada carga e compõe P e Q (8.6) |
| Potência aparente | AR5 | 304.000 VA | 304.000 VA | ✔ igual | a planilha arredonda S para VA inteiro (AR = ROUND(AP/AQ, 0)) |
| Tensão | BE5 | 220 V | 220 V | ✔ igual |  |
| Corrente de projeto I_b | BF5 | 797,90 A | 797,79 A | ≠ diverge | a planilha divide por 381 fixo; o programa por 381,05 (√3 × 220 V do sistema 127/220): diferença de 0,013% neste sistema, mas em outro sistema o divisor fixo erra a corrente (8.4); a planilha arredonda a corrente para 0,1 A |
| Polos | BH5 | 3 | 3 | ✔ igual |  |
| Disjuntor I_n | BI5 | 800 A | 800 A | ✔ igual | disjuntor em caixa moldada pela série da aba DISJUNTORES |
| Carga na fase A | BM5 | 101.333 VA | 101.333 VA | ✔ igual |  |
| Carga na fase B | BN5 | 101.333 VA | 101.333 VA | ✔ igual |  |
| Carga na fase C | BO5 | 101.333 VA | 101.333 VA | ✔ igual |  |
| Fator de agrupamento FCA | BA5 | 1 | 1 | ✔ igual |  |
| Fator de temperatura FCT | BD5 | 1 | 1,120 | ≠ diverge | a planilha leu a temperatura na tabela de linhas subterrâneas (tipo de linha SUBTERRÂNEA) com o método B1; com a incoerência resolvida (linha_subterranea = false), o programa usa a Tabela 40 para ar ambiente a 20 °C |
| Corrente corrigida / I_tabela | BG5 | 797,90 A | 714,29 A | ≠ diverge | a planilha corrige a corrente de projeto (BG = I_b × FD / (FCT × FCA)) e depois não usa o valor na escolha da seção (8.1); o programa corrige I_n: I_tabela = I_n / (FCT × FCA × FCN) e entra com ela na tabela (8.1, 8.5) |
| Seção por capacidade de condução | BP5 | 1.000 mm² | nenhuma seção comercial atende | ≠ diverge | a planilha procura I_n = 800 A sem correção na coluna B1-3 (reproduzido: 1.000 mm²); o programa procura I_tabela = 714,3 A (8.1) e nenhuma seção comercial até 630 mm² atende (regra 6 do roteiro: a planilha vai a 1000 mm², que não é seção comercial usual): ERRO com sugestão de condutores em paralelo |
| Seção calculada pela queda (fórmula da planilha) | BU5 | 247,56 mm² | 247,56 mm² | ✔ igual | o programa reproduz a fórmula da planilha: s = 100 × k × L × I_corrigida × ρ / (ΔV% × V), ρ = 1/58 a 20 °C, sem reatância nem cos φ, com a corrente corrigida (BG) e o limite de 7% da coluna QUEDA ADMISSÍVEL (8.7) |
| Seção por queda de tensão | BQ5 | 300 mm² | 630 mm² | ≠ diverge | o programa usa a fórmula completa (R_ca na temperatura de operação, X_L, cos φ e sen φ) e o limite que vale, 4,00% (critério de projeto: o menor entre os 7% da coluna QUEDA ADMISSÍVEL e a premissa de 4% para circuitos do roteiro 7); com o mesmo limite da planilha (7%), a fórmula completa daria 400 mm²; a planilha aceita mais que 4% num circuito terminal; a NBR 5410 (6.2.7.2) não |
| Seção adotada | BR5 | `#NAME?` | nenhuma seção comercial atende | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). o programa não adota seção: há ERRO no dimensionamento (ver mensagens) |

### Circuito 2

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Potência ativa | AP6 | 20.000 W | 20.000 W | ✔ igual | a planilha soma W e VA na mesma coluna (QUADROS em VA entra como W); igual porque o FP dessas cargas é 1 |
| Fator de potência | AQ6 | 1 | 1 | ✔ igual | mesmo FP porque a importação usa o FP por grupo de colunas da própria planilha (premissa): a grade não identifica o equipamento. O programa aceita o FP de cada carga e compõe P e Q (8.6) |
| Potência aparente | AR6 | 20.000 VA | 20.000 VA | ✔ igual | a planilha arredonda S para VA inteiro (AR = ROUND(AP/AQ, 0)) |
| Tensão | BE6 | 127 V | 127 V | ✔ igual |  |
| Corrente de projeto I_b | BF6 | 157,50 A | 157,48 A | ✔ igual | a planilha divide por 127 fixo; o programa por 127,00 (127 V do sistema 127/220): diferença de 0,000% neste sistema, mas em outro sistema o divisor fixo erra a corrente (8.4); a planilha arredonda a corrente para 0,1 A |
| Polos | BH6 | 1 | 1 | ✔ igual |  |
| Disjuntor I_n | BI6 | 175 A | 175 A | ✔ igual | disjuntor em caixa moldada pela série da aba DISJUNTORES |
| Carga na fase A | BM6 | 20.000 VA | 20.000 VA | ✔ igual |  |
| Fator de agrupamento FCA | BA6 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C4:N8, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD6 | 1 | vazio | — não comparável | faltam na planilha: comprimento_m, metodo_referencia |
| Corrente corrigida / I_tabela | BG6 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP6 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ6 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: comprimento_m, metodo_referencia |
| Seção adotada | BR6 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: comprimento_m, metodo_referencia |

### Circuito 3

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Potência ativa | AP7 | 30.000 W | 30.000 W | ✔ igual | a planilha soma W e VA na mesma coluna (QUADROS em VA entra como W); igual porque o FP dessas cargas é 1 |
| Fator de potência | AQ7 | 1 | 1 | ✔ igual | mesmo FP porque a importação usa o FP por grupo de colunas da própria planilha (premissa): a grade não identifica o equipamento. O programa aceita o FP de cada carga e compõe P e Q (8.6) |
| Potência aparente | AR7 | 30.000 VA | 30.000 VA | ✔ igual | a planilha arredonda S para VA inteiro (AR = ROUND(AP/AQ, 0)) |
| Tensão | BE7 | 127 V | 127 V | ✔ igual |  |
| Corrente de projeto I_b | BF7 | 236,20 A | 236,22 A | ✔ igual | a planilha divide por 127 fixo; o programa por 127,00 (127 V do sistema 127/220): diferença de 0,000% neste sistema, mas em outro sistema o divisor fixo erra a corrente (8.4); a planilha arredonda a corrente para 0,1 A |
| Polos | BH7 | 1 | 1 | ✔ igual |  |
| Disjuntor I_n | BI7 | 250 A | 250 A | ✔ igual | disjuntor em caixa moldada pela série da aba DISJUNTORES |
| Carga na fase A | BM7 | 30.000 VA | 30.000 VA | ✔ igual |  |
| Fator de agrupamento FCA | BA7 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C5:N9, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD7 | 1 | vazio | — não comparável | faltam na planilha: comprimento_m, metodo_referencia |
| Corrente corrigida / I_tabela | BG7 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP7 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ7 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: comprimento_m, metodo_referencia |
| Seção adotada | BR7 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: comprimento_m, metodo_referencia |

### Circuito 4

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Polos | BH8 | 1 | 1 | ✔ igual |  |
| Carga na fase A | BM8 | `#VALUE!` | vazio | ✖ erro na planilha | fase marcada com circuito sem potência: a planilha divide texto vazio e dá #VALOR!, que contamina o total da fase; o programa conta 0 |
| Fator de agrupamento FCA | BA8 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C6:N10, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD8 | 1 | vazio | — não comparável | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Corrente corrigida / I_tabela | BG8 | `#VALUE!` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP8 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ8 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção adotada | BR8 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: cargas, comprimento_m, metodo_referencia |

### Circuito 98

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Polos | BH102 | 1 | 1 | ✔ igual |  |
| Carga na fase A | BM102 | `#VALUE!` | vazio | ✖ erro na planilha | fase marcada com circuito sem potência: a planilha divide texto vazio e dá #VALOR!, que contamina o total da fase; o programa conta 0 |
| Fator de agrupamento FCA | BA102 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C100:N104, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD102 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante em TEMPERATURA!B:C sem '$' (8.2) |
| Corrente corrigida / I_tabela | BG102 | `#VALUE!` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP102 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ102 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção adotada | BR102 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: cargas, comprimento_m, metodo_referencia |

### Circuito 99

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Polos | BH103 | 1 | 1 | ✔ igual |  |
| Carga na fase A | BM103 | `#VALUE!` | vazio | ✖ erro na planilha | fase marcada com circuito sem potência: a planilha divide texto vazio e dá #VALOR!, que contamina o total da fase; o programa conta 0 |
| Fator de agrupamento FCA | BA103 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C101:N105, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD103 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante em TEMPERATURA!B:C sem '$' (8.2) |
| Corrente corrigida / I_tabela | BG103 | `#VALUE!` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP103 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ103 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção adotada | BR103 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: cargas, comprimento_m, metodo_referencia |

### Circuito 100

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Polos | BH104 | 1 | 1 | ✔ igual |  |
| Carga na fase A | BM104 | `#VALUE!` | vazio | ✖ erro na planilha | fase marcada com circuito sem potência: a planilha divide texto vazio e dá #VALOR!, que contamina o total da fase; o programa conta 0 |
| Fator de agrupamento FCA | BA104 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante: INDEX(AGRUPAMENTO!C102:N106, …) sem '$' sai da tabela a partir da linha 6 (8.2) |
| Fator de temperatura FCT | BD104 | `#N/A` | vazio | ✖ erro na planilha | referência deslizante em TEMPERATURA!B:C sem '$' (8.2) |
| Corrente corrigida / I_tabela | BG104 | `#VALUE!` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por capacidade de condução | BP104 | Não há valor maior ou igual | vazio | ✖ erro na planilha | 'Não há valor maior ou igual': o método de instalação está vazio, a busca não acha coluna. faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção por queda de tensão | BQ104 | `#N/A` | vazio | ✖ erro na planilha | faltam na planilha: cargas, comprimento_m, metodo_referencia |
| Seção adotada | BR104 | `#NAME?` | vazio | ✖ erro na planilha | #NOME?: a fórmula usa CONTARVALORES (função em português) no meio de funções em inglês (8.9). faltam na planilha: cargas, comprimento_m, metodo_referencia |

### Quadro (linha TOTAL)

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Potência ativa total | AP105 | 354.000 W | 354.000 W | ✔ igual |  |
| Potência aparente total | AR105 | 354.000 VA | 354.000 VA | ✔ igual | o programa soma P e Q (soma vetorial); igual à soma aritmética da planilha quando todos os FP são iguais |
| Fator de potência do quadro | AQ105 | 1 | 1 | ✔ igual |  |
| Carga total na fase A | BM105 | `#VALUE!` | 151.333 VA | ✖ erro na planilha | o #VALOR! de um circuito sem potência na fase contamina a soma (SUM propaga o erro) |
| Carga total na fase B | BN105 | 101.333 VA | 101.333 VA | ✔ igual |  |
| Carga total na fase C | BO105 | 101.333 VA | 101.333 VA | ✔ igual |  |
| Polos do alimentador | BH105 | 2 | 3 | ≠ diverge | a linha TOTAL marca as fases do alimentador à mão; o programa calcula o alimentador do quadro sempre trifásico, com a corrente da fase mais carregada |
| Fator de agrupamento FCA (alimentador) | BA105 | `#N/A` | 1 | ✖ erro na planilha | referência deslizante: na linha 105 o intervalo da aba de fatores já saiu da tabela (8.2) |
| Fator de temperatura FCT (alimentador) | BD105 | `#N/A` | 1 | ✖ erro na planilha | referência deslizante: na linha 105 o intervalo da aba de fatores já saiu da tabela (8.2) |
| Corrente do alimentador | BF105 | `#N/A` | 1.192 A | ✖ erro na planilha | #N/D: BF105 soma AR105:BE105, intervalo que contém os #N/D de BA105 e BD105 (8.2). O programa usa a fase mais carregada (1.191,6 A); pela soma equilibrada S/(√3·V), como a planilha pretendia, seria 929,0 A |
| Disjuntor geral | BI105 | `#N/A` | 1.200 A | ✖ erro na planilha | #N/D herdado da corrente do alimentador (8.2) |

### Quadro (rodapé)

| Grandeza | Célula | Planilha | Programa | Situação | Explicação |
|---|---|---:|---:|---|---|
| Carga reserva | BP106 | 0 VA | 0 VA | ✔ igual |  |
| Carga demandada | BP107 | 354.000 VA | 354.000 VA | ✔ igual | a planilha soma S aritmeticamente; o programa compõe P e Q |
| Desvio entre fases | BI106 | vazio | 49,34 % | + só no programa | a célula do desvio está vazia na planilha e nenhum limite é verificado (8.9); o programa calcula e compara com a meta de projeto (10%) |
| Seção do alimentador | BP108 | vazio | nenhuma seção comercial atende | + só no programa | a célula não tem fórmula na planilha; no programa, I_b = 1.191,6 A não cabe num condutor único até 630 mm²: ERRO com sugestão de condutores em paralelo |
| Disjuntor geral (rodapé) | BP109 | `#N/A` | 1.200 A | ✖ erro na planilha | #N/D herdado da corrente do alimentador (8.2) |
| Queda de tensão do alimentador | BP110 | vazio | não calculada (sem seção) | + só no programa | a célula fica vazia: a fórmula escondida (BJ108, ρ = 1/56, sem reatância) cai no IFERROR por causa do #N/D da corrente (8.2, 8.7) |

## Divergências por item da seção 8

- **8.1 — fatores de correção não entram na escolha da seção**: 2 valor(es): BG5, BP5
- **8.2 — referências deslizantes nas tabelas de correção**: 14 valor(es): BA6, BA7, BA8, BA102, BA103, BA104, BA105, BD102, BD103, BD104, BD105, BF105, BI105, BP109
- **8.3 — neutro e terra travados no circuito 1**: sem efeito visível neste quadro
- **8.4 — tensão fixa no cálculo de corrente**: 1 valor(es): BF5
- **8.5 — base de corrente inconsistente entre linhas**: 1 valor(es): BG5
- **8.6 — fator de potência binário**: sem efeito visível neste quadro
- **8.7 — queda de tensão sem reatância e sem correção de temperatura**: 1 valor(es): BQ5
- **8.8 — verificações ausentes**: sem efeito visível neste quadro
- **8.9 — defeitos menores**: 7 valor(es): BR5, BR6, BR7, BR8, BR102, BR103, BR104

Fora da seção 8:

- **consequência de dado que falta na planilha**: BG6 (corrente corrigida / I_tabela), BP6 (seção por capacidade de condução), BQ6 (seção por queda de tensão), BG7 (corrente corrigida / I_tabela), BP7 (seção por capacidade de condução), BQ7 (seção por queda de tensão), BG8 (corrente corrigida / I_tabela), BP8 (seção por capacidade de condução), BQ8 (seção por queda de tensão), BG102 (corrente corrigida / I_tabela), BP102 (seção por capacidade de condução), BQ102 (seção por queda de tensão), BG103 (corrente corrigida / I_tabela), BP103 (seção por capacidade de condução), BQ103 (seção por queda de tensão), BG104 (corrente corrigida / I_tabela), BP104 (seção por capacidade de condução), BQ104 (seção por queda de tensão)
- **dado de entrada incoerente, resolvido explicitamente**: BD5 (fator de temperatura FCT)
- **outros defeitos da planilha**: BM8 (carga na fase A), BM102 (carga na fase A), BM103 (carga na fase A), BM104 (carga na fase A), BM105 (carga total na fase A)
- **diferença de modelo do programa**: BH105 (polos do alimentador)

## O que o programa diz das linhas que conseguiu dimensionar

**Alimentador** — I_b = 1.191,6 A; I_n = 1.200 A; seção adotada: nenhuma; exigências: seção mínima 2,5 mm², capacidade de condução: nenhuma, queda de tensão: nenhuma

- ERRO: nenhuma seção até 630 mm² atende I_tabela = 1200.0 A na coluna F-3TRI → *condutores em paralelo, outro método de instalação ou menos circuitos agrupados*
- ERRO: nenhuma seção até 630 mm² atende o limite de 2.00% → *condutores em paralelo ou trecho mais curto*
- ERRO: seção não adotada: nenhum condutor único até 630 mm² atende capacidade de condução e queda de tensão; as demais verificações não foram feitas → *condutores em paralelo (informe condutores_paralelo e confirme o arranjo simétrico), outro método de instalação ou trecho mais curto*

**Circuito 1** — I_b = 797,8 A; I_n = 800 A; seção adotada: nenhuma; exigências: seção mínima 2,5 mm², capacidade de condução: nenhuma, queda de tensão 630 mm²

- ERRO: nenhuma seção até 630 mm² atende I_tabela = 714.3 A na coluna B1-3 → *condutores em paralelo, outro método de instalação ou menos circuitos agrupados*
- AVISO: ΔV = 3.73% entre 90% e 100% do limite de 4.00%: sem margem para expansão
- ERRO: seção não adotada: nenhum condutor único até 630 mm² atende capacidade de condução; as demais verificações não foram feitas → *condutores em paralelo (informe condutores_paralelo e confirme o arranjo simétrico), outro método de instalação*
