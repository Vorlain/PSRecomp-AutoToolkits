@echo off
set /p PROJ_DIR="Enter Recomp Project Folder (e.g. D:\Recompile Projects\TinyTank_Recomp): "
cd /d "%PROJ_DIR%"
for %%F in ("build\Release\*_Recomp.exe") do "%%F" "GameData\BOOT.EXE"
pause
