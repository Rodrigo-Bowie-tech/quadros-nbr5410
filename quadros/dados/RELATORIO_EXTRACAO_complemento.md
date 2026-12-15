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
14. **Corrente do alimentador** (Fase 7). O roteiro 6.11 e a planilha usam I_b = S_dem / (√3 × V_linha), que
    supõe fases equilibradas. Por padrão o programa usa a **fase mais carregada**
    (S_fase,max + S_reserva/3) × FD_geral / F_div ÷ V_fase, que é a corrente que o condutor dessa fase conduz;
    as duas ficam na memória. No QD-40 de teste (fases como estão no cenário, desequilíbrio de 44%) a diferença é
    204 A contra 166 A. `ConfiguracaoProjeto.corrente_alimentador = "equilibrada"` reproduz a planilha (Fase 9).
15. **Barramento** (Fase 7). A tabela BARRAMENTO das planilhas não era usada. O programa escolhe a menor barra
    cuja capacidade (configuração de barras/acabamento do projeto, padrão 1 barra nua) atende a I_n do
    disjuntor geral; avisa quando a barra escolhida vem de uma das linhas suspeitas da tabela. Capacidade de
    catálogo sem fabricante: confirmar com o montador (NBR IEC 61439).
16. **Alimentador de quadro a jusante** (Fase 7). O `alimentador` do quadro e o circuito do quadro montante que
    o alimenta são a mesma linha: os dados de linha vêm do alimentador e o circuito do montante mostra o mesmo
    resultado. Comprimentos diferentes entre os dois geram AVISO. A reserva entra na demanda com o FP resultante
    do quadro (as planilhas somam VA aritmeticamente).
17. **Avisos de escolha só do critério que governa** (Fase 7). "Sem margem na escolha", divergência da fórmula
    simplificada e afins só aparecem quando o critério que os emitiu define a seção adotada; quando outro
    critério leva a uma seção maior, a verificação na seção adotada reemite o que continuar pertinente.
18. **Eletroduto e "FIOS POR TUBO"** (Fase 8). A ocupação é calculada por circuito, ou seja, um eletroduto por
    circuito, como na planilha. A coluna "FIOS POR TUBO" só sai para condutores 450/750 V, porque a tabela de
    diâmetros é dessa classe.
19. **Excel, PDF e unifilar** (Fase 8). No Excel, as colunas de W são separadas por tipo de carga, na ordem da
    aba QUADRO DE CARGA. O PDF sai marcado PRELIMINAR enquanto houver ERRO (roteiro 9). O unifilar é esquemático,
    sem escala e sem simbologia de fabricante.
20. **Importação da aba QUADRO DE CARGA** (Fase 9). As colunas são achadas pelo texto do cabeçalho, não pela
    letra; o layout está em `dados/planilha/layout_quadro.json`. Quando falta dado, a importação não presume e
    gera um JSON de complemento. Ela adota só as premissas que a própria planilha usa, e cada uma fica registrada
    na importação:
    - FP por grupo de colunas (ILUMINAÇÃO 1,0; TOMADAS e AR COND. 0,92; QUADROS em VA, tratado como TUE com FP 1,0);
    - neutro nos circuitos de 2 e 3 polos;
    - isolação PVC 450/750 V nos circuitos e EPR 0,6/1 kV no alimentador;
    - método F sem arranjo → trifólio;
    - esquema TN-S;
    - acima de 125 A, disjuntor em caixa moldada sem ajuste magnético (curto e choque ficam "não verificado").

    A origem da instalação (6.2.7.1) e a coerência SUBTERRÂNEA × método bloqueiam a importação até o usuário decidir.
21. **Alimentador do quadro sempre trifásico** (Fase 9). A linha TOTAL da planilha marca as fases à mão: na rev12
    são 2. O programa calcula o alimentador com 3 polos e a corrente da fase mais carregada, e a validação aponta
    a diferença.
22. **Resoluções da validação** (Fase 9). O arquivo `validacao/rev12_resolucoes.json` guarda, com comentário, as
    decisões que a planilha não traz: origem A e circuito 1 não subterrâneo. O relatório lista cada uma.
23. **Nenhuma seção atende** (Fase 9, corrige a Fase 7). Antes, o dimensionamento caía em 2,5 mm² e verificava
    nessa seção (ΔV de 1240%). Agora a linha fica sem seção adotada, com ERRO e sugestão de condutores em paralelo,
    e as verificações dependentes da seção não são feitas.
24. **Sugestão de correção** (Fase 9, roteiro 9). Todo ERRO traz `sugestao`, que sai no PDF, na aba Mensagens do
    Excel, na CLI e no relatório de validação. Um teste confere isso nos cenários de erro.
25. **Interface gráfica** (depois da Fase 9). A interface é feita em Streamlit e só chama o mesmo núcleo: nenhum
    cálculo fica na tela. Decisões:
    - Campo vazio fica vazio e entra na lista do que corrigir, em vez de receber o padrão do modelo.
    - "Linha subterrânea" não é coluna da grade: segue o método (D ⇔ subterrânea, regra do próprio modelo).
    - Uma planilha importada chega incompleta ao editor, com as pendências da importação à vista. Isso vale
      inclusive para a incoerência SUBTERRÂNEA × B1, que o usuário resolve ao escolher o método.
    - O servidor escuta só em localhost.
26. **Modelo QLF (QUADROS DE CARGAS).** O modelo é importado, exportado e auditado. Decisões:
    - **Colunas de entrada.** A grade do modelo não tem coluna de método nem de isolação, e as fórmulas dela usam a
      ampacidade B1 em PVC (aba R E X). Método, isolação, circuitos sem neutro, dispositivo e curva vão na nota do
      rodapé (A106), em linhas com prefixo fixo. Esquema de aterramento e origem da instalação também vão. Sem a nota,
      o método é pendência bloqueante.
    - **Fatores.** O modelo guarda FCT e FCA, não as causas deles. O FCT vira temperatura ambiente quando só uma
      temperatura da Tabela 40 dá aquele fator: no ar, ou no solo se o método for D. O FCA = 1 vira circuito
      sozinho. Outro FCA não tem volta única na Tabela 42, então é pendência bloqueante. A exceção é o arquivo que o
      próprio programa exportou com o FCA intocado: aí o agrupamento volta do projeto gravado na aba oculta, com um
      aviso.
    - **Carga reserva global.** O modelo tem uma carga reserva única no rodapé (BI106), por isso o quadro ganhou
      `reserva_va_total`. Quando informada, ela substitui "circuitos reserva × VA por circuito" na demanda.
    - **Disjuntor digitado no lugar da fórmula.** É aceito como I_n imposta, com aviso, e o programa verifica a
      coordenação.
    - **Modelo vazio.** O arquivo publicado (`modelo_qlf.xlsx`) foi gerado de uma planilha preenchida por
      `validacao/criar_modelo_qlf.py`. O script apaga as entradas, remove a aba PJLF e limpa autor e
      "modificado por".
    - **Fórmulas de critério.** No original, as fórmulas de critério (colunas BF:BH, BI e BT:CD) só existiam nas
      linhas preenchidas. No modelo vazio, elas foram estendidas às 100 linhas com `IF($AV="","",…)`, para as linhas
      vazias não darem #VALOR!.
27. **Aba MEMÓRIA DE CÁLCULO.** É gerada no Excel padrão e no QLF. Traz as tabelas, as equações com a referência e
    o cálculo refeito em fórmulas do Excel, com o valor do programa ao lado. Conferida no Excel 16 com o projeto de
    exemplo: nenhum erro de fórmula e 1888 de 1888 passos conferem.

## Pendências de dado (o programa não vai presumir)

- **Diâmetro interno real dos eletrodutos** (por tipo e tamanho nominal), necessário para 6.2.11.1.6.
- **Diâmetros externos dos condutores PVC 450/750 V** (circuitos terminais).
- **Catálogo do fabricante** dos cabos HEPR, para confirmar Ø 23,4 × 23,5 mm e afins.
- **Edição da NBR 5410.** As tabelas foram conferidas com a edição de 2004 do PDF fornecido. Se outra edição
  valer para os projetos, basta rodar de novo `extrair_norma` com o PDF novo e o importador aponta as diferenças.
