# HTTP JSON API + static hosting for the React GUI. Stdlib only.
import gzip as _gzip
import hashlib
import glob
import importlib
import io
import json
import mimetypes
import os
import pkgutil
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .downloads import (
  _compatible_servers, _download_mega, _download_pdrain, _expand_blogger_options,
  _is_mega_link, _safe_name,
)
from . import discovery
from . import history as _history
from . import plugins
from .resolve import candidates as _resolve_candidates, resolve as _resolve_urls
from .ext import berkasdrive, blogger, filedon, gdrive, megaNZ, pdrain, yourupload
from .ext.megaNZ import _is_faststart, _mega_fid, _moov_complete
from .plugins._base import HEADERS, http_download, http_stream, resolve_url
from . import update as _update

_DL_DIR = os.path.join(os.path.expanduser("~"), "Downloads")
# Embedded player (Kotlin/JavaFX) cache: downloads the full file first — MP4
# providers without faststart (moov at end) can't start a range stream,
# but a local file can. name = sha1(server_url) -> dedupe + resume.
_PLAY_CACHE = os.path.join(os.path.expanduser("~"), ".vartanime", "play")
# Active mega streams for browser playback: id → {path, stop, thread, file_size, ts}
_mega_streams = {}
_mega_stream_seq = [0]
_mega_stream_lock = threading.Lock()
_MEGA_STREAM_TTL = 600  # detik: entry mati + thread selesai dibuang (reaper ringan)

def _reap_mega_streams():
  # ponytail: dipanggil dari _mega_progress + registrasi stream baru — tanpa
  # timer/thread tambahan. Buang entry yang thread-nya mati DAN ts > TTL,
  # sekalian hapus temp file-nya (kebocoran disk %TEMP% kalau tidak).
  now = time.time()
  with _mega_stream_lock:
    stale = [(sid, info) for sid, info in _mega_streams.items()
             if not info['thread'].is_alive() and now - info.get('ts', now) > _MEGA_STREAM_TTL]
    for sid, _ in stale:
      _mega_streams.pop(sid, None)
  for _, info in stale:
    try:
      os.remove(info['path'])
    except OSError:
      pass
# Buffer threshold buat /api/play Mega: stream baru dikasih ke player setelah
# buffer ini penuh (biar playable). Frontend poll /api/mega-progress/<sid>
# buat nunjukin persen buffering-nya — persen dihitung dari target ini
# (buffer_target), BUKAN dari file_size (file 250MB bakal diam di 1-3%).
_MEGA_READY_BYTES = 8 * 1024 * 1024
_MEGA_READY_TIMEOUT = 120  # detik nunggu buffer pertama sebelum timeout
# Probe faststart buat /api/play-cache: baca segini di depan file buat cek
# moov ada di depan (streamable) atau di belakang (harus full download).
_PLAY_PROBE_BYTES = 1024 * 1024
# ui/ (React web Vite) REMOVED — desktop GUI now uses the RN web build from `app/`
# (react-native-web via expo export --platform web). ui/dist replaced by app/dist.
_STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "dist")

# Windows sering nggak punya entri MIME buat .ttf/.woff → guess_type() = None →
# octet-stream → FontFace di web (Firefox) nolak dan app nggak pernah render
# (App return null selama fontsLoaded false). Daftarkan manual.
for _ext, _type in (
    ('.ttf', 'font/ttf'), ('.otf', 'font/otf'),
    ('.woff', 'font/woff'), ('.woff2', 'font/woff2'),
):
  mimetypes.add_type(_type, _ext)

_jobs = {}  # job_id → status dict (frontend polls /api/jobs)
_jobs_lock = threading.Lock()
_JOBS_KEEP = 30  # finished jobs kept for toast history; running never pruned

def _prune_jobs_locked():
  # ponytail: simple count-based prune, no TTL timers (user preference: zero-overhead)
  excess = len(_jobs) - _JOBS_KEEP
  if excess <= 0:
    return
  for jid in sorted(_jobs):
    if excess <= 0:
      break
    if _jobs[jid].get('status') != 'running':
      del _jobs[jid]
      excess -= 1
_job_seq = [0]


_PROVIDERS = None

def _providers():
  global _PROVIDERS
  if _PROVIDERS is None:
    _PROVIDERS = [m.name for m in pkgutil.iter_modules(plugins.__path__)
                  if not m.name.startswith('_')]
  return _PROVIDERS


def _load_plugin(name):
  return importlib.import_module(f"vartanime.plugins.{name}")


def _same_host(url, base):
  # SSRF guard: client-supplied URLs may only point at the provider's own host.
  try:
    return bool(base) and urlparse(url).hostname == urlparse(base).hostname
  except ValueError:
    return False


class _JobBar:
  # Tiny agg shim: per-job byte totals feed the jobs dict (frontend polls).
  def __init__(self, jid):
    self.jid = jid

  def add_total(self, key, n):
    with _jobs_lock:
      _jobs[self.jid]["total"] = n

  def add_done(self, n):
    with _jobs_lock:
      _jobs[self.jid]["done"] += n


def _quality_of(label):
  # "[720p] Blogger 1" -> '720p'; no bracket/no height -> None (best available).
  m = re.match(r'\[(720p|480p|360p)\]', (label or '').strip(), re.I)
  return m.group(1).lower() if m else None


# Satu-satunya tempat routing ext. Urutan penting: mega dulu (label non-Mega
# yang redirect ke Mega disengaja TIDAK diteruskan ke Mega di jalur _play —
# lihat komentar di _play), lalu host spesifik. Return (kind, scraper|None):
# mega -> scraper None (jalur download/stream Mega beda sendiri).
def pick_scraper(server_url, label):
  low = (label or '').lower()
  url_low = (server_url or '').lower()
  if 'mega' in low or _is_mega_link(server_url):
    return ('mega', None)
  if 'blogger' in low or 'blogger.com/video.g' in url_low:
    return ('blogger', lambda u: blogger.scrape(u, _quality_of(label)))
  if 'yourupload' in low or 'yourupload.com' in url_low:
    return ('yourupload', yourupload.scrape)
  if 'filedon' in low or 'filedon.co' in url_low:
    return ('filedon', filedon.scrape)
  if 'berkasdrive' in low or 'berkasdrive' in url_low or ('/download/' in url_low and 'nimegami' in url_low):
    return ('berkasdrive', berkasdrive.scrape)
  if 'gdrive' in low or 'gdriveplayer' in url_low or 'drive.google.com' in url_low or 'xtwap' in url_low or 'gdplayer' in url_low:
    return ('gdrive', gdrive.scrape)
  return ('pdrain', pdrain.scrape)


def _dl_worker(jid, server_url, title, label=''):
  out = io.StringIO()
  agg = _JobBar(jid)
  try:
    kind, scraper = pick_scraper(server_url, label)
    if kind == 'mega':
      dest, size, reason = _download_mega(server_url, _safe_name(title), _DL_DIR,
                                          out=out, agg=agg)
    else:
      dest, size, reason = _download_pdrain(server_url, _safe_name(title), _DL_DIR,
                                            out=out, agg=agg, scraper=scraper)
  except Exception as e:
    dest, size, reason = None, 0, str(e)
  with _jobs_lock:
    j = _jobs[jid]
    j["status"] = "failed" if reason else "done"
    if reason:
      j["error"] = reason
    else:
      j["dest"], j["size"] = dest, size
    _prune_jobs_locked()


def _probe_faststart(direct_url):
  # Probe 1MB pertama file buat nentuin streamable: moov di depan + lengkap
  # = faststart, player bisa mulai dari range stream tanpa download utuh.
  # Return (faststart: bool, total_size | 0). Gagal probe → (False, 0) =
  # caller fallback ke full download (aman, bukan error).
  try:
    with http_stream(direct_url, timeout=30, headers={**HEADERS, 'Range': f'bytes=0-{_PLAY_PROBE_BYTES - 1}'}) as r:
      head = r.read(_PLAY_PROBE_BYTES)
      total = 0
      cr = r.headers.get('Content-Range') or ''
      if '/' in cr:
        try:
          total = int(cr.rsplit('/', 1)[-1])
        except ValueError:
          total = 0
      if not total:
        try:
          total = int(r.headers.get('Content-Length') or 0)
        except ValueError:
          total = 0
    return bool(head and _is_faststart(head) and _moov_complete(head)), total
  except Exception:
    return False, 0


def _play_host_first(server_url, label):
  # Urutan historis _play (pra-refactor): host spesifik DULU, mega-substring
  # belakangan. Penting: URL nimegami mengandung substring "mega"
  # (ni-mega-mi) — kalau mega dicek duluan, opsi BerkasDrive nimegami
  # salah-route ke mega stream (regresi ketahuan smoke 2026-12-22).
  # Mega di sini HANYA dari substring 'mega' langsung di label/URL —
  # _is_mega_link (redirect desustream) SENGAJA tidak dipakai: opsi non-Mega
  # yang redirect ke Mega harus error eksplisit, bukan fallback diam-diam.
  low = (label or '').lower()
  url_low = (server_url or '').lower()
  if 'blogger' in low or 'blogger.com/video.g' in url_low:
    return 'blogger'
  if 'yourupload' in low or 'yourupload.com' in url_low:
    return 'yourupload'
  if 'filedon' in low or 'filedon.co' in url_low:
    return 'filedon'
  if 'berkasdrive' in low or 'berkasdrive' in url_low or ('/download/' in url_low and 'nimegami' in url_low):
    return 'berkasdrive'
  if 'mega' in low or 'mega' in url_low:
    return 'mega'
  if 'gdrive' in low or 'gdriveplayer' in url_low or 'drive.google.com' in url_low or 'xtwap' in url_low or 'gdplayer' in url_low:
    return 'gdrive'
  return 'pdrain'


def _play_direct_url(server_url, label):
  # Resolve server_url → direct file URL via scraper yang sama kayak _play.
  # Return None kalo nggak ke-resolve / jalur Mega (Mega nggak punya direct
  # URL — decrypt stream-nya beda, tetap full-download di play-cache).
  kind, scraper = pick_scraper(server_url, label)
  if kind == 'mega':
    return None
  return scraper(server_url)


def _stream_headers(url, range_header=None):
  # Header buat fetch stream final — dipakai _probe_playable DAN
  # _proxy_stream biar probe nggak false-negative di host yang butuh
  # Referer khusus (gdplayer/googlevideo 403 tanpa Referer yang bener,
  # padahal URL-nya sehat pas diputer lewat proxy).
  # Always keep the browser UA — a bare {'Range': ...} dict replaces
  # the default headers; CDNs (xtwap et al) 403 requests without a UA.
  headers = {**HEADERS, **({'Range': range_header} if range_header else {})}
  if 'gdplayer' in url:
    headers = {**headers,
               'Referer': 'https://gdplayer.to/',
               'Origin': 'https://gdplayer.to'}
  if 'googlevideo.com' in url:
    headers = {**headers,
               'Referer': 'https://youtube.googleapis.com/',
               'Origin': 'https://youtube.googleapis.com'}
  return headers


def _probe_playable(direct_url):
  # Range-probe URL final sebelum /api/play bilang sukses: scraper bisa
  # balik URL yang upstream-nya mati (vidcache 500, CDN takedown) — tanpa
  # probe ini frontend nganggap resolved lalu playernya layar kosong,
  # dan loop fallback opsi/resolusi lain nggak pernah jalan. 206/200 =
  # playable; error/status lain = False. HTTPS-only via http_stream
  # (allowlist SSRF di _base._open berlaku).
  try:
    with http_stream(direct_url, timeout=15, headers=_stream_headers(direct_url, 'bytes=0-0')) as r:
      return r.status in (200, 206)
  except Exception:
    return False


def _play_cache_worker(jid, server_url, label):
  # Embedded player (JavaFX) dulu butuh FULL file — tapi kalo file-nya
  # faststart (moov di depan), range stream /api/stream cukup: job langsung
  # "done" dengan dest = stream URL lokal, tanpa ngunduh 200MB dulu.
  # Non-faststart → full download ke cache (fallback lama), job-nya bawa
  # estimasi ukuran (total) + mode biar client bisa.warning sebelum mulai.
  # Cache hit (sha1) tetap instant dari disk.
  h = hashlib.sha1(server_url.encode()).hexdigest()[:16]
  out = io.StringIO()
  agg = _JobBar(jid)
  mode = 'download'
  try:
    import glob
    existing = glob.glob(os.path.join(_PLAY_CACHE, h + ".*"))
    if existing:
      dest, size, reason = existing[0], os.path.getsize(existing[0]), None
      mode = 'cache'
    else:
      # Faststart? Probe direct URL-nya — streamable = ga usah download utuh.
      kind, scraper = pick_scraper(server_url, label)
      direct = None if kind == 'mega' else scraper(server_url)
      fast, total = _probe_faststart(direct) if direct else (False, 0)
      if fast and direct:
        dest = '/api/stream?url=' + quote(direct, safe='')
        size, reason, mode = total, None, 'stream'
      elif kind == 'mega':
        dest, size, reason = _download_mega(server_url, h, _PLAY_CACHE, out=out, agg=agg)
      elif direct:
        # Scrape probe di atas dipakai ulang buat download — http_download
        # langsung ke final_url itu, bukan resolve ulang. direct URL dari
        # scraper bisa expired/signed; probe HTTP baru jalan <1 menit lalu.
        dest = os.path.join(_PLAY_CACHE, h + '.mp4')
        size = http_download(direct, dest,
                             f"⬇ Downloading {label}...",
                             out=out,
                             on_total=(lambda n: agg.add_total(label, n)) if agg else None,
                             on_bytes=(lambda n: agg.add_done(n)) if agg else None)
        reason = None
      else:
        dest, size, reason = _download_pdrain(server_url, h, _PLAY_CACHE,
                                              out=out, agg=agg, scraper=scraper)
  except Exception as e:
    dest, size, reason = None, 0, str(e)
  with _jobs_lock:
    j = _jobs[jid]
    j["status"] = "failed" if reason else "done"
    j["mode"] = mode
    if reason:
      j["error"] = reason
    else:
      j["dest"], j["size"] = dest, size
      if mode == 'download':
        # Estimasi ukuran buat warning client: total dari probe (0 = nggak
        # ketahuan, client tampilkan "ukuran tidak diketahui").
        if 'total' in locals() and total:
          j["total"] = total
    _prune_jobs_locked()



# Hide dead Mega download options: MEGA API returns -16/-6 for files that
# were deleted or blocked at the source. Verify label-mega options (cheap:
# cached 600s); keep unknown (network hiccup) - better a dead option than
# a missing live one. gdrive/xtwap are skipped: tokens are single-use,
# checking them would burn the link.
_MEGA_ALIVE = {}
_MEGA_ALIVE_TTL = 600

def _mega_alive(server_url):
  hit = _MEGA_ALIVE.get(server_url)
  if hit and time.monotonic() - hit[0] < _MEGA_ALIVE_TTL:
    return hit[1]
  try:
    cur = resolve_url(server_url, timeout=15)
    _, fid = _mega_fid(cur)
    if fid is None:
      alive = False
    else:
      err = []
      info = megaNZ._fetch_file_info(fid, err=err)
      alive = info is not None or not err
  except Exception:
    alive = True  # unknown -> keep
  _MEGA_ALIVE[server_url] = (time.monotonic(), alive)
  return alive

def _filter_live(options):
  # Probe a single mega option per episode and apply its verdict to all of
  # them: same-upload file sets usually share the same fate, and it keeps
  # the probe to ONE MEGA API call. Non-mega options (pdrain/gdrive/xtwap)
  # stay as-is - gdrive/xtwap tokens are single-use, can't be probed.
  idx = [i for i, o in enumerate(options) if 'mega' in o['label'].lower()]
  if not idx:
    return options
  if _mega_alive(options[idx[0]]['url']):
    return options
  return [o for i, o in enumerate(options) if i not in idx]

class _Handler(BaseHTTPRequestHandler):
  def log_message(self, *a):
    pass

  def _json(self, code, obj):
    body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
    try:
      self.send_response(code)
      self.send_header('Content-Type', 'application/json; charset=utf-8')
      self.send_header('Access-Control-Allow-Origin', '*')
      self.send_header('Content-Length', str(len(body)))
      self.end_headers()
      self.wfile.write(body)
    except OSError:
      pass  # client aborted connection (BrokenPipe/ConnectionAborted/Reset) — nothing to send to

  def _err(self, e):
    self._json(500, {'error': str(e)})

  def _body(self):
    n = int(self.headers.get('Content-Length', 0) or 0)
    return json.loads(self.rfile.read(n) or b'{}')

  def do_GET(self):
    p = urlparse(self.path)
    if p.path.startswith('/api/mega-stream/'):
      try:
        sid = int(p.path.split('/')[-1])
      except ValueError:
        return self._json(404, {'error': 'bad stream id'})
      return self._serve_mega_stream(sid)
    if p.path.startswith('/api/mega-progress/'):
      try:
        sid = int(p.path.split('/')[-1])
      except ValueError:
        return self._json(404, {'error': 'bad stream id'})
      return self._mega_progress(sid)
    if p.path.startswith('/api/mega-cancel/'):
      try:
        sid = int(p.path.split('/')[-1])
      except ValueError:
        return self._json(404, {'error': 'bad stream id'})
      return self._mega_cancel(sid)
    if p.path == '/api/stream':
      # Range proxy for direct-URL resolvers (pdrain/gdrive): pixeldrain et al
      # block browser fingerprints (403) → the backend fetches (H1) and
      # forwards bytes + Range to the browser. SSRF-safe via _base allowlist.
      url = (parse_qs(p.query).get('url') or [''])[0]
      if not url:
        return self._json(400, {'error': 'url required'})
      return self._proxy_stream(url)
    if p.path == '/api/history':
      return self._history_get(parse_qs(p.query))
    if p.path == '/api/history/detail':
      return self._history_detail(parse_qs(p.query))
    if p.path == '/api/history/resume':
      return self._history_resume(parse_qs(p.query))
    if p.path.startswith('/api/update'):
      return self._json(200, _update.status())
    if p.path.startswith('/api/'):
      return self._api(p.path, parse_qs(p.query))
    self._static(p.path)

  def do_POST(self):
    p = urlparse(self.path)
    if p.path == '/api/play':
      return self._play(self._body())
    if p.path == '/api/play-cache':
      return self._play_cache(self._body())
    if p.path == '/api/download':
      return self._download(self._body())
    if p.path == '/api/resolve':
      return self._api_resolve(self._body())
    if p.path == '/api/history/progress':
      return self._history_progress(self._body())
    if p.path == '/api/history/clear':
      return self._history_clear(self._body())
    if p.path == '/api/update/start':
      try:
        return self._json(200, _update.start_update())
      except Exception as e:
        return self._err(e)
    if p.path == '/api/update/apply':
      try:
        return self._json(200, _update.apply())
      except Exception as e:
        return self._err(e)
    if p.path == '/api/update/job':
      return self._json(200, {'job': _update.job()})
    self._json(404, {'error': 'not found'})

  def do_OPTIONS(self):
    self.send_response(204)
    self.send_header('Access-Control-Allow-Origin', '*')
    self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
    self.send_header('Access-Control-Allow-Headers', 'Content-Type')
    self.end_headers()

  def _api(self, path, qs):
    def q(k, d=''):
      return (qs.get(k) or [d])[0]
    try:
      provider = q('provider', 'otakudesu')
      if provider not in _providers() or not re.fullmatch(r'[A-Za-z0-9_]+', provider):
        return self._json(400, {'error': 'unknown provider'})
      if path in ('/api/info', '/api/episodes', '/api/downloads'):
        if not _same_host(q('url'), getattr(_load_plugin(provider), 'BASE', '')):
          return self._json(400, {'error': 'URL di luar domain provider'})
      if path == '/api/discover':
        return self._discover(q)
      if path == '/api/info':
        return self._json(200, {'info': _load_plugin(provider).info(q('url'))})
      if path == '/api/episodes':
        # ?page=N → lazy single-page fetch (oploverz episodes_page) buat
        # "Muat episode lama"; tanpa page = jendela awal (page1+last) dari
        # plugin.episodes(). episodes_page() oploverz balik tuple
        # (eps, total, page) — bongkar di sini biar JSON-nya flat buat FE.
        # Plugin lain tanpa episodes_page → abaikan page.
        page = q('page', '')
        plugin = _load_plugin(provider)
        eps_fn = getattr(plugin, 'episodes_page', None)
        if page and eps_fn:
          try:
            pg = max(1, min(300, int(page)))
          except ValueError:
            return self._json(400, {'error': 'bad page'})
          out = eps_fn(q('url'), pg)
          if isinstance(out, tuple):
            eps, total, fetched = out
            return self._json(200, {'episodes': eps, 'page': fetched, 'pages_total': total})
          return self._json(200, {'episodes': out, 'page': pg})
        return self._json(200, {'episodes': plugin.episodes(q('url'))})
      if path == '/api/downloads':
        dl = _load_plugin(provider).downloads(q('url'))
        options = _filter_live([{'label': name, 'url': url}
                                for name, url in _expand_blogger_options(_compatible_servers(dl))])
        return self._json(200, {'options': options})
      if path == '/api/jobs':
        with _jobs_lock:
          return self._json(200, {'jobs': sorted(_jobs.values(), key=lambda j: j['id'])})
      return self._json(404, {'error': 'not found'})
    except Exception as e:
      return self._err(e)

  @staticmethod
  def _pool():
    # Fallback resolve order: otakudesu first, animasu backup, oploverz, nimegami last.
    # anoboy nonaktif sementara (plugin tetap ada, tinggal balikin di sini).
    return [(n, _load_plugin(n)) for n in ('otakudesu', 'animasu', 'oploverz', 'nimegami')]

  def _discover(self, q):
    # List layer (AniList) — item shape {id anilist-*, title, image, ...}.
    tab = q('tab', 'top')
    if tab == 'top':
      return self._json(200, {'items': discovery.top(24)})
    if tab == 'hero':
      # Home banner: 6 random anime still airing in the current season.
      return self._json(200, {'items': discovery.hero()})
    if tab == 'season':
      return self._json(200, {'items': discovery.seasonal(24)})
    if tab == 'genre':
      return self._json(200, {'items': discovery.by_genre(q('genre', 'Action'), 24)})
    if tab == 'search':
      return self._json(200, {'results': discovery.search(q('q', ''), 8)})
    if tab == 'latest':
      # "Rilis Terbaru" rail: scrape home; fallback provider when empty.
      # anoboy nonaktif — fallback ke animasu. Items are provider-scraped
      # (no AniList flags) → lookup by title, drop adult/hentai, blur ecchi.
      items = _load_plugin('otakudesu').latest()
      if not items:
        items = _load_plugin('animasu').latest()
      return self._json(200, {'items': discovery.apply_nsfw_flags(items)})
    if tab == 'alpha':
      sort_map = {
        'alpha': 'TITLE_ROMAJI',
        'alpha_desc': 'TITLE_ROMAJI_DESC',
        'latest': 'START_DATE_DESC',
        'rating': 'SCORE_DESC',
        'popular': 'POPULARITY_DESC',
      }
      sort = sort_map.get(q('sort', 'popular'), 'POPULARITY_DESC')
      page = int(q('page', '1'))
      return self._json(200, {'items': discovery.browse(sort, 50, page)})
    if tab == 'genres':
      return self._json(200, {'genres': discovery.GENRES})
    return self._json(400, {'error': f'unknown tab: {tab}'})

  def _api_resolve(self, body):
    # {id, title} → {sources: {provider: url}, candidates: [...]}. candidates
    # are only fetched when sources are empty (UI needs a manual list).
    title = (body.get('title') or '').strip()
    if not title:
      return self._json(400, {'error': 'title required'})
    sources = _resolve_urls(self._pool(), title)
    # Kandidat manual dibutuhkan saat resolve kosong, DAN saat sumber hasil
    # resolve ternyata tanpa server aktif (frontend minta ulang dengan
    # with_candidates) — biar UI nggak buka daftar kosong.
    want = bool(body.get('with_candidates'))
    candidates = _resolve_candidates(self._pool(), title) if (want or not sources) else []
    return self._json(200, {'id': body.get('id'), 'sources': sources,
                            'candidates': candidates})

  # -- Watch history (SQLite, vartanime/history.py) ----------------------
  # Trust boundary is HERE: provider allowlist, string truncation, numeric
  # coercion. history.py stores what it is given; URLs are never fetched
  # (stored as strings only) so there's no new SSRF surface.

  @staticmethod
  def _h_str(v, limit):
    return str(v or '')[:limit]

  @staticmethod
  def _h_float(v):
    try:
      return max(0.0, float(v))
    except (TypeError, ValueError):
      return 0.0

  @staticmethod
  def _h_int(v, default=0):
    try:
      return int(v)
    except (TypeError, ValueError):
      return default

  def _history_progress(self, body):
    try:
      provider = body.get('provider') or ''
      if provider not in _providers() or not re.fullmatch(r'[A-Za-z0-9_]+', provider):
        return self._json(400, {'error': 'unknown provider'})
      data = {
        'provider': provider,
        'series_url': self._h_str(body.get('series_url'), 2000),
        'title': self._h_str(body.get('title'), 300),
        'image': self._h_str(body.get('image'), 2000),
        'anilist_id': self._h_str(body.get('anilist_id'), 64) or None,
        'ep_url': self._h_str(body.get('ep_url'), 2000),
        'ep_title': self._h_str(body.get('ep_title'), 300),
        'ep_index': self._h_int(body.get('ep_index')),
        'position_sec': self._h_float(body.get('position_sec')),
        'duration_sec': self._h_float(body.get('duration_sec')),
      }
      if not data['series_url'] or not data['ep_url']:
        return self._json(400, {'error': 'series_url and ep_url required'})
      r = _history.upsert_progress(data)
      return self._json(200, {'ok': True, 'status': r['status'],
                              'series_id': r['series_id']})
    except Exception as e:
      return self._err(e)

  def _history_get(self, qs):
    def q(k, d=''):
      return (qs.get(k) or [d])[0]
    try:
      tab = q('tab', 'continue')
      limit = max(1, min(100, self._h_int(q('limit', '20'), 20)))
      offset = max(0, self._h_int(q('offset', '0'), 0))
      if tab == 'continue':
        return self._json(200, {'items': _history.list_continue(limit)})
      if tab == 'series':
        return self._json(200, {'items': _history.list_series(limit, offset)})
      return self._json(400, {'error': f'unknown tab: {tab}'})
    except Exception as e:
      return self._err(e)

  def _history_detail(self, qs):
    def q(k, d=''):
      return (qs.get(k) or [d])[0]
    try:
      if q('series_id'):
        d = _history.detail(self._h_int(q('series_id'), -1))
      else:
        provider = q('provider')
        if provider not in _providers():
          return self._json(400, {'error': 'unknown provider'})
        d = _history.detail_by_key(provider, q('series_url'))
      if d is None:
        return self._json(404, {'error': 'series not in history'})
      return self._json(200, d)
    except Exception as e:
      return self._err(e)

  def _history_resume(self, qs):
    def q(k, d=''):
      return (qs.get(k) or [d])[0]
    try:
      provider = q('provider')
      if provider not in _providers():
        return self._json(400, {'error': 'unknown provider'})
      ep_index = q('ep_index')
      r = _history.resume(provider, q('series_url'), q('ep_url'),
                          int(ep_index) if ep_index != '' else None)
      return self._json(200, r)
    except Exception as e:
      return self._err(e)

  def _history_clear(self, body):
    try:
      sid = body.get('series_id')
      _history.clear(self._h_int(sid, -1) if sid is not None else None)
      return self._json(200, {'ok': True})
    except Exception as e:
      return self._err(e)

  def _play(self, body):
    try:
      url = body.get('server_url', '')
      raw_label = body.get('label', '')
      # Urutan historis _play dipertahankan via _play_host_first: host
      # spesifik dulu, mega-substring belakangan (URL nimegami mengandung
      # "mega"!). Scraper-nya diambil dari pick_scraper (satu tabel routing);
      # khusus mega, _play pakai _play_mega_stream langsung.
      kind = _play_host_first(url, raw_label)
      if kind == 'mega':
        return self._play_mega_stream(url)
      # Scraper dari mapping kind _play_host_first — BUKAN pick_scraper:
      # pick_scraper mega-first ('mega' in url kena "nimegami") akan
      # menimpa kind berkasdrive di sini. Urutan _play memang beda historis
      # dari jalur download; mapping ini mempertahankannya persis.
      scraper = {
        'blogger': lambda u: blogger.scrape(u, _quality_of(raw_label)),
        'yourupload': yourupload.scrape,
        'filedon': filedon.scrape,
        'berkasdrive': berkasdrive.scrape,
        'gdrive': gdrive.scrape,
      }.get(kind, pdrain.scrape)
      target = scraper(url)
      if target and not _probe_playable(target):
        target = None  # upstream mati (vidcache 500/takedown) → error biar frontend coba opsi/resolusi lain
      if target:
        return self._json(200, {'stream': '/api/stream?url=' + quote(target, safe='')})
      err_name = {'blogger': 'Blogger', 'yourupload': 'YourUpload',
                  'filedon': 'FileDon', 'berkasdrive': 'BerkasDrive'}.get(kind)
      return self._json(500, {'error': f'Gagal resolve stream {err_name}.' if err_name else 'Gagal resolve stream.'})
    except Exception as e:
      return self._err(e)

  def _play_mega_stream(self, url):
    # Resolve mega URL → proxy stream for browser playback.
    try:
      curr = resolve_url(url, timeout=15)
      if not (('mega.nz' in curr or 'mega.co.nz' in curr) and '#' in curr):
        return self._json(500, {'error': 'Redirect tidak mengarah ke Mega.'})
    except Exception as e:
      return self._json(500, {'error': f'Network Error: {e}'})
    try:
      mega_url, f_id = _mega_fid(curr)
      if f_id is None:
        return self._json(500, {'error': 'Gagal extract file ID MEGA.'})
      err = []
      stream = megaNZ.resolve_mega_file_stream(mega_url, f_id, err=err)
      if stream is None:
        reason = f" ({err[0]})" if err else ''
        return self._json(500, {'error': f'Gagal resolve stream Mega.{reason}'})
      path, ready, stop, dl_thread, bytes_counter, file_size = stream
    except Exception as e:
      return self._json(500, {'error': f'Gagal Streaming: {e}'})
    # Register stream + BALIK LANGSUNG (jangan nunggu buffer penuh): request
    # /api/play yang nunggu = frontend ga bisa poll persen buffering-nya.
    # Frontend poll /api/mega-progress/<sid> sampe ready, baru buka player.
    # Thread download jalan di background; cancel via /api/mega-cancel/<sid>
    # kalo user pindah/gagal (biar ga ngunduh full-file sia-sia).
    _reap_mega_streams()
    with _mega_stream_lock:
      _mega_stream_seq[0] += 1
      sid = _mega_stream_seq[0]
      _mega_streams[sid] = {
        'path': path, 'stop': stop, 'thread': dl_thread,
        'file_size': file_size, 'ts': time.time(),
        'bytes_counter': bytes_counter, 'ready': ready,
      }
    return self._json(200, {'stream': None, 'sid': sid, 'mega': True,
                            'pending': True, 'file_size': file_size})

  def _mega_progress(self, sid):
    # Poll buffering Mega. pct = persen buffer yang DIBUTUHKAN buat play
    # (downloaded _MEGA_READY_BYTES) — BUKAN persen file penuh: file 250MB
    # bakal diam di 1-3% terus langsung play, kelihatan freeze. File di
    # bawah threshold dihitung dari file_size-nya sendiri (file kecil
    # selesai = 100%). ready = buffer pertama cukup buat player buka
    # (ready event / threshold / file selesai); done = thread beres
    # (gagal kalo bytes < file_size pas done).
    _reap_mega_streams()
    with _mega_stream_lock:
      info = _mega_streams.get(sid)
    if info is None:
      return self._json(404, {'error': 'stream tidak ditemukan'})
    downloaded = info['bytes_counter'][0]
    file_size = info['file_size'] or 0
    done = not info['thread'].is_alive()
    ready = (info['ready'].is_set() or downloaded >= _MEGA_READY_BYTES
             or (file_size and downloaded >= file_size))
    err = 'Download Mega terputus.' if done and file_size and downloaded < file_size else None
    target = min(_MEGA_READY_BYTES, file_size) if file_size else _MEGA_READY_BYTES
    pct = min(100, round(downloaded * 100 / target)) if target else 0
    return self._json(200, {'sid': sid, 'downloaded': downloaded, 'file_size': file_size,
                            'buffer_target': target,
                            'pct': pct, 'ready': ready, 'done': done, 'error': err})

  def _mega_cancel(self, sid):
    # Berhentiin thread download + bersihin temp file + buang entry. Dipanggil
    # frontend pas user pindah opsi/episode atau buffering gagal — tanpa ini
    # thread tetap ngunduh full-file (sumber 100MB di belakang layar).
    with _mega_stream_lock:
      info = _mega_streams.pop(sid, None)
    if info is None:
      return self._json(404, {'error': 'stream tidak ditemukan'})
    info['stop'].set()
    try:
      os.remove(info['path'])
    except OSError:
      pass
    return self._json(200, {'ok': True})

  def _proxy_stream(self, url):
    # Range proxy: byte-exact forward from upstream (already passed the SSRF
    # allowlist via _open in _base.http_stream). Status + Content-Type/Range
    # forwarded; when upstream serves 206, the browser can seek like the source.
    # Forward client Range → upstream so 206 + seek work (not a full 200).
    range_header = self.headers.get('Range')
    try:
      up = http_stream(url, timeout=45, headers=_stream_headers(url, range_header))
    except Exception as e:
      return self._json(502, {'error': f'Stream upstream error: {e}'})
    try:
      self.send_response(up.status)
      self.send_header('Content-Type', up.headers.get('Content-Type') or 'application/octet-stream')
      self.send_header('Accept-Ranges', 'bytes')
      self.send_header('Access-Control-Allow-Origin', '*')
      crange = up.headers.get('Content-Range')
      if crange:
        self.send_header('Content-Range', crange)
      elif up.headers.get('Content-Length'):
        self.send_header('Content-Length', up.headers['Content-Length'])
      self.end_headers()
      while True:
        chunk = up.read(256 * 1024)
        if not chunk:
          break
        self.wfile.write(chunk)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
      pass  # client aborted — nothing to send to
    finally:
      up.close()

  def _serve_mega_stream(self, sid):
    # Serve the decrypted mega temp file to the browser.
    with _mega_stream_lock:
      info = _mega_streams.get(sid)
    if info is None:
      print(f"[mega:serve] sid={sid} not found (expired)", file=sys.stderr)
      return self._json(404, {'error': 'Stream expired.'})
    path, stop, dl_thread, file_size, _ = (
      info['path'], info['stop'], info['thread'], info['file_size'], info['ts'])
    done = not dl_thread.is_alive()
    # Downloader mati duluan + file belum penuh = terpotong. Serve file potong
    # → browser "file is corrupt" pas play nembus batas data. Tolak bersih:
    # user retry (MEGA sering -3/-8 transient), bukan corrupt.
    try:
      truncated = done and os.path.getsize(path) < file_size
    except OSError:
      truncated = True
    if truncated:
      return self._json(502, {'error': 'Download Mega terputus — coba lagi.'})
    range_header = self.headers.get('Range')
    if range_header and range_header.startswith('bytes='):
      parts = range_header[6:].split('-')
      start = int(parts[0]) if parts[0] else 0
      end = int(parts[1]) + 1 if parts[1] else file_size
    else:
      start = 0
      end = file_size
    # Wait for data at the requested offset — stall-based, generous. A 416
    # while the file is still growing kills Chromium's media pipeline (gray
    # video, no error) and makes player seek-fail → corrupt packets. Only 416
    # when the offset is genuinely past EOF; otherwise close the connection
    # silently on timeout so the client retries.
    avail = 0
    if start < file_size:
      t0 = time.time()
      while True:
        try:
          avail = os.path.getsize(path)
        except OSError:
          avail = 0
        done = not dl_thread.is_alive()
        if avail > start or done or (time.time() - t0 > 60):
          break
        time.sleep(0.3)
    if avail <= start:
      if start >= file_size:
        self.send_response(416)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
      # else: still growing and timed out — drop the connection; client retries
      return
    serve_end = min(end, avail)
    length = serve_end - start
    # 206 whenever the response is not the whole file. A 200 + partial
    # Content-Length makes the browser treat the truncated body as the full
    # resource, then moov sample offsets fall past EOF → decode error.
    self.send_response(206 if (start > 0 or length < file_size) else 200)
    self.send_header('Content-Type', 'video/mp4')
    self.send_header('Content-Length', str(length))
    # Always show total file size so browser knows to keep requesting
    self.send_header('Content-Range', f'bytes {start}-{serve_end - 1}/{file_size}')
    self.send_header('Accept-Ranges', 'bytes')
    self.send_header('Access-Control-Allow-Origin', '*')
    self.end_headers()
    disconnected = False
    try:
      with open(path, 'rb') as f:
        f.seek(start)
        sent = 0
        while sent < length:
          chunk = f.read(min(256 * 1024, length - sent))
          if not chunk:
            if dl_thread.is_alive():
              time.sleep(0.2)
              continue
            break
          self.wfile.write(chunk)
          sent += len(chunk)
    except FileNotFoundError:
      return
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
      disconnected = True
    # Cleanup CUMA pas client beneran pergi (disconnect): stop download +
    # bersihin temp file + buang entry. Loop selesai normal TIDAK di-cleanup
    # — browser masih bisa Range-request lagi (seek) ke sid yang sama, dan
    # thread download-nya yang ngisi file itu. Tanpa cleanup disconnect,
    # thread tetap ngunduh full-file (sumber 100MB di belakang layar) + temp
    # file numpuk di %LOCALAPPDATA%\Temp selamanya.
    if disconnected:
      stop.set()
      with _mega_stream_lock:
        _mega_streams.pop(sid, None)
      try:
        os.remove(path)
      except OSError:
        pass

  def _play_cache(self, body):
    # Embedded player (Kotlin/JavaFX): download the full file to the play cache
    # (~/.vartanime/play), return job_id for progress polling. dest becomes a
    # file:// URI in the client.
    try:
      url = body.get('server_url', '')
      label = body.get('label', '')
      os.makedirs(_PLAY_CACHE, exist_ok=True)
      with _jobs_lock:
        _job_seq[0] += 1
        jid = _job_seq[0]
        _jobs[jid] = {'id': jid, 'title': 'play-cache', 'status': 'running',
                      'done': 0, 'total': 0, 'dest': None, 'size': 0, 'error': None}
      threading.Thread(target=_play_cache_worker, args=(jid, url, label), daemon=True).start()
      return self._json(200, {'job_id': jid})
    except Exception as e:
      return self._err(e)

  def _download(self, body):
    try:
      url, title = body['server_url'], body['title']
      label = body.get('label', '')
      with _jobs_lock:
        _job_seq[0] += 1
        jid = _job_seq[0]
        _jobs[jid] = {'id': jid, 'title': title, 'status': 'running',
                      'done': 0, 'total': 0, 'dest': None, 'size': 0, 'error': None}
      threading.Thread(target=_dl_worker, args=(jid, url, title, label), daemon=True).start()
      return self._json(200, {'job_id': jid})
    except Exception as e:
      return self._err(e)

  def _static(self, path):
    root = os.path.realpath(_STATIC_DIR)
    if path == '/':
      path = '/index.html'
    fp = os.path.realpath(os.path.join(root, path.lstrip('/')))
    if not fp.startswith(root) or not os.path.isfile(fp):
      fp = os.path.join(root, 'index.html')
    if not os.path.isfile(fp):
      return self._json(404, {'error': 'app/dist belum di-build'})
    ctype, _ = mimetypes.guess_type(fp)
    if not ctype or '\r' in ctype or '\n' in ctype:
      ctype = 'application/octet-stream'
    st = os.stat(fp)
    etag = f'"{st.st_mtime_ns}-{st.st_size}"'
    if self.headers.get('If-None-Match') == etag:
      self.send_response(304)
      self.send_header('ETag', etag)
      for k, v in _static_headers(os.path.basename(fp), path).items():
        self.send_header(k, v)
      self.end_headers()
      return
    use_gzip = 'gzip' in self.headers.get('Accept-Encoding', '')
    data = _gzip_cached(fp, use_gzip)
    self.send_response(200)
    self.send_header('Content-Type', ctype)
    self.send_header('Content-Length', str(len(data)))
    self.send_header('ETag', etag)
    for k, v in _static_headers(os.path.basename(fp), path).items():
      self.send_header(k, v)
    if use_gzip and fp.endswith(('.js', '.html', '.json', '.css', '.svg', '.txt')):
      self.send_header('Content-Encoding', 'gzip')
    self.end_headers()
    self.wfile.write(data)


def _static_headers(name, full_path=''):
  # ponytail: heuristik nama — '_expo' selalu hashed; font Metro
  # (Nama.<hash>.ttf, tanpa '-') selalu hashed per build; JS root:
  # index-<hash>.js. index.html & favicon -> no-cache.
  if ('_expo' in full_path or name.endswith(('.ttf', '.woff2'))
      or (name.count('-') and name.endswith('.js'))):
    return {'Cache-Control': 'public, max-age=31536000, immutable'}
  return {'Cache-Control': 'no-cache'}


_GZIP_CACHE = {}  # (path, want_gzip) -> (mtime_ns, size, bytes)

def _gzip_cached(fp, want_gzip):
  st = os.stat(fp)
  key = (fp, want_gzip)
  hit = _GZIP_CACHE.get(key)
  if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
    return hit[2]
  with open(fp, 'rb') as f:
    raw = f.read()
  if want_gzip and fp.endswith(('.js', '.html', '.json', '.css', '.svg', '.txt')):
    data = _gzip.compress(raw, 6)
  else:
    data = raw
  _GZIP_CACHE[key] = (st.st_mtime_ns, st.st_size, data)
  return data


def start_server(port=0, static_dir=None):
  global _STATIC_DIR
  if static_dir:
    _STATIC_DIR = static_dir
  srv = ThreadingHTTPServer(('127.0.0.1', port), _Handler)
  threading.Thread(target=srv.serve_forever, daemon=True).start()
  return srv.server_address[1]