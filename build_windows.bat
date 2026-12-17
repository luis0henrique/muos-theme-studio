@echo off
REM Build a distributable folder in dist\MustardOSThemeStudio
python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python -m pytest -q
pyinstaller --noconfirm MustardOSThemeStudio.spec
echo.
echo Done: dist\MustardOSThemeStudio\MustardOSThemeStudio.exe
