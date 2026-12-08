@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (py -3 -m venv .venv) else (python -m venv .venv)
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from rapid_collage.media import binary; print(binary('ffmpeg')); print(binary('ffprobe'))"
if errorlevel 1 echo Install FFmpeg and FFprobe on PATH or in tools. See README.
echo Run launch.bat to start.
pause
exit /b 0
:failed
echo Setup failed. Install Python 3.11 or newer and try again.
pause
exit /b 1
