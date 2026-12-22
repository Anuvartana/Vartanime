# Oploverz provider (oploverz.xin — SvelteKit SSR + backapi.oploverz.ac JSON API):
# search, latest, catalog, info, episodes, mirrors. Series = /series/<slug>,
# episodes = /series/<slug>/episode/<n>, movies = /movie/<slug> (the /series/
# URL for a movie title 302s to /movie/... — fetch_soup follows it).
import html as _html
import json
import re
import urllib.parse
import urllib.request

from ._base import fetch_soup, cached, safe, http_get, HEADERS, full_image

BASE = 'https://oploverz.xin'
API = 'https://backapi.oploverz.ac'


def _api(path):
  # JSON API on the same origin family; backapi host is allowlisted in _base.
  # Raises on transport/parse error — callers decide the fallback (@safe).
  _, _, _, body = http_get(f'{API}{path}', timeout=15, headers=HEADERS)
  return json.loads(body.decode('utf-8', 'replace'))


def _series_url(slug):
  return f'{BASE}/series/{slug}'


def _api_items(query):
  # API rows → cards {title, url, image, image_full}. `poster` is the full
  # uploads URL; /thumb/256/ is the same file thumbnailed — not needed here.
  out = []
  for d in query or []:
    slug = d.get('slug') or ''
    if not slug:
      continue
    img = d.get('poster') or ''
    out.append({'title': (d.get('title') or '').strip(), 'url': _series_url(slug),
                'image': img, 'image_full': img})
  return out


def _cards(soup):
  # SSR listing cards (home trending/new rails): a[href^="/series/"] wrapping
  # a poster + a .line-clamp-2 title. Home duplicates each card (desktop +
  # mobile copies) — dedupe by URL.
  out, seen = [], set()
  for a in soup.select('a[href^="/series/"]'):
    href = a.get('href') or ''
    if not re.fullmatch(r'/series/[^/]+', href):
      continue  # episode links (/series/x/episode/N) are not series cards
    url = BASE + href
    if url in seen:
      continue
    img = a.find('img')
    src = (img.get('src') or img.get('data-src') or '') if img else ''
    ttl = a.select_one('.line-clamp-2')
    title = (ttl.get_text(' ', strip=True) if ttl else '') or (img.get('alt') or '').strip()
    if not title:
      continue
    seen.add(url)
    out.append({'title': title, 'url': url, 'image': src, 'image_full': src})
  return out


@safe([])
@cached(ttl=300)
def search_anime(query):
  # JSON search is the real one: /api/series?q=<query> (the ?search= param is
  # IGNORED by the API and returns the default list — do not use it). The API
  # returns title/slug/poster only (no Ep info) — good enough for resolve
  # scoring, which also reads the slug. Merge the SSR home cards with a
  # matching title on top when the API misses (e.g. romaji-only queries):
  # ponytail: SSR cards carry posters for trending titles; API covers the rest.
  q = urllib.parse.quote(query)
  out, seen = [], set()

  def _push(item):
    u = item.get('url') or ''
    if u and u not in seen:
      seen.add(u)
      out.append(item)

  try:
    for c in _api_items((_api(f'/api/series?q={q}').get('data') or [])):
      _push(c)
  except Exception:
    pass  # API down → SSR cards below still give trending hits

  if not out:
    try:
      for c in _cards(fetch_soup(BASE + '/')):
        if query.lower() in c['title'].lower():
          _push(c)
    except Exception:
      pass
  return out


@safe([])
@cached(ttl=300)
def latest():
  # /api/episodes is newest-first with total + perPage in meta; first page is
  # the "Rilis Terbaru" rail. Shape: series rows nested under each episode.
  # ponytail: 10/page is the API default; the rail only needs the first page.
  try:
    rows = _api('/api/episodes?page=1').get('data') or []
    out, seen = [], set()
    for ep in rows:
      d = ep.get('series') or {}
      slug = d.get('slug') or ''
      if not slug or slug in seen:
        continue
      seen.add(slug)
      img = d.get('poster') or ''
      out.append({'title': (d.get('title') or '').strip(),
                  'url': _series_url(slug), 'image': img, 'image_full': img})
    if out:
      return out
  except Exception:
    pass
  # Fallback: SSR home "Rilis Terbaru" rail (series anchors with Episode text).
  return _cards(fetch_soup(BASE + '/'))


@safe([])
# Full catalog — live fuzzy search source. Cached by _get_catalog, not here.
def list_all():
  # /api/series paging: 10/page, meta.lastPage (100 pages / 993 titles at
  # probe time). Cap 120 pages — ponytail: mirrors refresh progressively;
  # if the catalog passes the cap the tail is missed, not the head.
  out, seen = [], set()
  page = 1
  while page <= 120:
    payload = _api(f'/api/series?page={page}')
    rows = payload.get('data') or []
    fresh = [c for c in _api_items(rows) if c['url'] not in seen]
    if not fresh:
      break
    for c in fresh:
      seen.add(c['url'])
      out.append({'title': c['title'], 'url': c['url']})
    meta = payload.get('meta') or {}
    if page >= int(meta.get('lastPage') or page):
      break
    page += 1
  return out


@safe({})
@cached(ttl=600)
def info(url):
  # SSR detail page: h1 = title, img alt="Poster <title>" = poster, and the
  # <section> wrapping h2 "Sinopsis" holds the real synopsis <p>s.
  soup = fetch_soup(url)
  h1 = soup.find('h1')
  title = h1.get_text(' ', strip=True) if h1 else ''
  thumb = None
  for im in soup.find_all('img'):
    if 'Poster' in (im.get('alt') or ''):
      thumb = im
      break
  syn = ''
  for h2 in soup.find_all('h2'):
    if 'Sinopsis' in h2.get_text():
      sec = h2.find_parent('section') or h2.parent
      if sec:
        ps = [p.get_text(' ', strip=True) for p in sec.find_all('p')]
        syn = '\n'.join(p for p in ps if p)
      break
  return {
    'title': title,
    'image': (thumb.get('src') or '') if thumb else '',
    'synopsis': syn,
  }


def _eps_from_payload(payload, slug):
  # One /api/series/<slug>/episodes page → [{title,url}] (dedupe by number
  # is the caller's job when merging pages). API pages arrive newest-first.
  out = []
  for ep in payload.get('data') or []:
    num = str(ep.get('episodeNumber') or '').strip()
    if not num:
      continue
    out.append({'title': f'Episode {num}',
                'url': _series_url(slug) + f'/episode/{num}'})
  return out


def _num_sort(eps):
  def _n(e):
    mm = re.search(r'\d+', e['title'])
    return int(mm.group(0)) if mm else 0
  return sorted(eps, key=_n)


def episodes_page(url, page):
  # Same window as episodes(): fetch API page `page` only. server.py calls
  # this with ?page= for the lazy "load older episodes" walk (see episodes()).
  # Returns (eps, total_pages, fetched_page) — frontend butuh total+page buat
  # state epPagesLoaded/epPagesTotal, bukan cuma daftar episode mentah.
  slug = url.rstrip('/').split('/')[-1]
  payload = _api(f'/api/series/{urllib.parse.quote(slug)}/episodes?page={page}')
  total = int((payload.get('meta') or {}).get('lastPage') or page)
  return _num_sort(_eps_from_payload(payload, slug)), total, page


@safe([])
@cached(ttl=300)
def episodes(url):
  # The SSR detail page only renders the newest 50 episodes (+ ep 1) — the
  # full list lives behind the API: /api/series/<slug>/episodes?page=N
  # (10/page, meta.lastPage; newest-first). per_page is IGNORED by the API
  # (verified live: always 10/page). Lazy window (no 4): fetch page 1
  # (newest 10) + the LAST page (oldest) only — opening a series costs 2
  # requests instead of the whole walk (One Piece: 118 pages ≈ 5s + dozens
  # of fetches). The middle pages load on demand via episodes_page() (the
  # UI's "Muat episode lama" button / scroll). Movies have no episodes —
  # downloads() on the movie URL itself carries the mirrors.
  slug = url.rstrip('/').split('/')[-1]
  eps, seen = [], set()
  try:
    first = _api(f'/api/series/{urllib.parse.quote(slug)}/episodes?page=1')
    last = int((first.get('meta') or {}).get('lastPage') or 1)
    payloads = [first]
    if last > 1:
      payloads.append(_api(f'/api/series/{urllib.parse.quote(slug)}/episodes?page={last}'))
    for payload in payloads:
      for e in _eps_from_payload(payload, slug):
        num = e['title'].split()[-1]
        if num in seen:
          continue
        seen.add(num)
        eps.append(e)
  except Exception:
    pass
  if len(eps) >= 2:
    return _num_sort(eps)
  # Fallback: SSR anchors (newest 50 + ep 1 on long series).
  soup = fetch_soup(url)
  out, seen2 = [], set()
  for a in soup.select('a[href*="/episode/"]'):
    href = a.get('href') or ''
    if href in seen2 or '/series/' not in href:
      continue
    seen2.add(href)
    m = re.search(r'Episode\s+\d+[^\d]*', a.get_text(' ', strip=True))
    label = m.group(0).strip() if m else a.get_text(' ', strip=True)
    out.append({'title': label or 'Episode', 'url': urllib.parse.urljoin(url, href)})

  return _num_sort(out)


# Hosts whose episode-page links are real file mirrors. Only FileDon (embed
# page ships a signed R2 URL — see ext/filedon.py) and the legacy Blogger
# token embeds (older episodes) are resolvable by existing ext scrapers.
# VikingFile (Turnstile-gated download gen), AceFile (JS player + token
# check) and FileQ (VikingFile clone family, unprobed — same gated shape)
# are skipped: offering them would hand the UI dead options.
_MIRROR_HOSTS = {
  'filedon.co': 'FileDon',
  'www.blogger.com': 'Blogger',
  'blogger.com': 'Blogger',
}


@safe({})
@cached(ttl=60)
def downloads(url):
  # Mirrors live in TWO places, both verified live:
  # 1) The SSR SvelteKit inline payload: episode.downloadUrl =
  #    [{format, resolutions:[{quality, download_links:[{host,url}]}]}] and
  #    the movie page carries the same shape. This is the source of truth —
  #    it covers movies (no episode anchors at all) and never duplicates.
  # 2) The rendered accordion DOM (mp4/mkv/x265 groups) — same rows, but the
  #    accordion containers also match nested wrappers, so DOM-walking the
  #    page double-counts. Only used as fallback when the payload is absent.
  # Only FileDon (signed R2 URL on /embed/ pages — ext/filedon.py) and
  # legacy Blogger tokens resolve; VikingFile/AceFile/FileQ/upbolt/streamUrl
  # players are skipped rather than offered dead. MKV groups keep their
  # format in the label (720pMKV) so the UI's MKV filter sees them and no
  # 720p MKV is confused with a 720p MP4.
  soup = fetch_soup(url)
  raw = str(soup)
  out = {}
  counters = {}

  def _add(src, label):
    src = _html.unescape((src or '').strip())
    if not src:
      return
    host = (urllib.parse.urlparse(src).hostname or '').lower()
    srv = _MIRROR_HOSTS.get(host)
    if srv == 'Blogger' and 'blogger.com/video.g' not in src:
      srv = None  # only token embeds resolve; image hosts don't
    if srv is None:
      return
    if srv == 'FileDon':
      # Normalize share links to the embed path — the signed URL only rides
      # on /embed/<id> pages (the /view/ page has no file URL in its props).
      m = re.search(r'filedon\.co/(?:view|embed)/([A-Za-z0-9_-]+)', src)
      if not m:
        return
      src = f'https://filedon.co/embed/{m.group(1)}'
    key = srv.lower()
    counters[key] = counters.get(key, 0) + 1
    out.setdefault(label or srv, {})[f'{srv} {counters[key]}'] = src

  # 1) Inline payload (SvelteKit data): downloadUrl groups.
  #    JS object literal (unquoted keys):
  #    downloadUrl:[{format:"mp4",resolutions:[{quality:"720p",
  #    download_links:[{host:"FILEDON",url:"..."}]}]},...]
  #    Flat scan, no bracket matching: walk format:/quality:/url: tokens in
  #    order — the current format is the last format: seen, the current
  #    resolution the last quality: seen. (Nested-bracket regexes stop at
  #    the first inner ] — the download_links close — and lose the group.)
  i = raw.find('downloadUrl')
  if i >= 0:
    tail = raw[i:]
    for marker in ('streamUrl:', 'subbed:', 'series:{'):
      j = tail.find(marker)
      if j > 0:
        tail = tail[:j]
        break
    fmt = ''
    cur = ''
    for m in re.finditer(
        r'format\s*:\s*"([^"]+)"|quality\s*:\s*"([^"]+)"|url\s*:\s*"([^"]+)"',
        tail):
      if m.group(1) is not None:
        fmt = m.group(1).lower()
      elif m.group(2) is not None:
        cur = m.group(2).strip().lower().replace('4k', '4K')
        if 'mkv' in fmt:
          cur += 'MKV'
        if 'hemat' in fmt:
          cur += ' hemat'
      else:
        _add(m.group(3), cur)
  if out:
    return out

  # 2) Fallback: rendered accordion rows (old episodes without the payload).
  for acc in soup.select('div[data-state]'):
    hdr = acc.find_previous('button')
    fmt = (hdr.get_text(' ', strip=True) if hdr else '').lower()
    for row in acc.select('div.flex.flex-row.items-start'):
      m = re.match(r'\s*(4k|\d{3,4}p|hd)\b', row.get_text(' ', strip=True), re.I)
      if not m:
        continue
      res = m.group(1).lower().replace('4k', '4K')
      lab = res if 'mkv' not in fmt else res + 'MKV'
      if 'versi hemat' in fmt:
        lab += ' hemat'
      for a in row.find_all('a', href=True):
        _add(a['href'], lab)
  if not out:
    for a in soup.find_all('a', href=True):
      _add(a['href'], '')
  # Blogger fallthrough: old series carry the token in an inline blob.
  if 'blogger' not in str(out).lower():
    for tok in re.findall(r'https://www\.blogger\.com/video\.g\?[^"\s<>\\]+', raw):
      _add(tok, 'Blogger')
  return out
