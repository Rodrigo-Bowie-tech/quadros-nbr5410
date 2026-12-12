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
- **Saídas**: Excel, PDF, SVG e lista de materiais.
- **Importar planilha**: lê a aba QUADRO DE CARGA. O que a planilha não traz chega em branco ao editor.
- **Validar planilha**: compara número a número a planilha com o cálculo do programa.

O projeto é salvo sozinho em `%USERPROFILE%\.quadros\ultimo_projeto.json` e volta ao reabrir a página.
Para guardar uma versão, use "Salvar projeto (.json)" na barra lateral.

## Versão no navegador (sem instalar Python)

**https://rodrigo-bowie-tech.github.io/quadros-nbr5410/** abre o mesmo app no PC ou no celular. O Python roda
dentro do navegador (stlite + Pyodide) e nenhum dado do projeto sai do aparelho. Na primeira vez o
navegador baixa cerca de 40 MB. No celular, "Adicionar à tela inicial" cria um ícone como o de um app.
Diferenças em relação à versão local: a planilha só entra por upload, e o projeto fica salvo no
próprio navegador.

O site fica na pasta `docs/`, que o GitHub Pages publica, e não depende de CDN. Para regenerá-lo:

```powershell
python web\construir.py          # página + pacote com o código e as tabelas (rode a cada mudança no código)
python web\hospedar.py <stlite\package> <pyodide>   # só ao trocar a versão do stlite/Pyodide
```

`hospedar.py` copia o build do `@stlite/browser` (npm) e os pacotes do Pyodide que o app usa. As versões
estão em `web/index.html`. O openpyxl e o reportlab, que não fazem parte do Pyodide, ficam em `docs/wheels/`.
O reportlab fica na série 4, porque a 5 exige um Pillow mais novo que o do Pyodide.

## Uso (linha de comando)

```powershell
$py = "$env:USERPROFILE\.venvs\quadros\Scripts\python.exe"
```

Calcular um projeto e gerar o quadro de cargas (Excel), a memória de cálculo (PDF) e os unifilares (SVG):

```powershell
& $py -m quadros calcular projeto.json -s saidas
```

Importar a aba QUADRO DE CARGA de uma planilha. O que faltar vai para `projeto_completar.json`: preencha esse
arquivo e rode de novo com `-c`.

```powershell
& $py -m quadros importar "QUADRO DE CARGA.xlsx" -s projeto.json
```

```powershell
& $py -m quadros importar "QUADRO DE CARGA.xlsx" -c projeto_completar.json -s projeto.json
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
    RELATORIO_EXTRACAO.md
  io/                     importador da planilha, extrator do PDF, acesso às tabelas
  modelos/                entidades pydantic (Projeto, Quadro, Circuito, Alimentador, Carga…)
  nucleo/                 motor de cálculo — funções puras (Fases 2 a 7)
  relatorio/  cli/        saídas e interface (Fases 8 e 9)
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
