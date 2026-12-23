@echo off
rem Doppio clic, oppure trascina uno schema .qet su questo file.
where py >nul 2>nul
if errorlevel 1 (
  echo Python non trovato. Installalo da python.org e riprova.
  pause
  exit /b 1
)
py -3 "%~dp0controlla_qet.py" %*
if errorlevel 1 pause
