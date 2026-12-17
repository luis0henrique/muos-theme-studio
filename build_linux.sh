#!/usr/bin/env sh
# Build a distributable folder in dist/MustardOSThemeStudio
set -e
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
pyinstaller --noconfirm MustardOSThemeStudio.spec
echo "Done: dist/MustardOSThemeStudio/MustardOSThemeStudio"
