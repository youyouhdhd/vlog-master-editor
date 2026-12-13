@echo off
setlocal
cd /d "%~dp0"
set "PATH=%~dp0bin;%PATH%"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
python -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
if not errorlevel 1 (
 set "RUN=python"
 goto launch
)
py -3 -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
if not errorlevel 1 (
 set "RUN=py -3"
 goto launch
)
echo Please install Python 3.9 or newer and add it to PATH.
pause
exit /b 1
:launch
echo Starting the local media room. Keep this window open while working.
where ffmpeg >nul 2>&1 || echo Missing ffmpeg. Install FFmpeg for full media previews.
where ffprobe >nul 2>&1 || echo Missing ffprobe. Install FFmpeg for media details and Live.
%RUN% server.py %*
if errorlevel 1 pause
