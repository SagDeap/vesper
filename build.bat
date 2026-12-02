@echo off
cd /d "%~dp0"
python -m pip install -r requirements-dev.txt || goto :error
python tools\build.py || goto :error
pause
exit /b 0
:error
echo Build failed.
pause
exit /b 1
