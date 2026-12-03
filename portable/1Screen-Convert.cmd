@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 Rob.nvr
rem 1Screen Convert (OSC, pre-version publique V2) : ouvre l'application. Aucune installation, aucune modification de PATH ou du registre.
rem Python recherche dans cet ordre : %OSC_PYTHON%, le lanceur "py -3.12", puis "py -3" s'il donne 3.12 ou plus recent
rem (rc.5), puis "python" du PATH (alias du Microsoft Store exclu). Aucun interprete n'est cherche ailleurs, en
rem particulier hors de ce dossier. Le dossier courant n'est jamais parcouru pour trouver un programme.
rem Code 9 : environnement incomplet. rc.5 : en cas d'erreur la fenetre attend une touche, pour qu'on puisse lire le
rem message avant qu'elle se ferme ; OSC_NO_PAUSE=1 supprime cette attente (scripts, tests).
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
"%SystemRoot%\System32\chcp.com" 65001 >nul
set "OSC_DIR=%~dp0"
set "OSC_PY="
if defined OSC_PYTHON if exist "%OSC_PYTHON%" set "OSC_PY=%OSC_PYTHON%"
if defined OSC_PY goto lancer
"%SystemRoot%\System32\where.exe" py >nul 2>nul
if errorlevel 1 goto chercher_python
rem MACRO-06 : "py" present mais sans Python 3.12 (code 103 du lanceur py) : on essaie un Python plus recent.
py -3.12 -c "pass" >nul 2>nul
if errorlevel 103 if not errorlevel 104 goto py_recent
py -3.12 -B -I "%OSC_DIR%lancer.py" %*
goto fin
:py_recent
rem rc.5 : sans 3.12, le plus recent des Python 3 du lanceur "py" convient s'il est en 3.12 ou plus (3.13, 3.14...).
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
if errorlevel 1 goto chercher_python
py -3 -B -I "%OSC_DIR%lancer.py" %*
goto fin
:chercher_python
for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe python 2^>nul') do call :candidat "%%P"
if defined OSC_PY goto lancer
echo Python 3.12 introuvable (3.12 ou plus recent requis). Voir LISEZMOI.md, section Depannage.
echo Python 3.12 or later was not found. Install it from python.org, or use the standalone Windows .exe from the release page. See README.md, Troubleshooting.
if not defined OSC_NO_PAUSE pause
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
if errorlevel 1 if not defined OSC_NO_PAUSE pause
exit /b %ERRORLEVEL%
