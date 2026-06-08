@echo off
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
set "VENV_DIR=%SCRIPT_DIR%.venv"

echo === Setting up Gen Spec Demo ===

if not exist "%VENV_DIR%" (
    echo Creating virtual environment...
    python -m venv "%VENV_DIR%"
)

echo Activating virtual environment...
call "%VENV_DIR%\Scripts\activate.bat"

echo Upgrading pip...
python -m pip install --upgrade pip

echo Installing dependencies...
pip install -r "%SCRIPT_DIR%requirements.txt"

if not exist "%SCRIPT_DIR%.env" (
    if exist "%SCRIPT_DIR%.env.example" (
        echo Copying .env from example...
        copy "%SCRIPT_DIR%.env.example" "%SCRIPT_DIR%.env"
        echo Created .env from .env.example - edit it with your API keys.
    )
)

echo.
echo === Setup complete ===
echo.
echo To activate the environment:
echo   %VENV_DIR%\Scripts\activate.bat
echo.
echo Quick start:
echo   python -m src.main all data/example.pdf -o output/my_doc
echo.
pause
