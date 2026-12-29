# In-app updater: cek GitHub Release terbaru, download aset platform ini
# (Vartanime.exe / *.apk), verif SHA256 dari digest API GitHub, lalu:
#   windows -> helper process gantiin exe (exe yang jalan ke-lock OS) + restart
#   android -> panggil installer sistem lewat bridge Chaquopy (konstruktor
#              InstallerBridge di package app)
# Stdlib only. Platform dideteksi: android (Chaquopy) / win32 / linux.
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

REPO = 'Anuvartana/Vartanime'
API_URL = f'https://api.github.com/repos/{REPO}/releases/latest'
UA = 'Vartanime-Updater'
CHECK_TTL = 3600  # detik: hasil cek di-cache, jangan spam API tiap render

# ── Version: SATU sumber kebenaran buat build ini ─────────────────────────
# Prioritas: env VARTANIME_VERSION (test/override) → metadata paket
# (pyproject) → '0.0.0' (dev). Android: build.gradle versionName yang
# dikirim launcher lewat env sebelum start_server — kalau kosong, tetap
# '0.0.0' dan UI cuma nawarin update manual.
def _normalize(v):
  v = str(v).strip().lstrip('vV')
  m = re.match(r'(\d+)\.(\d+)\.(\d+)', v)
  if not m:
    return (0, 0, 0)
  return tuple(int(x) for x in m.groups())


def _version_from_java_property():
  # Android: MainActivity set system property "vartanime.version" dari
  # BuildConfig.VERSION_NAME sebelum backend start. Chaquopy: baca lewat
  # java.lang.System.getProperty. Di luar Android selalu None.
  try:
    from java import jclass
    v = jclass('java.lang.System').getProperty('vartanime.version')
    return str(v) if v else None
  except Exception:
    return None


def current_version():
  env = os.environ.get('VARTANIME_VERSION', '').strip()
  if env:
    return env.lstrip('vV')
  jv = _version_from_java_property()
  if jv and jv != '0.0.0':
    return jv.lstrip('vV')
  # __init__.__version__ = permukaan versi ke-6 (ikut dibump bareng
  # pyproject/version_info/app.json/package.json/build.gradle — grep
  # string versi lama buat nyari semuanya). Diprioritaskan dari metadata
  # karena metadata paket belum tentu kebawa rapi di exe PyInstaller.
  try:
    from . import __version__
    if __version__ and __version__ != '0.0.0':
      return __version__
  except Exception:
    pass
  try:
    from importlib.metadata import version as _pkg_version
    return _pkg_version('vartanime')
  except Exception:
    return '0.0.0'


def _parse_digest(digest):
  # GitHub API: "sha256:<hex>" atau kosong (rilis lama).
  if digest and digest.startswith('sha256:'):
    return digest[7:].lower()
  return None


def _asset_for(platform, assets):
  # Windows: Vartanime.exe persis. Android: *.apk pertama.
  if platform == 'windows':
    for a in assets:
      if a.get('name') == 'Vartanime.exe':
        return a
  elif platform == 'android':
    for a in assets:
      if (a.get('name') or '').endswith('.apk'):
        return a
  return None


def _user_summary(body):
  """Ambil seksi ringkasan user dari body release — bukan seluruh body.

  Format rilis (ngikutin v1.0.1): ada baris "Ringkasan singkat buat user:"
  terus bullet-bulletnya, sebelum seksi "Yang baru..." / "Catatan teknis".
  Modal update cuma nampilin ini; teknis (SHA256, versionCode) dibuang.
  Ga ada seksi itu → None, caller fallback ke body utuh.
  """
  if not body:
    return None
  lines = body.splitlines()
  start = None
  for i, ln in enumerate(lines):
    low = ln.strip().lower().lstrip('#').strip()
    if 'ringkasan' in low and 'user' in low:
      start = i + 1
      break
  if start is None:
    return None
  out = []
  for ln in lines[start:]:
    s = ln.strip()
    if not s:
      if out:
        break  # blank line pertama abis bullet = seksi berikutnya mulai
      continue
    low = s.lower()
    if low.endswith(':') and 'ringkasan' not in low and not s.startswith('-'):
      break  # heading seksi lain (Yang baru…/Catatan teknis…)
    out.append(s)
  return '\n'.join(out) or None


def parse_release(data, cur=None, platform=None):
  """data = JSON /releases/latest → dict buat UI, atau None kalau ga ada aset."""
  if cur is None:
    cur = current_version()
  if platform is None:
    platform = detect_platform()
  tag = (data.get('tag_name') or '').lstrip('vV')
  latest = _normalize(tag)
  here = _normalize(cur)
  asset = _asset_for(platform, data.get('assets') or [])
  if not asset:
    return None
  return {
    'version': tag,
    'current': cur,
    'update_available': latest > here,
    'name': asset.get('name'),
    'url': asset.get('browser_download_url'),
    'size': asset.get('size', 0),
    'sha256': _parse_digest(asset.get('digest')),
    # Modal cuma nampilin ringkasan user — teknisnya dibuang di sini;
    # fallback ke body utuh kalo rilisnya ga punya seksi itu.
    'notes': _user_summary(data.get('body')) or (data.get('body') or '').strip() or None,
    'html_url': data.get('html_url'),
    'platform': platform,
  }


def detect_platform():
  # Chaquopy: sys.platform == 'android'. Desktop exe: win32.
  if sys.platform == 'android':
    return 'android'
  if sys.platform.startswith('win'):
    return 'windows'
  return 'linux'


def _fetch_latest(platform=None, timeout=15):
  req = urllib.request.Request(API_URL, headers={'User-Agent': UA,
                                                   'Accept': 'application/vnd.github+json'})
  with urllib.request.urlopen(req, timeout=timeout) as r:
    return parse_release(json.loads(r.read().decode('utf-8')), platform=platform)


# ── State cek (cache TTL, tanpa timer/thread tambahan) ───────────────────
_lock = threading.Lock()
_cache = {'ts': 0, 'data': None, 'error': None}


def check(force=False):
  now = time.time()
  with _lock:
    fresh = _cache['data'] is not None and now - _cache['ts'] < CHECK_TTL
    if fresh and not force:
      return _cache['data']
    try:
      data = _fetch_latest()
      _cache.update(ts=now, data=data, error=None)
      return data
    except Exception as e:
      # ponytail: error ga di-cache — retry manual tetap bisa; UI diam aja
      # (null = ga ada info), jangan ganggu user pas offline.
      _cache.update(ts=now, error=str(e))
      return None


def status():
  info = check()
  if info is None:
    return {'current': current_version(), 'platform': detect_platform(),
            'update_available': False, 'error': _cache.get('error')}
  return info


# ── Download + verif ──────────────────────────────────────────────────────
def _download(url, dest, on_progress=None, timeout=120):
  req = urllib.request.Request(url, headers={'User-Agent': UA})
  with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, 'wb') as f:
    total = int(r.headers.get('Content-Length') or 0)
    done = 0
    while True:
      chunk = r.read(1024 * 256)
      if not chunk:
        break
      f.write(chunk)
      done += len(chunk)
      if on_progress:
        on_progress(done, total)
    return done, total


def _sha256_file(path):
  h = hashlib.sha256()
  with open(path, 'rb') as f:
    for chunk in iter(lambda: f.read(1024 * 256), b''):
      h.update(chunk)
  return h.hexdigest()


# ── Install ───────────────────────────────────────────────────────────────
def _install_windows(new_exe):
  """Exe yang lagi jalan ke-lock → helper cmd nunggu PID mati, ganti, restart.

  Urutan penting: helper ditulis + di-spawn DULU (dia nunggu), baru proses
  ini exit — kalau exit duluan, helper bisa jalan sebelum file ke-unlock
  dan rename gagal diam-diam. Exit-nya pakai os._exit: webview/server
  thread daemon nggak perlu cleanup rapi buat restart.
  """
  if not getattr(sys, 'frozen', False):
    # Dev mode (python -m vartanime): sys.executable = interpreter — jangan
    # pernah nimpa itu. Update cuma masuk akal di exe PyInstaller.
    return {'ok': False, 'error': 'Update exe cuma jalan di build Vartanime.exe (bukan dev mode).'}
  target = sys.executable  # exe PyInstaller yang sedang jalan
  # ponytail: helper .cmd di %TEMP% — simpel, tanpa proses kedua di bundle.
  tmp = os.environ.get('TMPDIR') or os.environ.get('TEMP') or os.path.expanduser('~')
  helper = os.path.join(tmp, 'vartanime-update.cmd')
  script = (
    '@echo off\r\n'
    f':wait\r\n'
    f'tasklist /FI "PID eq {os.getpid()}" 2>nul | find "{os.getpid()}" >nul\r\n'
    f'if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait)\r\n'
    f'move /y "{new_exe}" "{target}" >nul\r\n'
    f'start "" "{target}"\r\n'
  )
  with open(helper, 'w', encoding='utf-8', newline='') as f:
    f.write(script)
  subprocess.Popen(['cmd', '/c', helper], creationflags=0x08000000)  # CREATE_NO_WINDOW
  threading.Timer(0.6, lambda: os._exit(0)).start()
  return {'ok': True, 'restarting': True}


def _install_android(apk_path):
  # Bridge Java (InstallerBridge) yang nempel di MainActivity lewat
  # companion object — Python manggil static via jclass (Chaquopy).
  try:
    from java import jclass
    bridge = jclass('com.vartanime.app.UpdateBridge')
    bridge.installApk(apk_path)
    return {'ok': True, 'installing': True}
  except Exception as e:
    return {'ok': False, 'error': f'Bridge installer tidak tersedia: {e}'}


def _install(platform, path):
  if platform == 'windows':
    return _install_windows(path)
  if platform == 'android':
    return _install_android(path)
  return {'ok': False, 'error': 'Update otomatis belum didukung di platform ini.'}


# ── Job download (dipoll UI kayak /api/jobs) ──────────────────────────────
_job_lock = threading.Lock()
_job = {'status': 'idle', 'done': 0, 'total': 0, 'error': None, 'path': None}


def job():
  with _job_lock:
    return dict(_job)


def _set_job(**kw):
  with _job_lock:
    _job.update(kw)


def _work(url, expected_sha, platform, dest):
  _set_job(status='running', done=0, total=0, error=None, path=None)
  try:
    _download(url, dest, on_progress=lambda d, t: _set_job(done=d, total=t))
    if expected_sha:
      got = _sha256_file(dest)
      if got.lower() != expected_sha.lower():
        try:
          os.remove(dest)  # file korup jangan disimpan buat retry membabi buta
        except OSError:
          pass
        _set_job(status='failed', error='SHA256 tidak cocok — download mungkin korup/rusak.')
        return
    _set_job(status='done', path=dest)
  except Exception as e:
    _set_job(status='failed', error=str(e))


def start_update(info=None):
  """Mulai download di thread. Balik dict job sekarang (atau error)."""
  with _job_lock:
    if _job['status'] == 'running':
      return {'ok': False, 'error': 'Update lagi jalan.', 'job': dict(_job)}
  info = info or check()
  if not info or not info.get('url'):
    return {'ok': False, 'error': 'Info update tidak tersedia.'}
  platform = info.get('platform') or detect_platform()
  tmp = os.environ.get('TMPDIR') or os.environ.get('TEMP') or os.path.expanduser('~')
  ext = '.apk' if platform == 'android' else '.exe'
  dest = os.path.join(tmp, f'vartanime-update{ext}')
  threading.Thread(target=_work,
                   args=(info['url'], info.get('sha256'), platform, dest),
                   daemon=True).start()
  return {'ok': True, 'job': job()}


def apply():
  """Setelah download done: install. Windows → restart; Android → installer."""
  with _job_lock:
    if _job['status'] != 'done' or not _job.get('path'):
      return {'ok': False, 'error': 'Belum ada file update yang siap.'}
    platform = detect_platform()
    path = _job['path']
  result = _install(platform, path)
  if result.get('ok'):
    _set_job(status='idle')  # reset biar ga kepake dua kali
  return result
