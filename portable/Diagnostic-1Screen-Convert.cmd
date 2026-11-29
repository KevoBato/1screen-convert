@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Copyright (C) 2026 Rob.nvr
rem 1Screen Convert : verifie l'installation sans ouvrir de fenetre et sans rien modifier.
setlocal
call "%~dp01Screen-Convert.cmd" --diagnostic
exit /b %ERRORLEVEL%
