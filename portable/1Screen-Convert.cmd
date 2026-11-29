@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 Rob.nvr
rem 1Screen Convert (OSC, pre-version publique V2) : ouvre l'application. Aucune installation, aucune modification de PATH ou du registre.
rem Python recherche dans cet ordre : %OSC_PYTHON%, le lanceur "py -3.12", puis "python" du PATH (alias du
rem Microsoft Store exclu). Aucun interprete n'est cherche ailleurs, en particulier hors de ce dossier.
rem Le dossier courant n'est jamais parcouru pour trouver un programme. Code 9 : environnement incomplet.
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
"%SystemRoot%\System32\chcp.com" 65001 >nul
set "OSC_DIR=%~dp0"
set "OSC_PY="
if defined OSC_PYTHON if exist "%OSC_PYTHON%" set "OSC_PY=%OSC_PYTHON%"
if defined OSC_PY goto lancer
"%SystemRoot%\System32\where.exe" py >nul 2>nul
if errorlevel 1 goto chercher_python
rem MACRO-06 : "py" present mais sans Python 3.12 (code 103 du lanceur py) : on passe a "python" du PATH.
py -3.12 -c "pass" >nul 2>nul
if errorlevel 103 if not errorlevel 104 goto chercher_python
py -3.12 -B -I "%OSC_DIR%lancer.py" %*
goto fin
:chercher_python
for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe python 2^>nul') do call :candidat "%%P"
if defined OSC_PY goto lancer
echo Python 3.12 introuvable. Voir LISEZMOI.md, section Depannage.
exit /b 9
:candidat
if defined OSC_PY exit /b 0
set "OSC_CAND=%~1"
if /i not "%OSC_CAND:\Microsoft\WindowsApps\=%"=="%OSC_CAND%" exit /b 0
set "OSC_PY=%OSC_CAND%"
exit /b 0
:lancer
"%OSC_PY%" -B -I "%OSC_DIR%lancer.py" %*
:fin
exit /b %ERRORLEVEL%
