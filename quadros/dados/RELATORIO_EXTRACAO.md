# Relatório de extração — Fase 1

Gerado em 2026-12-10 por `quadros.io.importar_planilha`.

- Planilha: `QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx` (sha256 `e689ba6d1d8a52ca…`)
- Norma de conferência: `NBR5410_comentada.pdf` — ABNT NBR 5410:2004 (sha256 `a755bbcb9afb2ea9…`)
- Política: em tabela normativa vale o valor da **norma**; a divergência da planilha fica registrada em `correcoes` no JSON. Em tabela de catálogo vale a planilha, limpa.

## Resumo

| Tabela (destino) | Aba | Linhas | Faixa de valores | Células não limpas | Divergências |
|---|---|---|---|---|---|
| `tabela_36_ampacidade_pvc.json` | CAP CONDUÇÃO 70º | 24 | 7 a 1528 | 0 | 3 |
| `tabela_37_ampacidade_epr_xlpe.json` | CAP CONDUÇÃO 90º | 24 | 9 a 1958 | 0 | 0 |
| `tabela_42_agrupamento.json` | AGRUPAMENTO | 5 | 0,38 a 1 | 8 | 0 |
| `tabela_40_temperatura.json` | TEMPERATURA | 15 | 0,38 a 1,22 | 8 | 0 |
| `disjuntores.json` | DISJUNTORES | 29 | 6 a 2000 | 4 | 0 |
| `tabela_48_neutro.json` | NEUTRO | 24 | 0,5 a 500 | 0 | 0 |
| `tabela_58_protecao.json` | TERRA | 24 | 0,5 a 500 | 0 | 0 |
| `diametros_externos.json` | ÁREA DO CABO 90°C | 18 | 0,033 a 1134,11 | 6 | 0 |
| `eletrodutos.json` | FIOS POR TUBO | 18 | 16 a 113 | 30 | 0 |
| `barramentos.json` | BARRAMENTO | 44 | 85 a 6623 | 0 | 6 |
| `catalogo_equipamentos.json` | EQUIPAMENTOS | 43 | 0,52 a 7269,57 | 0 | 0 |
| `momento_eletrico_planilha.json` | QUEDA DE TENSÃO | 18 | 7016 a 35090770 | 0 | 0 |

## Divergências entre a planilha e a norma

### `tabela_36_ampacidade_pvc` — aba CAP CONDUÇÃO 70º

| secao_mm2 | coluna | celula | planilha | norma | tabela_norma |
|---|---|---|---|---|---|
| 35 | B2-2 | H14 | 11 | 111 | Tabela 36 |
| 70 | D-2 | L16 | 193 | 183 | Tabela 36 |
| 630 | B1-2 | F25 | 458 | 758 | Tabela 36 |

### `barramentos` — aba BARRAMENTO

| linha | problema |
|---|---|
| 14 | 1.1/4" ≈ 32 mm, não 50 mm — provável '32 x 3' |
| 17 | dimensão '50 x 3' repetida (linha 14); polegada '2 x 1/8' |
| 29 | 3 barra(s): pintada/nua = 1.31 (esperado 1,03–1,25) |
| 35 | 4 barra(s): pintada/nua = 1.01 (esperado 1,03–1,25) |
| 38 | 2 barra(s): pintada/nua = 1.03 (esperado 1,03–1,25) |
| 38 | capacidade não cresce com o nº de barras nuas: [950, 1900, 1900, 2584] |

## Células que não converteram limpo

### `tabela_42_agrupamento` — aba AGRUPAMENTO

- **texto convertido em número 1** (1): C2='1'
- **texto convertido em número 2** (1): D2='2'
- **texto convertido em número 3** (1): E2='3'
- **texto convertido em número 4** (1): F2='4'
- **texto convertido em número 5** (1): G2='5'
- **texto convertido em número 6** (1): H2='6'
- **texto convertido em número 7** (1): I2='7'
- **texto convertido em número 8** (1): J2='8'

### `tabela_40_temperatura` — aba TEMPERATURA

- **traço → null (não se aplica)** (8): C13='-', H13='-', C14='-', H14='-', C15='-', H15='-', C16='-', H16='-'

### `disjuntores` — aba DISJUNTORES

- **ruído de ponto flutuante** (4): D2=4.800000000000001, B3=4.800000000000001, D11=50.400000000000006, B12=50.400000000000006

### `diametros_externos` — aba ÁREA DO CABO 90°C

- **ruído de ponto flutuante** (6): D6=2.2769999999999997, D14=0.27399999999999997, D15=0.17800000000000002, D16=0.12300000000000001, D18=0.059000000000000004, D19=0.044000000000000004

### `eletrodutos` — aba FIOS POR TUBO

- **zero usado como 'não se aplica' → null** (30): J17=0, K17=0, G18=0, H18=0, I18=0, J18=0, K18=0, F19=0 … (+22)

## Observações por tabela

**`tabela_36_ampacidade_pvc`**

- A aba tem uma cópia lateral da tabela (W2:AP25), idêntica a A4:T27, com os mesmos erros de digitação. Ignorada.

**`tabela_37_ampacidade_epr_xlpe`**

- Colunas U:Z ('LIM. INFERIOR') são auxiliares das fórmulas do alimentador (seção seguinte da série). Não são dado normativo. Ignoradas.

**`tabela_42_agrupamento`**

- Referências 2 a 5: a norma deixa vazias as faixas acima de '9 a 11'. A planilha repete o valor de '9 a 11' (sem redução adicional). O programa adota o mesmo, registrado em 'extrapolacoes' — confirmar (ver perguntas ao final).

**`disjuntores`**

- Colunas 'LIM. INFERIOR' e '80%' = 0,8 × nominal anterior. O disjuntor geral da planilha (VLOOKUP em LIM. INFERIOR) escolhe assim I_n ≥ 1,25 × I_b: critério de projeto não declarado, não normativo. Não copiado para a tabela canônica.

**`tabela_48_neutro`**

- A planilha estende a tabela além de 400 mm² (500→240, 630→300, 800→400, 1000→500). A Tabela 48 termina em 400 mm²: esses pares ficam como extensão NÃO normativa.

**`tabela_58_protecao`**

- Fase 120 mm²: S/2 = 60 mm² fica à mesma distância de duas seções; adotada a maior (70 mm²), igual à planilha.

**`diametros_externos`**

- Área da planilha = π·Ø²/4 conferida em todas as linhas; o programa recalcula a área.
- Só há cabos HEPR 0,6/1 kV. Faltam diâmetros de condutores PVC 450/750 V (circuitos terminais) — necessários para a ocupação de eletrodutos (Fase 6).

**`eletrodutos`**

- A aba dá o tamanho nominal do eletroduto por seção e número de cabos (catálogo Noflam BWF 750 V). NÃO traz o diâmetro interno real, que a verificação de 6.2.11.1.6 exige (roteiro 11.5). Campo 'diametro_interno_mm' fica null até o usuário fornecer a tabela do fabricante/NBR do eletroduto.

**`barramentos`**

- Sem referência normativa para conferir (tabela de catálogo, fonte não citada). Valores mantidos; linhas suspeitas listadas para revisão, sem correção automática.

**`catalogo_equipamentos`**

- 34 de 43 equipamentos têm FP = 0,92 (valor padrão da planilha, não medido). Só iluminação traz FP real (0,52 reator, 0,94 LED, 1,00 incandescente). Mantido, marcado como presumido.

**`momento_eletrico_planilha`**

- Conferida contra P·L = ΔV%·s·V²·cosφ / (200·ρ), ρ = 1/58 (Anexo A, A.5.7). Aproximação: 2 condutores, cosφ = 1, 20 °C, sem reatância; coluna 220 V é bifásica (F+F), não trifásica.

## Defeitos nas fórmulas da aba QUADRO DE CARGA (detecção automática)

A seção 8 do roteiro lista os defeitos conhecidos. A análise abaixo os confirma e acrescenta os marcados como **NOVO**.

| Célula/coluna | Tipo | Evidência | Efeito | Roteiro |
|---|---|---|---|---|
| BA | referência deslizante para outra aba | BA5 → AGRUPAMENTO!C3:N7 ; BA40 → AGRUPAMENTO!C38:N42 | a partir de alguma linha o intervalo sai da tabela: #N/D ou valor de outra linha | 8.2 |
| BD | referência deslizante para outra aba | BD5 → TEMPERATURA!G2:H16 ; BD40 → TEMPERATURA!G37:H51 | a partir de alguma linha o intervalo sai da tabela: #N/D ou valor de outra linha | 8.2 |
| BQ | referência deslizante para outra aba | BQ5 → 'CAP CONDUÇÃO 70º'!A4:A27 ; BQ40 → 'CAP CONDUÇÃO 70º'!A39:A62 | a partir de alguma linha o intervalo sai da tabela: #N/D ou valor de outra linha | NOVO (não listado no roteiro) |
| BS | referência fixa ao circuito 1 | BS40 usa $BR$5 | neutro e PE do circuito 1 em todos | 8.3 |
| BF | tensão fixa | BF6 divide por 127/220/381 fixos | ignora o sistema de tensão de BI111 | 8.4 |
| BI | base de corrente inconsistente | BI5 usa BG5 (corrigida); BI6 usa BF6 (de projeto) | duas regras de escolha de disjuntor na mesma planilha | 8.5 |
| BI | intervalo errado no teste de iluminação | BI6 testa COUNTA(A6:K6) — inclui a coluna A (número do circuito); BI5 usa B5:K5 | da linha 6 em diante o piso de 16 A vale para todo circuito sem tomada/ar (inclusive quadros), pois a coluna A nunca está vazia | NOVO (agrava 8.9) |
| BR | função em português | BR5 usa CONTARVALORES | #NOME? no Excel em inglês — a seção final do circuito não é calculada (valor em cache na planilha: #NAME?) | 8.9 |
| BQ | seção por queda sempre uma acima | INDEX(…, MATCH(BU5, seções, 1) + 1) | se a seção calculada coincidir com uma comercial, a planilha pula para a seguinte; abaixo de 0,5 mm² o MATCH falha (#N/D) | NOVO |
| BL109 | encadeamento errado na iteração do alimentador | BL109 testa BL108 > BI110; pela sequência deveria testar BK110 | a 6ª tentativa de seção do alimentador decide pela queda da 3ª | NOVO |
| BJ109:BL109 | colunas diferentes no mesmo teste (método G) | BJ109 usa coluna 6 no teste '<2,5' e coluna 5 no valor devolvido | para o método G a seção testada e a seção adotada são diferentes | NOVO |
| BP2 | tensão fixa | BP2 = 381 × BI105 × 0,8 | capacidade do quadro só vale em 127/220 V | NOVO (mesma família de 8.4) |
| BJ107:BL109 | fator arbitrário | alimentador entra na tabela de 90 °C com 1,1 × I_n, sem FCT/FCA | fator sem base normativa; fatores de correção ignorados | NOVO (agrava 8.1) |
| AW | validação de dados errada | AV6:AW105: lista "PVC,EPR,XLPE" | a coluna de tensão de isolação oferece 'PVC, EPR, XLPE' | NOVO |
| BM105 | erro propagado no balanceamento | BM105 = #VALUE! (circuito com fase marcada e sem carga, ex. linha 104) | desvio entre fases (BI106) não é calculado | NOVO (agrava 8.9) |

## Efeito prático das três divergências da Tabela 36

As três células erradas ficam na tabela que a coluna `BP` consulta com `MATCH` aproximado. Esse `MATCH`
supõe a coluna crescente; um valor fora de ordem desvia a busca:

- **B2-2, 35 mm² = 11 (norma 111):** para PVC em B2 com 2 condutores carregados, toda corrente entre
  90 A e 133 A cai na linha errada da busca binária.
- **D-2, 70 mm² = 193 (norma 183):** um circuito de 2 condutores enterrado com I_n entre 184 A e 193 A
  recebe 70 mm², que na norma suporta só 183 A. Erro **contra a segurança**.
- **B1-2, 630 mm² = 458 (norma 758):** quebra a monotonicidade no fim da coluna.

A tabela de 90 °C (Tabelas 37 e 39) bate com a norma nas 456 células.

## Tabelas criadas a partir da norma (não existem nas planilhas)

| Arquivo | Conteúdo | Origem |
|---|---|---|
| `tabela_25_tempos_seccionamento.json` | tempos máximos de seccionamento, esquema TN | NBR 5410 p. 47 |
| `tabela_35_temperaturas.json` | temperaturas de serviço, sobrecarga e curto | p. 108 |
| `tabela_41_resistividade_solo.json` | correção por resistividade térmica do solo | p. 115 |
| `tabela_43_agrupamento_camadas.json` | agrupamento em mais de uma camada | p. 117 |
| `tabela_44_agrupamento_diretamente_enterrados.json` | cabos diretamente enterrados | p. 117 |
| `tabela_45_agrupamento_dutos_enterrados.json` | eletrodutos enterrados, multipolares **e** unipolares | p. 118 |
| `tabela_47_secao_minima.json` | seção mínima por tipo de circuito | p. 121 |
| `tabela_52_condutor_aterramento.json` | condutor de aterramento enterrado | p. 153 |
| `curto_circuito.json` | K e β (IEC 60949), temperaturas, k das Tabelas 30, 53, 54 e 55 | p. 76, 156, 157 |
| `resistencia_reatancia.json` | R_cc,20 classe 2, X_L padrão, parâmetros de indutância | roteiro 5.6, Anexo A.3–A.4 |
| `queda_tensao_limites.json` | limites por origem, 4% terminal, suplementação de linhas longas | p. 123 |
| `eletroduto_regras.json` | ocupação 53/31/40%, trechos de 15 m e 30 m, curvas | p. 128–129 |
| `dispositivos_protecao.json` | I_2 por tipo de dispositivo, faixas de disparo magnético | roteiro 6.6, Anexo A.9 |
| `secoes_comerciais.json` | série de seções percorrida no dimensionamento | roteiro 13, regra 6 |

As Tabelas 36 a 40 e 48 de referência foram **extraídas automaticamente** do texto do PDF
(`quadros.io.extrair_norma`); as demais, transcritas à mão e conferidas com o texto extraído.

## Abas não importadas

- **AWG** — fora do escopo (o programa trabalha em mm²). Tem erros visíveis: seção de AWG 37 = 100 mm²
  (C53), diâmetro de AWG 41 = 711 mm (B57), resistência não monotônica entre AWG 1 e 4 (F17:F20).
- **CAIXA DE PASSAGEM** — útil para uma fase futura de caixas; não usada por nenhuma fórmula.
- **QUADRO DE CARGA** — é a entrada de dados, não tabela; será usada na Fase 9 (comparação número a número).

## Divergências entre o roteiro/anexo e as fontes

1. **Diâmetro externo dos cabos.** O roteiro (11.1, 11.5, A.4.2) usa Ø 23,5 mm para 185 mm² e 17,5 mm
   para 95 mm². A planilha tem 23,4 mm e 17,0 mm. Com os valores da planilha, o caso 11.5 dá
   1.744,1 mm² / 4.417,9 mm² = **39,5% → OK**, e não 40,3% → ERRO. O veredito do teste depende do catálogo.
2. **Coeficiente do caso 11.1.** O roteiro diz 0,1551 Ω/km e 2,88%; o Anexo A.11 diz 0,1555 Ω/km e 2,89%.
   A conta sem arredondar R dá 0,0991 × 1,2751 × 0,92 + 0,10 × 0,3919 = **0,15545 Ω/km → 6,35 V = 2,885%**
   (com R arredondado para 0,1264 sairia 0,15548). Os testes da Fase 4 usam o valor exato.
3. **Corrente de curto do caso A.11.** O anexo usa I_cc = 10 kA "presumida". Com o trafo do próprio caso
   (112,5 kVA, Z = 4%), |Z_t| = 0,0172 Ω e I_cc3 nos terminais do secundário ≤ 220 / (√3 × 0,0172) ≈ **7,4 kA**
   (rede de MT infinita). Pela regra 3 do roteiro ("nunca presuma"), a Fase 5 calculará I_cc a partir do trafo
   em vez de adotar 10 kA.
4. **Fusível gG.** O roteiro usa I_2 = 1,60 × I_n para todo fusível gG. Pela NBR IEC 60269-1 isso vale para
   I_n ≥ 16 A (1,9 entre 4 e 16 A; 2,1 até 4 A). `dispositivos_protecao.json` traz as três faixas.
5. **Tabela 42, referências 2 a 5.** A norma deixa vazias as faixas acima de "9 a 11"; roteiro e planilha
   preenchem com o valor de "9 a 11". Adotado igual, marcado como extrapolação.
6. **Tabela 45.** O roteiro traz só a parte de cabos unipolares; a norma tem também multipolares (um cabo por
   duto), com valores diferentes. As duas foram criadas.
7. **Eletroduto.** O roteiro cita só o trecho máximo de 15 m; a norma admite 30 m em áreas externas.
8. **Encordoamento (A.3.1).** O anexo diz que R_cc,20 real supera ρ₂₀/s em 5 a 8%. Na tabela de classe 2
   o excesso vai de 3% (630 mm²) a 12% (50 mm²). Não muda nada no programa, que usa a tabela e não ρ/s;
   afeta só a semente ρ₉₀ = ρ₂₀ × 1,2751 × 1,07 de A.5.5, que continua servindo apenas de palpite inicial.
9. **Profundidade de enterramento (FCP).** É regra prática, sem base na NBR 5410 (as Tabelas 44 e 45 valem
   para 0,7 m, e a norma remete à NBR 11301 para outras condições). Será tratada como critério de projeto,
   identificado como tal no relatório.
10. **Seção por ampacidade do caso 11.1 / A.11** (encontrada na Fase 3). O roteiro diz "menor seção com
    I_z,tab ≥ 239 A: 150 mm² (271 A)". Pela Tabela 37, coluna D-3, o **120 mm² tem 240 A ≥ 238,95 A**, então
    a ampacidade pede 120 mm² (I_z = 240 × 0,837 = 200,9 A ≥ 200 A, folga de 0,4%). O resultado final do
    caso não muda: a queda de tensão domina e exige 185 mm².
11. **Caso 11.2, seções de 240 e 300 mm²** (Fase 4). O roteiro dá 3,02% e 2,59% sem efeito pelicular. O
    próprio Anexo A.3.5 diz que acima de 185 mm² ele não pode ser desprezado; com y_s (IEC 60287-1-1) o
    programa obtém 3,04% e 2,62%. A seção adotada continua 300 mm². O efeito de proximidade (y_p) não é
    calculado porque os dados não têm o diâmetro do condutor; o relatório registra R_ca como estimada e
    recomenda o valor de catálogo.
12. **AVISO "sem margem" do caso 11.2.** O roteiro pede o aviso para o 240 mm², que reprova por 0,02 ponto.
    Pela regra da seção 9 (ΔV entre 90% e 100% do limite), o aviso olharia a seção adotada (300 mm², 87%) e não
    dispararia. O programa emite os dois: "sem margem para expansão" na seção adotada, quando cabe, e "sem
    margem na escolha" quando a seção imediatamente menor reprova por menos de 10% do limite.
13. **Laço de falta do caso A.11** (Fase 5). O anexo dá ≈ 1.651 A (A.11) e ≈ 1.621 A (A.10), com R_fonte = 0,015 Ω
    e X_fonte ≈ 0, que não batem com |Z_t| = 0,0172 Ω do próprio trafo. O caso não informa as perdas no cobre,
    então o programa não presume o ângulo de Z_t e usa a soma de módulos: **1.575 A** (limite inferior). Com
    P_cu = 1.500 W (valor ilustrativo usado nos testes) a soma vetorial dá 1.649 A. Para o disjuntor em caixa
    moldada sem ajuste informado, o programa não marca OK/ERRO: informa o múltiplo máximo admissível (7,9 × I_n).

## Pendências de dado (o programa não vai presumir)

- **Diâmetro interno real dos eletrodutos** (por tipo e tamanho nominal), necessário para 6.2.11.1.6.
- **Diâmetros externos dos condutores PVC 450/750 V** (circuitos terminais).
- **Catálogo do fabricante** dos cabos HEPR, para confirmar Ø 23,4 × 23,5 mm e afins.
- **Edição da NBR 5410.** As tabelas foram conferidas com a edição de 2004 do PDF fornecido. Se outra edição
  valer para os projetos, basta rodar de novo `extrair_norma` com o PDF novo e o importador aponta as diferenças.
