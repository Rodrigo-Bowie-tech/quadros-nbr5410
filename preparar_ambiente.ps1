# Cria o ambiente virtual do projeto e instala as dependencias.
# O venv fica num caminho curto (limite de 260 caracteres do Windows quebra o pip
# quando o projeto esta numa pasta profunda).
Set-Location $PSScriptRoot
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($cmd) { $py = (& py -3 -c "import sys; print(sys.executable)") }
    else { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
}
if (-not $py) { Write-Host "Python 3.11+ nao encontrado: instale em https://www.python.org/downloads/ e rode de novo"; exit 1 }
$venv = "$env:USERPROFILE\.venvs\quadros"
if (Test-Path "$venv\Scripts\python.exe") { Write-Host "venv ja existe" } else { & $py -m venv $venv }
& "$venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
& "$venv\Scripts\python.exe" -c "import pydantic, pandas, openpyxl, streamlit, reportlab; print('OK: ambiente pronto')"
