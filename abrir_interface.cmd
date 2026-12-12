@echo off
rem Abre a interface gr fica do programa de quadros (NBR 5410) no navegador.
cd /d "%~dp0"
"%USERPROFILE%\.venvs\quadros\Scripts\python.exe" -m quadros interface
pause
