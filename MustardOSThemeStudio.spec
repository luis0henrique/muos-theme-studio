# PyInstaller spec - build with:  pyinstaller MustardOSThemeStudio.spec
# Produces dist/MustardOSThemeStudio/ (one-folder build: fast start-up, easy to inspect).
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("resources", "resources"),
        ("mustard_studio/core/data", "mustard_studio/core/data"),
        ("docs", "docs"),
        ("LICENSE", "."),
    ],
    hiddenimports=collect_submodules("mustard_studio") + ["PySide6.QtSvg"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MustardOSThemeStudio", console=False,
          icon="resources/app-icon.ico", upx=False)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="MustardOSThemeStudio", upx=False)
