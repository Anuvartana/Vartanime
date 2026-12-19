# Cross-platform mpv installer.
import os
import sys
import json
import shutil
import subprocess
from pathlib import Path
from tuiko import style
from .plugins._base import http_download, http_get
from .ui import Palette

if sys.platform == "win32":
  BASE = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local')) / "Vartanime"
else:
  BASE = Path.home() / ".local" / "share" / "vartanime"
MPV_DIR = BASE / "mpv"

# Official Windows mpv builds (mpv.io/installation links here). Assets look like
# mpv-x86_64-<tag>-git-<hash>.7z — skip the -v3-/mpv-dev-/i686 variants.
MPV_RELEASES_API = "https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest"
Z7R_URL = "https://www.7-zip.org/a/7zr.exe"


def _download(url, dest, desc="Downloading"):
  dest = Path(dest)
  try:
    http_download(url, dest, desc, timeout=120)
    return True
  except Exception as e:
    print(style(f"✘ Download failed: {e}", Palette.error))
    return False


def _latest_mpv_url():
  # Resolved at install time so we always get the newest build (no pinned tag).
  _, _, _, body = http_get(MPV_RELEASES_API, timeout=30)
  rel = json.loads(body)
  assets = [a for a in rel.get("assets", [])
            if a["name"].startswith("mpv-x86_64-")
            and "-v3-" not in a["name"] and a["name"].endswith(".7z")]
  return assets[0]["browser_download_url"] if assets else None


def _find_7z():
  found = shutil.which("7z") or shutil.which("7za")
  if found:
    return found
  for p in (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
    if os.path.exists(p):
      return p
  return None


def _extract(archive, dest):
  # System 7-Zip first; else standalone 7zr.exe. mpv's .7z is plain LZMA, so
  # the reduced 7zr build extracts it (verified against the shinchiro builds).
  z7 = _find_7z()
  if z7:
    subprocess.run([z7, "x", str(archive), f"-o{dest}", "-y"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  if (dest / "mpv.exe").exists():
    return True

  z7r = BASE / "7zr.exe"
  if not _download(Z7R_URL, z7r, "Downloading 7-Zip extractor"):
    return False
  subprocess.run([str(z7r), "x", str(archive), f"-o{dest}", "-y"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  z7r.unlink(missing_ok=True)
  return (dest / "mpv.exe").exists()


def _install_windows():
  BASE.mkdir(parents=True, exist_ok=True)
  try:
    mpv_url = _latest_mpv_url()
  except Exception as e:
    print(style(f"✘ Failed to resolve mpv release: {e}", Palette.error))
    return False
  if not mpv_url:
    print(style("✘ No mpv Windows build in latest release", Palette.error))
    return False

  mpv_7z = BASE / "mpv.7z"
  if not _download(mpv_url, mpv_7z, "Downloading MPV"):
    return False

  print(style("Extracting...", Palette.primary))
  MPV_DIR.mkdir(exist_ok=True)
  ok = _extract(mpv_7z, MPV_DIR)
  mpv_7z.unlink(missing_ok=True)
  print(style("✓ mpv installed" if ok else "✘ Extraction failed",
              Palette.success if ok else Palette.error))
  return ok


def main():
  print(style("📺 Vartanime - MPV Setup", 1, Palette.primary))
  print()

  if shutil.which("mpv"):
    print(style("✓ mpv already in PATH", Palette.success))
    return

  if sys.platform == "win32":
    ok = _install_windows()
  else:
    print(style("Install mpv manually: apt install mpv / brew install mpv", Palette.warning))
    ok = False

  if not ok:
    print(style("Install mpv manually:", Palette.warning))
    print("  Windows: https://mpv.io/installation/")
    print("  macOS:   brew install mpv")
    print("  Linux:   apt install mpv")
    sys.exit(1)

  print(style("✓ Setup complete!", 1, Palette.success))


if __name__ == "__main__":
  main()
