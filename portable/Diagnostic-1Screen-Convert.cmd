@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 Rob.nvr
rem 1Screen Convert : verifie l'installation sans ouvrir de fenetre et sans rien modifier.
rem rc.5 : la fenetre attend toujours une touche a la fin, pour qu'on puisse lire le resultat (sauf OSC_NO_PAUSE=1).
setlocal
set "OSC_PAUSE_FIN="
if not defined OSC_NO_PAUSE set "OSC_PAUSE_FIN=1"
set "OSC_NO_PAUSE=1"
call "%~dp01Screen-Convert.cmd" --diagnostic
if defined OSC_PAUSE_FIN pause
exit /b %ERRORLEVEL%
