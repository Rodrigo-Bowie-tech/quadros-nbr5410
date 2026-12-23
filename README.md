# Quadros NBR 5410

Dimensionamento de quadros elétricos de baixa tensão e seus alimentadores conforme a NBR 5410,
com interligação de quadros (árvore montante → jusante) e memória de cálculo rastreável.

Estado: **Fases 1 a 9 concluídas** (roteiro completo). As decisões estão em `quadros/dados/RELATORIO_EXTRACAO.md`
e `RELATORIO_EXTRACAO_complemento.md`, e a validação contra a planilha rev12 em `validacao/VALIDACAO_rev12.md`.

## Interface gráfica

Dê dois cliques em `abrir_interface.cmd` ou rode:

```powershell
& "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe" -m quadros interface
```

A interface abre no navegador, em http://localhost:8501, e só este computador tem acesso. Ela tem cinco abas:

- **Quadros**: dados de cada quadro e do alimentador, e duas grades editáveis, uma de circuitos e outra de
  cargas. No topo fica a lista do que falta corrigir, em português, com o lugar de cada item.
- **Resultados**: o cálculo, refeito a cada edição, com os erros e avisos (cada ERRO com a sugestão de
  correção), a memória de cálculo de cada linha e o unifilar.
- **Saídas**: Excel, planilha no modelo QLF, PDF, SVG e lista de materiais. As duas planilhas trazem a aba
  MEMÓRIA DE CÁLCULO (veja abaixo).
- **Importar planilha**: lê a aba QUADRO DE CARGA (rev12) ou uma aba do modelo QLF (QUADROS DE CARGAS); o modelo é
  reconhecido pelo cabeçalho. O que a planilha não traz chega em branco ao editor. Um arquivo exportado pelo
  programa também pode ser reaberto inteiro, como foi exportado.
- **Validar planilha**: compara número a número a planilha com o cálculo do programa.

O projeto é salvo sozinho em `%USERPROFILE%\.quadros\ultimo_projeto.json` e volta ao reabrir a página.
Para guardar uma versão, use "Salvar projeto (.json)" na barra lateral.

## Aba MEMÓRIA DE CÁLCULO (auditoria)

O Excel e o modelo QLF exportados têm uma aba que permite auditar o cálculo sem confiar no programa:

- **Tabelas**: todas as tabelas que o programa usa, com o item da norma, a fonte e a natureza de cada uma.
- **Equações**: cada equação (E1 a E27) com a referência da NBR 5410 ou da NBR 5419 e a tabela que ela consulta.
- **Desenvolvimento**: cada quadro, alimentador e circuito é refeito passo a passo **em fórmulas do Excel**. As
  fórmulas buscam os valores nas tabelas da própria aba. Ao lado de cada passo ficam o valor do programa e uma coluna
  "Confere", que compara os dois. No topo, a contagem de "✓ confere" e "✗ difere".
- **Cores**: azul para dado de entrada, verde para valor tirado de tabela, preto para fórmula e cinza para o valor do
  programa. A referência de cada linha leva à tabela ou à equação.

Mudar um dado de entrada na aba recalcula o desenvolvimento. A coluna "Confere" mostra então onde o programa deixaria
de concordar.

## Modelo QLF (QUADROS DE CARGAS)

`quadros/dados/planilha/modelo_qlf.xlsx` é o modelo de planilha QLF, vazio e com as fórmulas originais. As
fórmulas de critério foram estendidas às 100 linhas, com proteção para linha vazia. O layout está em
`quadros/dados/planilha/layout_qlf.json`.

- **Exportação**: uma aba por quadro, preenchida nas colunas de entrada; as fórmulas da planilha calculam o resto.
  O que o modelo não tem coluna para guardar vai para a nota do rodapé (A106): método e isolação por circuito,
  circuitos sem neutro, dispositivo e curva, esquema de aterramento e origem da instalação. O projeto completo
  fica numa aba oculta. Na aba MEMÓRIA DE CÁLCULO, um bloco compara o resultado do programa com o da planilha.
- **Importação**: lê a nota do rodapé. FCT vira temperatura ambiente (Tabela 40). FCA = 1 vira um circuito
  sozinho. Num arquivo exportado pelo programa, se o FCT ou o FCA não foi editado, o agrupamento e a temperatura
  voltam do projeto gravado; se foi, o programa pede o dado.

## Versão no navegador (sem instalar Python)

**https://rodrigo-bowie-tech.github.io/quadros-nbr5410/** abre o mesmo app no PC ou no celular. O Python roda
dentro do navegador (stlite + Pyodide) e nenhum dado do projeto sai do aparelho. Na primeira vez o
navegador baixa cerca de 40 MB. No celular, "Adicionar à tela inicial" cria um ícone como o de um app.
Diferenças em relação à versão local: a planilha só entra por upload, e o projeto fica salvo no
próprio navegador.

**Sem internet:** na primeira abertura, com internet, o app se guarda inteiro no aparelho (cerca de 65 MB em disco).
Espere o aviso "Pronto para usar sem internet"; daí em diante ele abre, calcula, importa e exporta sem rede. Com
internet, ele procura versão nova a cada abertura, baixa só o que mudou e oferece o botão "Atualizar". Limpar os
dados do navegador apaga o app guardado **e o projeto salvo**: guarde uma cópia com "Salvar projeto (.json)".

O site fica na pasta `docs/`, que o GitHub Pages publica, e não depende de CDN. Para regenerá-lo:

```powershell
python web\construir.py          # página + pacote com o código e as tabelas (rode a cada mudança no código)
python web\hospedar.py <stlite\package> <pyodide>   # só ao trocar a versão do stlite/Pyodide
```

`hospedar.py` copia o build do `@stlite/browser` (npm) e os pacotes do Pyodide que o app usa. As versões
estão em `web/index.html`. O openpyxl e o reportlab, que não fazem parte do Pyodide, ficam em `docs/wheels/`.
O reportlab fica na série 4, porque a 5 exige um Pillow mais novo que o do Pyodide.
As dependências do stlite que o Pyodide não tem ficam em `web/wheels/`; o `hospedar.py` as registra no
`pyodide-lock.json` e avisa se faltar alguma. O uso sem internet é feito por `docs/sw.js`, que o `construir.py` gera de
`web/sw.js` com o SHA-256 de cada arquivo do site: rode-o depois de qualquer mudança em `docs/`, inclusive depois do
`hospedar.py`.

## Uso (linha de comando)

```powershell
$py = "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe"
```

Calcular um projeto e gerar o quadro de cargas (Excel, com a aba MEMÓRIA DE CÁLCULO), a mesma planilha no modelo
QLF (`--no-qlf` para pular), a memória de cálculo (PDF) e os unifilares (SVG):

```powershell
& $py -m quadros calcular projeto.json -s saidas
```

Importar uma planilha. O modelo, rev12 ou QLF, é reconhecido sozinho; no QLF, `-a` escolhe a aba. O que faltar
vai para `projeto_completar.json`: preencha esse arquivo e rode de novo com `-c`.

```powershell
& $py -m quadros importar "QUADRO DE CARGA.xlsx" -s projeto.json
```

```powershell
& $py -m quadros importar "QUADRO DE CARGA.xlsx" -c projeto_completar.json -s projeto.json
```

Reabrir, inteiro, um arquivo QLF que o programa exportou:

```powershell
& $py -m quadros importar quadro_de_cargas_QLF.xlsx --gravado -s projeto.json
```

Comparar número a número o cálculo da planilha com o do programa:

```powershell
& $py -m quadros validar "QUADRO DE CARGA_teste_queda de tensão_rev12.xlsx" -r validacao\rev12_resolucoes.json -s validacao\VALIDACAO_rev12.md
```

Listar as tabelas de dados, com a fonte e a natureza de cada uma (normativa, catálogo ou critério):

```powershell
& $py -m quadros tabelas
```

Códigos de saída:

- 0: sem ERRO;
- 1: há ERRO normativo, e o PDF sai PRELIMINAR com a sugestão de correção de cada ERRO;
- 2: falta dado de entrada.

## Estrutura

```
quadros/
  dados/
    nbr5410/              tabelas canônicas usadas pelo programa (JSON)
      referencia/         transcrição da norma usada para conferir a planilha
    planilha_rev12/       o que a planilha diz, sem correção (rastreabilidade)
    planilha/             layouts das planilhas (rev12 e QLF) e o modelo QLF vazio
    RELATORIO_EXTRACAO.md
  io/                     importador da planilha, extrator do PDF, acesso às tabelas
  modelos/                entidades pydantic (Projeto, Quadro, Circuito, Alimentador, Carga…)
  nucleo/                 motor de cálculo — funções puras (Fases 2 a 7)
  relatorio/  cli/        saídas e interface (Fases 8 e 9); relatorio/auditoria.py escreve a MEMÓRIA DE CÁLCULO
validacao/criar_modelo_qlf.py   gera o modelo QLF vazio a partir de uma planilha preenchida
testes/
```

O roteiro pede pastas `dados/`, `io/` etc. na raiz; elas ficaram dentro do pacote `quadros/` porque uma
pasta `io/` na raiz esconderia o módulo `io` da biblioteca padrão do Python.

## Ambiente

```powershell
powershell -ExecutionPolicy Bypass -File .\preparar_ambiente.ps1
```

O ambiente virtual fica em `%USERPROFILE%\.venvs\quadros` (caminho curto, por causa do limite de 260
caracteres do Windows).

## Regenerar as tabelas

```powershell
& "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe" -m quadros.io.extrair_norma "C:\caminho\NBR5410.pdf"
```

```powershell
& "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe" -m quadros.io.importar_planilha "C:\caminho\rev12.xlsx"
```

## Testes

```powershell
& "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe" -m pytest
```
