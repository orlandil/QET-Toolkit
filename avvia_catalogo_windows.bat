@echo off
rem Doppio clic: apre l'archivio materiali (personale\catalogo.csv) nel browser.
where py >nul 2>nul
if errorlevel 1 (
  echo Python non trovato. Installalo da python.org e riprova.
  pause
  exit /b 1
)
py -3 "%~dp0catalogo.py"
if errorlevel 1 pause
