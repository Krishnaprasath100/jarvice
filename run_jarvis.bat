@echo off
setlocal
cd /d "%~dp0"
if not defined JARVIS_DATA set "JARVIS_DATA=%~dp0..\jarvis_data"
set "PIP_CACHE_DIR=%JARVIS_DATA%\pip_cache"
set "PLAYWRIGHT_BROWSERS_PATH=%JARVIS_DATA%\playwright"
set "HF_HOME=%JARVIS_DATA%\hf_cache"
set "TORCH_HOME=%JARVIS_DATA%\torch_cache"
set "TMP=%JARVIS_DATA%\tmp"
set "TEMP=%JARVIS_DATA%\tmp"
if not exist "%JARVIS_DATA%\tmp" mkdir "%JARVIS_DATA%\tmp"
set "JARVIS_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%JARVIS_PYTHON%" set "JARVIS_PYTHON=python"
"%JARVIS_PYTHON%" -u "%~dp0main.py" %*
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
    echo JARVIS could not run. Check the error above and run python setup.py with the project interpreter.
    pause
)
endlocal & exit /b %JARVIS_EXIT%
