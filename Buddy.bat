@echo off
rem ---------------------------------------------------------------------------
rem  Buddy ko double-click se kholo. Terminal ki zaroorat nahi.
rem  Ye file aisa Python dhoondti hai jisme tkinter ho (window ke liye zaroori),
rem  phir window chupchap (pythonw) khol deti hai.
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

for %%V in (-3.11 -3.14 -3.12 -3.13 -3.10) do (
    py %%V -c "import tkinter" >nul 2>nul
    if not errorlevel 1 (
        start "" pyw %%V "main.py"
        exit /b 0
    )
)

py -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" pyw "main.py"
    exit /b 0
)

python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "main.py"
    exit /b 0
)

echo.
echo   Window nahi khul saki: koi bhi Python tkinter ke saath nahi mila.
echo   Python 3.11+ install karo (python.org) aur dobara try karo.
echo   Terminal wala mode phir bhi chalega:  py -3.11 main.py --console
echo.
pause
