# Cache, HTTP helpers (stdlib urllib), plugin base.
#
# Plugin contract:
#   search_anime(query: str) -> list[dict]  # [{title, url}]
#   episodes(url: str)      -> list[dict]
#   downloads(url: str)     -> dict        # {quality: {server: url}}
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from bs4 import BeautifulSoup

HEADERS = {
  'User-Agent': (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/120.0.0.0 Safari/537.36'
  ),
}

# urllib helpers (replacement for requests)

# SSRF guard: this app only ever fetches these hosts. New provider/stream hosts
# must be added here. Kept as a single anchored regex so the check can be
# inlined as `re.compile(...).fullmatch(url)` — CodeQL models that exact
# expression as a sanitizer barrier and will not flag the fetch sinks below.
_ALLOWED_HOST_RE = (
  # Subdomains allowed (([\\w-]+\\.)*) — CDNs serve video from e.g.
  # video.gdplayer.to. Anchored so evil-gdplayer.to still fails.
  r'^(?:https?://(?:'
  r'(?:[\w-]+\.)*otakudesu\.(?:blog|la)|(?:[\w-]+\.)*anoboy7\.com|'
  r'(?:[\w-]+\.)*animasu\.dog|'
  r'(?:[\w-]+\.)*oploverz\.(?:xin|ac)|(?:[\w-]+\.)*filedon\.co|'
  r'(?:[\w-]+\.)*nimegami\.id|(?:[\w-]+\.)*berkasdrive\.com|'
  r'(?:[\w-]+\.)*(?:moldocloud|directdl\.moldocloud)\.com|'
  r'(?:[\w-]+\.)*r2\.cloudflarestorage\.com|'
  r'(?:[\w-]+\.)*blogger\.com|(?:[\w-]+\.)*googlevideo\.com|'
  r'graphql\.anilist\.co|'
  r'(?:[\w-]+\.)*pixeldrain\.com|(?:[\w-]+\.)*mega\.co\.nz|'
  r'(?:[\w-]+\.)*mega\.co\.nz|(?:[\w-]+\.)*mega\.nz|(?:[\w-]+\.)*dl\.xtwap\.top|'
  r'(?:[\w-]+\.)*gdplayer\.to|link\.desustream\.com|'
  r'(?:[\w-]+\.)*gdriveplayer\.me|(?:[\w-]+\.)*drive\.google\.com|'
  r'(?:[\w-]+\.)*(?:googleusercontent|usercontent)\.google\.com|'
  r'(?:www\.)?yourupload\.com|(?:[\w-]+\.)*vidcache\.net'
  r')(?::\d+)?(?:[/?#].*)?)$'
)
_ALLOWED_RE = re.compile(_ALLOWED_HOST_RE, re.IGNORECASE)

def _url_allowed(url):
  # Used for redirect hops; the primary fetch guard is inlined in _open below.
  return _ALLOWED_RE.fullmatch(url) is not None

# Redirect hops re-checked against the allowlist — urlopen follows redirects
# automatically, so a host allowed for the first request must not be able to
# point us anywhere else (classic SSRF guard bypass).
class _GuardRedirects(urllib.request.HTTPRedirectHandler):
  def redirect_request(self, req, fp, code, msg, headers, newurl):
    if not _url_allowed(newurl):
      raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)
    return super().redirect_request(req, fp, code, msg, headers, newurl)

_opener = urllib.request.build_opener(_GuardRedirects)

def _open(url, timeout, method=None, headers=None, data=None):
  # `if not ...fullmatch(url)` (not `is None`) — CodeQL only sees through
  # not-expression guards; `is None` makes the guard a comparison node, not a
  # call, so the barrier isn't recognized.
  if not _ALLOWED_RE.fullmatch(url):
    raise ValueError(f"URL diblokir: {url}")
  req = urllib.request.Request(url, data=data, headers=headers or HEADERS, method=method)
  return _opener.open(req, timeout=timeout)

# GET → (final_url, status, headers, body). Raises on HTTP/network error.
def http_get(url, timeout=15, headers=None):
  with _open(url, timeout, headers=headers) as r:
    return r.geturl(), r.status, r.headers, r.read()

# HEAD → (status, content_type). Raises on HTTP/network error.
def http_head(url, timeout=10):
  with _open(url, timeout, method='HEAD') as r:
    return r.status, r.headers.get('Content-Type', '')

# POST JSON → parsed JSON response. Raises on error.
def http_post_json_with_headers(url, payload, timeout=15):
  # Variant that also returns response headers — callers (AniList) need
  # X-RateLimit-* to throttle proactively instead of eating 429s.
  headers = {**HEADERS, 'Content-Type': 'application/json'}
  with _open(url, timeout, method='POST', headers=headers,
             data=json.dumps(payload).encode('utf-8')) as r:
    return json.loads(r.read().decode('utf-8')), r.headers


def http_post_json(url, payload, timeout=15):
  body, _ = http_post_json_with_headers(url, payload, timeout=timeout)
  return body

# GET → open file-like response; caller reads chunks. Raises on error.
def http_stream(url, timeout=30, headers=None):
  return _open(url, timeout, headers=headers)

# GET with redirects → final URL after all redirects.
def resolve_url(url, timeout=15):
  with _open(url, timeout) as r:
    return r.geturl()

# Download url → dest in 64KB chunks; returns bytes. Progress callbacks
# (on_total/on_bytes) feed the app's HTTP job polling — no terminal bar.
def http_download(url, dest, desc, timeout=30, out=None, on_total=None, on_bytes=None):
  from ..ui import progress
  with http_stream(url, timeout=timeout) as resp:
    total = int(resp.headers.get('Content-Length', 0))
    if on_total:
      on_total(total)
    with progress(desc, total=total or None, out=out) as up:
      size = 0
      with open(dest, 'wb') as f:
        while True:
          chunk = resp.read(64 * 1024)
          if not chunk:
            break
          f.write(chunk)
          size += len(chunk)
          if on_bytes:
            on_bytes(len(chunk))
          if total:
            up(size)
  return size

_CACHE = {}
_CACHE_AT = {}
_PERSIST = set()  # keys that survive cache_clear() — the big catalog
_CACHE_MAX = 512
_CACHE_LOCKS = {}          # key → Lock (single flight, like fetch_soup)
_CACHE_LOCKS_GUARD = threading.Lock()


def _cache_lock(key):
  with _CACHE_LOCKS_GUARD:
    lk = _CACHE_LOCKS.get(key)
    if lk is None:
      lk = _CACHE_LOCKS[key] = threading.Lock()
    return lk


# Memoize with a TTL in seconds. Skips caching empty results.
# persist=True → the entry survives cache_clear() (used for the catalog).
# Single flight per key: concurrent callers on a cold key wait for the
# first fetch instead of stampeding the upstream (AniList 429s come from
# exactly that burst). Waiters re-read the cache after acquiring.
def cached(ttl=300, persist=False):
  def dec(fn):
    def wrap(*args, **kwargs):
      key = (fn.__module__, fn.__name__, args)
      now = time.time()
      val = _CACHE.get(key)
      if val is not None and now - _CACHE_AT.get(key, 0) < ttl:
        return val
      with _cache_lock(key):
        now = time.time()
        val = _CACHE.get(key)
        if val is not None and now - _CACHE_AT.get(key, 0) < ttl:
          return val
        val = fn(*args, **kwargs)
        if val not in (None, [], {}):
          _CACHE[key] = val
          _CACHE_AT[key] = now
          if persist:
            _PERSIST.add(key)
        # ponytail: FIFO eviction (dict urutan insert), bukan LRU — entry
        # yang diakses ulang tidak pindah posisi. Cukup untuk pola cache ini.
        if len(_CACHE) > _CACHE_MAX:
          for old in list(_CACHE)[:len(_CACHE) - _CACHE_MAX]:
            _CACHE.pop(old, None)
            _CACHE_AT.pop(old, None)
            _PERSIST.discard(old)
        return val
    return wrap
  return dec

def cache_clear():
  # Transient entries die; persistent (catalog) entries stay.
  for k in list(_CACHE):
    if k not in _PERSIST:
      del _CACHE[k]
      del _CACHE_AT[k]
  with _SOUP_GUARD:
    _SOUP.clear()  # halaman mentah ikut dibuang biar refresh beneran fresh

# GET url → BeautifulSoup. Halaman yang sama dipakai beberapa endpoint
# (info + episodes) dan diklik barengan, jadi HTML di-cache per URL + single
# flight: thread kedua nunggu fetch pertama, bukan ikut nembak lagi.
_SOUP = {}          # url → (ts, body bytes)
_SOUP_LOCKS = {}    # url → Lock (single flight)
_SOUP_TTL = 120
_SOUP_MAX = 40
_SOUP_GUARD = threading.Lock()


def _soup(body):
  return BeautifulSoup(body.decode('utf-8', 'replace'), 'html.parser')


def _soup_lock(url):
  with _SOUP_GUARD:
    lk = _SOUP_LOCKS.get(url)
    if lk is None:
      lk = _SOUP_LOCKS[url] = threading.Lock()
    return lk


def fetch_soup(url, timeout=15):
  hit = _SOUP.get(url)
  if hit and time.time() - hit[0] < _SOUP_TTL:
    return _soup(hit[1])
  with _soup_lock(url):
    hit = _SOUP.get(url)  # diisi thread lain selagi nunggu lock
    if hit and time.time() - hit[0] < _SOUP_TTL:
      return _soup(hit[1])
    _, _, _, body = http_get(url, timeout=timeout, headers=HEADERS)
    with _SOUP_GUARD:
      if len(_SOUP) >= _SOUP_MAX:
        _SOUP.pop(next(iter(_SOUP)), None)  # buang yang paling lama masuk
      _SOUP[url] = (time.time(), body)
  return _soup(body)

# Parse anime links from an /anime-list/ page: dedupe, keep /anime/ hrefs,
# absolutize relative hrefs via base. (v1.6.2 global catalog source)
def catalog_links(soup, base=''):
  seen, out = set(), []
  for a in soup.find_all('a', href=True):
    href = a['href']
    if '/anime/' not in href or href in seen:
      continue
    seen.add(href)
    url = href if href.startswith('http') else base + href
    out.append({'title': a.get_text(' ', strip=True), 'url': url})
  return out

# Catch-all decorator → fallback value on error.
def safe(fb):
  def dec(fn):
    def wrap(*a, **kw):
      try:
        return fn(*a, **kw)
      except Exception as e:
        hint = f'[_base] {fn.__name__}{a} -> {type(e).__name__}: {e}'
        print(hint[:200], file=sys.stderr)  # trim for readability
        return fb
    return wrap
  return dec

# Wordpress-style size suffix → original file:
# ".../img-236x350.jpg" → ".../img.jpg" (also drops ?resize=/w=/h= params).
def full_image(url):
  if not url:
    return ''
  url = re.sub(r'[?&](?:resize|w|h|fit|crop)=[^&#]*', '', url)
  return re.sub(r'-\d+x\d+(?=\.[a-zA-Z0-9]+$)', '', url)
