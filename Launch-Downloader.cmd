@echo off
setlocal
set "ENTRY=%~dp0scripts\hg_gui.py"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "PYTHONW=%~dp0.venv\Scripts\pythonw.exe"
if exist "%PYTHON%" (
    "%PYTHON%" -c "from PySide6 import QtWidgets" >nul 2>&1
    if not errorlevel 1 (
        if exist "%PYTHONW%" (
            start "" "%PYTHONW%" "%ENTRY%"
        ) else (
            "%PYTHON%" "%ENTRY%"
        )
        exit /b
    )
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 -c "from PySide6 import QtWidgets" >nul 2>&1
    if not errorlevel 1 goto launch_py
)
echo GUI dependencies are missing. From this project folder, run:
echo   uv venv --python 3.12
echo   uv pip install --python .venv\Scripts\python.exe -r requirements-gui.txt
echo See README.md for setup instructions.
pause
exit /b 1

:launch_py
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3 "%ENTRY%"
) else (
    py -3 "%ENTRY%"
)
