#!/usr/bin/env python3
# Build Vartanime.exe with PyInstaller --onefile (pywebview GUI entry).
#
# Usage:
#   uv sync   # installs pywebview (runtime) + pyinstaller (dev)
#   uv run python build_exe.py
import importlib.util
import shutil
import struct
import subprocess
import sys
from pathlib import Path

UI_DIST = Path("app/dist")
if not (UI_DIST / "index.html").exists():
  print("❌ app/dist tidak ada. Build dulu: cd app && npx expo export --platform web")
  sys.exit(1)

if importlib.util.find_spec("PyInstaller") is None:
  print("❌ PyInstaller not found. Install: uv sync")
  sys.exit(1)

# Remove stale output and use --clean: PyInstaller's analysis cache keeps files
# that no longer exist (e.g. removed modules), which breaks the built EXE.
for d in ['dist', 'build']:
  shutil.rmtree(d, ignore_errors=True)

# Wrap app/assets/icon.png in an ICO container (Vista+ renders PNG-compressed
# icon entries). Stdlib only — no Pillow needed.
ICON_PNG = Path("app/assets/icon.png")
ICO = Path("build/Vartanime.ico")
if ICON_PNG.exists():
  png = ICON_PNG.read_bytes()
  ICO.parent.mkdir(exist_ok=True)
  ICO.write_bytes(struct.pack('<HHH', 0, 1, 1)
                  + struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(png), 22)
                  + png)

VERSION_FILE = Path("version_info.txt")  # exe version metadata, reduces AV false positives

PYINSTALLER_ARGS = [
  sys.executable, "-m", "PyInstaller",
  "--clean",
  "--onefile",
  "--noconsole",
  "--specpath", "build",
  "--name", "Vartanime",
]
if ICO.exists():
  # Absolute paths: --specpath makes PyInstaller resolve relative file args
  # against build/, not the cwd (same trap as --add-data below).
  PYINSTALLER_ARGS += ["--icon", str(ICO.resolve())]
if VERSION_FILE.exists():
  PYINSTALLER_ARGS += ["--version-file", str(VERSION_FILE.resolve())]
PYINSTALLER_ARGS += [
  # dynamic imports — PyInstaller can't auto-detect these
  # (server._providers() loads vartanime.plugins.* via pkgutil/importlib)
  "--hidden-import", "cryptography",  # try/except import
  "--hidden-import", "vartanime.plugins.animasu",
  "--hidden-import", "vartanime.plugins.anoboy",
  "--hidden-import", "vartanime.plugins.nimegami",
  "--hidden-import", "vartanime.plugins.oploverz",
  "--hidden-import", "vartanime.plugins.otakudesu",
  "--hidden-import", "vartanime.ext.berkasdrive",
  "--hidden-import", "vartanime.ext.blogger",
  "--hidden-import", "vartanime.ext.filedon",
  "--hidden-import", "vartanime.ext.gdrive",
  "--hidden-import", "vartanime.ext.megaNZ",
  "--hidden-import", "vartanime.ext.pdrain",
  "--hidden-import", "vartanime.ext.yourupload",
  "--hidden-import", "vartanime.server",
  "--hidden-import", "vartanime.update",  # di-import server._update (updater)
  "--hidden-import", "vartanime.app",
  "--hidden-import", "webview.platforms.edgechromium",
  # RN web build (react-native-web; static files diserve vartanime.server.
  # _STATIC_DIR is relative to __file__, so it resolves to _MEIPASS/app/dist)
  # Absolute source path: --specpath makes PyInstaller resolve relative
  # --add-data sources against build/, not the cwd — app\dist would miss.
  "--add-data", f"{UI_DIST.resolve()};app/dist",
  "vartanime/app.py"
]

if __name__ == "__main__":
  # stdout runner Windows bisa cp1252 (bukan UTF-8) — emoji di print()
  # bikin UnicodeEncodeError sebelum PyInstaller jalan. Paksa UTF-8.
  import sys as _sys
  if _sys.stdout.encoding and _sys.stdout.encoding.lower() != 'utf-8':
    _sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    _sys.stderr.reconfigure(encoding='utf-8', errors='replace')
  print("⚙ Building Vartanime.exe with PyInstaller...")
  subprocess.run(PYINSTALLER_ARGS, check=True)
  exe = Path("dist/Vartanime.exe")
  if exe.exists():
    size_mb = exe.stat().st_size / 1_000_000
    print(f"\n✅ {exe} ({size_mb:.1f} MB)")
  else:
    print("\n⚠ Build selesai tapi file gak ditemukan. Cek dist/")
