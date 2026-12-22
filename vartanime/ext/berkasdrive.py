# BerkasDrive resolver: nimegami.id download path → direct MP4.
# downloads() in plugins/nimegami.py emits the /<slug>-sub-indo/download/...
# path; the site 302s to vsys-srv.berkasdrive.com/hal/download/<uuid>,
# then 302s again to moldocloud.com/u/<id>/download/<uuid> (live 2026-12-22:
# BerkasDrive added this extra hop — school-days 360p/480p failed to resolve
# at all until moldocloud was allowlisted in _base.py), an HTML interstitial
# whose one file link points at /public/download/<uuid> — that URL 302s
# (once) to directdl.moldocloud.com and serves video/mp4. Every call
# re-fetches the interstitial fresh (the uuid hop is cheap; no caching).
import re
from urllib.parse import urlparse

from ..plugins._base import HEADERS, http_get

_HOSTS = {'berkasdrive.com', 'moldocloud.com', 'directdl.moldocloud.com'}


def _is_berkasdrive(url):
  host = (urlparse(url).hostname or '').lower()
  return host in _HOSTS or host.endswith('.berkasdrive.com') or \
    host.endswith('.moldocloud.com') or host == 'nimegami.id'


def scrape(url):
  # Input: nimegami /download/ path, or any berkasdrive hal/public URL.
  # Returns the direct MP4 URL (usually already on
  # direct-download.berkasdrive.com after redirects) or None.
  try:
    if not _is_berkasdrive(url):
      return None
    if url.startswith('/'):
      url = 'https://nimegami.id' + url
    host = (urlparse(url).hostname or '').lower()
    # direct-download host serves the file itself — already resolved.
    if host == 'direct-download.berkasdrive.com' or \
        host == 'directdl.moldocloud.com':
      return url
    # Interstitial step: fetch the page, lift the /public/download/ href.
    # ponytail (probe live 2026-12-22, Tensei Goblin ep2): URL nimegami
    # /download/... kini 302 LANGSUNG ke file MP4 di directdl.moldocloud.com
    # (200 video/mp4, tanpa interstitial) — http_get sudah ngikutin redirect,
    # jadi cek finalnya dulu sebelum cari href. Tanpa ini scrape() selalu
    # None buat semua mirror BerkasDrive nimegami ("cannot resolve").
    final0, st0, hd0, body = http_get(url, timeout=30, headers=HEADERS)
    ctype0 = (hd0.get('Content-Type') or '').lower()
    if st0 in (200, 206) and (ctype0.startswith('video/') or
            (urlparse(final0).hostname or '').lower().endswith('.moldocloud.com')):
      return final0
    text = body.decode('utf-8', 'replace')
    m = re.search(r'href="(https://[^"]*/public/download/[^"]+)"', text)
    if not m:
      return None
    # Follow the public hop — http_get already chased redirects via the
    # guarded opener, so the final URL is the direct-download MP4.
    final, status, _, _ = http_get(m.group(1), timeout=30, headers=HEADERS)
    if status in (200, 206):
      return final
    return None
  except Exception:
    return None
