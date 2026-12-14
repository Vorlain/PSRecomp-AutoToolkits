@echo off
set /p GAME_NAME="Enter PS1 Project Name (e.g. TinyTank): "
set /p DISC_PATH="Enter full path to PS1 .BIN/.ISO or SLUS EXE: "
python "%~dp0tools\auto_recomp_engine.py" "%GAME_NAME%" "%DISC_PATH%"
pause
