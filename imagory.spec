# PyInstaller spec for Imagory.  Build with:  uv run pyinstaller imagory.spec
# Produces a versioned single-file build on Windows and Linux, and dist/Imagory.app on macOS.

import sys

sys.path.insert(0, SPECPATH)
from imagory import __version__

MACOS = sys.platform == "darwin"
NAME = "Imagory" if MACOS else f"Imagory-{__version__}"

# Qt modules Imagory never uses. QtMultimedia needs the QtNetwork binding even for local files.
QT_EXCLUDES = [
    f"PySide6.{name}"
    for name in (
        "QtQml",
        "QtQuick",
        "QtQuickWidgets",
        "QtQuickControls2",
        "QtSql",
        "QtTest",
        "QtXml",
        "QtSvgWidgets",
        "QtPdf",
        "QtPdfWidgets",
        "QtDBus",
        "QtOpenGL",
        "QtOpenGLWidgets",
        "QtConcurrent",
        "QtPrintSupport",
        "QtDesigner",
        "QtHelp",
        "QtUiTools",
        "QtNetworkAuth",
        "QtWebSockets",
        "QtBluetooth",
        "QtNfc",
        "QtPositioning",
        "QtSerialPort",
        "QtStateMachine",
        "QtCharts",
        "QtDataVisualization",
        "Qt3DCore",
    )
]

a = Analysis(
    ["imagory/__main__.py"],
    pathex=["."],
    binaries=[],
    datas=[("LICENSE", "."), ("THIRD_PARTY_LICENSES.txt", "."), ("assets", "assets")],
    hiddenimports=["pi_heif"],
    # pillow_heif is a dev-only dependency (it writes HEIC test fixtures); it bundles the GPLv2
    # x265 encoder and must never ship. The app decodes HEIC with pi_heif.
    # numpy and onnxruntime belong to the faces helper (extensions/faces), never the app.
    excludes=[
        "tkinter",
        "unittest",
        "pydoc",
        "pytest",
        "pillow_heif",
        "numpy",
        "onnxruntime",
        *QT_EXCLUDES,
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

if not MACOS:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=NAME,
        console=False,
        icon="assets/imagory.ico",
        upx=False,
        strip=False,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=NAME,
        console=False,
        upx=False,
        strip=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False, strip=False)
    app = BUNDLE(
        coll,
        name=f"{NAME}.app",
        icon="assets/imagory-256.png",
        bundle_identifier="app.imagory.desktop",
        version=__version__,
        info_plist={"LSMinimumSystemVersion": "14.0"},
    )
