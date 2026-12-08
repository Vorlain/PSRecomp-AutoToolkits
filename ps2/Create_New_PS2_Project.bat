@echo off
title PS2Recomp New Project Generator
echo ============================================================
echo   PS2Recomp New Project Scaffolding (ISO or ELF -> Native C++)
echo ============================================================
set "INPUT_FILE=%~1"
if "%INPUT_FILE%"=="" set /p "INPUT_FILE=Drag & drop PS2 .ISO or SLUS_* ELF path here: "
set /p "NEW_DIR=Enter new output project folder path: "

mkdir "%NEW_DIR%\GameData" 2>nul
xcopy /E /I /Y "%~dp0ps2_baseline" "%NEW_DIR%\ps2_baseline" >nul
xcopy /E /I /Y "%~dp0ps2_cpp" "%NEW_DIR%\ps2_cpp" >nul
copy /Y "%~dp0CMakeLists.txt" "%NEW_DIR%\CMakeLists.txt" >nul
copy /Y "%~dp0.gitignore" "%NEW_DIR%\.gitignore" >nul

if /I "%~x1"==".iso" copy /Y "%INPUT_FILE%" "%NEW_DIR%\GameData\disc.iso" >nul
python "%~dp0tools\ps2_elf_recomp.py" "%INPUT_FILE%" "%NEW_DIR%"
cmake -S "%NEW_DIR%" -B "%NEW_DIR%\build" -A x64
python "%~dp0tools\auto_recomp_engine.py" "%NEW_DIR%"
pause
