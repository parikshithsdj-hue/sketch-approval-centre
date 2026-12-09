@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto usepython
py -3 launch.py start
goto end
:usepython
python launch.py start
:end
if errorlevel 1 echo Install Python 3.9 or newer, then open this launcher again.
pause
