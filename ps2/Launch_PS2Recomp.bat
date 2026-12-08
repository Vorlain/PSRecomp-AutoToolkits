@echo off
title PS2Recomp Auto-Toolkit Launcher
echo ============================================================
echo   PS2Recomp Auto-Toolkit (Static ELF-to-C++ Bring-Up Engine)
echo ============================================================
set "PROJ_DIR=%~1"
if "%PROJ_DIR%"=="" set /p "PROJ_DIR=Enter target PS2 recomp project folder path: "
python "%~dp0tools\auto_recomp_engine.py" "%PROJ_DIR%"
pause
