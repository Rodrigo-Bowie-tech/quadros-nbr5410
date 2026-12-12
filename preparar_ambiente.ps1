# Cria o ambiente virtual do projeto e instala as dependencias.
# O venv fica num caminho curto (limite de 260 caracteres do Windows quebra o pip
# quando o projeto esta numa pasta profunda).
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
$venv = "$env:USERPROFILE\.venvs\quadros"
if (Test-Path "$venv\Scripts\python.exe") { Write-Host "venv ja existe" } else { & $py -m venv $venv }
& "$venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
& "$venv\Scripts\python.exe" -c "import pydantic, pandas, openpyxl, pytest; print('OK', pydantic.__version__, pandas.__version__, openpyxl.__version__)"
