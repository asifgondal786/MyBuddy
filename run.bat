@echo off
rem ---------------------------------------------------------------------------
rem  Buddy — console se chalane ke liye (args aage pass hote hain, error dikhta hai).
rem  python main.py ki jagah:  run.bat --doctor
rem  Sirf window chahiye to "Buddy.bat" par double-click karo.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"
set "PY="

for %%V in (-3.11 -3.14 -3.12 -3.13 -3.10) do (
    if not defined PY (
        py %%V -c "import tkinter" >nul 2>nul
        if not errorlevel 1 set "PY=py %%V"
    )
)
if not defined PY (
    py -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PY=py"
)
if not defined PY (
    python -c "import tkinter" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)

if not defined PY (
    echo.
    echo   Koi Python tkinter ke saath nahi mila.
    echo   Python 3.11+ install karo ^(python.org^) - window ke liye tkinter zaroori hai.
    echo   Terminal wala mode phir bhi chalega:  py -3.11 main.py --console
    echo.
    exit /b 1
)

%PY% main.py %*
