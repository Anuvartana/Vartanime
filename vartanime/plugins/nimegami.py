# Nimegami provider (nimegami.id — Next.js SSR, RSC payloads): search, latest,
# catalog, info, episodes, mirrors. Listing cards link straight to the post
# /<slug>-sub-indo/ (a[href$=-sub-indo/]); that post page carries EVERY mirror
# of every episode in its self.__next_f payload as JSON objects
# {"url","provider","label","host","quality","kind","episode",...}. Movies
# have no mirrors in the SSR payload (#download is an empty stub) — their
# episodes() is a single self-pointing item and downloads() stays empty.
import html as _html
import re
import urllib.parse

from ._base import fetch_soup, cached, safe, http_get, HEADERS, full_image

BASE = 'https://nimegami.id'


def _cards(soup):
  # Listing cards: a.poster-link → img.poster-image + the post URL. Title
  # rides in aria-label ("Lihat X") / img alt; normalize the /_next/image
  # proxy URL down to the poster file itself (full_image strips sizing).
  out, seen = [], set()
  for a in soup.select('a.poster-link'):
    href = a.get('href') or ''
    if not href or href in seen:
      continue
    seen.add(href)
    img = a.find('img')
    src = (img.get('src') or img.get('data-src') or '') if img else ''
    alt = (img.get('alt') or '').strip() if img else ''
    title = alt or re.sub(r'^Lihat\s+', '', a.get('aria-label') or '').strip()
    if not title:
      continue
    if src.startswith('/_next/image/'):
      qs = urllib.parse.parse_qs(urllib.parse.urlparse(src).query)
      inner = (qs.get('url') or [''])[0]
      src = BASE + inner if inner.startswith('/') else inner
    out.append({'title': title, 'url': urllib.parse.urljoin(BASE + '/', href),
                'image': src, 'image_full': full_image(src)})
  return out


@safe([])
@cached(ttl=300)
def search_anime(query):
  # ?q= on the listing is the real search (the home form GETs it). Verified
  # live: it returns matching poster cards incl. the canonical post
  # (e.g. /one-piece-sub-indo/) without drowning it in spin-offs.
  q = urllib.parse.quote_plus(query)
  return _cards(fetch_soup(f'{BASE}/anime/?q={q}'))


@safe([])
@cached(ttl=300)
def latest():
  # /anime/?sort=updated is newest-first (pagination to page 170 at probe).
  return _cards(fetch_soup(BASE + '/anime/?sort=updated'))


@safe([])
# Full catalog — live fuzzy search source. Cached by _get_catalog, not here.
def list_all():
  # Paging via ?page=N on the updated sort; stop when a page brings no new
  # URLs. Cap 200 pages — ponytail: mirrors refresh progressively; the site
  # paginates to 170 pages at probe time, the cap just guards runaways.
  out, seen = [], set()
  for page in range(1, 201):
    cards = _cards(fetch_soup(f'{BASE}/anime/?sort=updated&page={page}'))
    fresh = [c for c in cards if c['url'] not in seen]
    if not fresh:
      break
    for c in fresh:
      seen.add(c['url'])
      out.append({'title': c['title'], 'url': c['url']})
  return out


@safe({})
@cached(ttl=600)
def info(url):
  soup = fetch_soup(url)
  h1 = soup.find('h1')
  title = h1.get_text(' ', strip=True) if h1 else ''
  thumb = None
  for im in soup.find_all('img'):
    if 'posters' in (im.get('src') or ''):
      thumb = im
      break
  img = ''
  if thumb:
    img = thumb.get('src') or ''
    if img.startswith('/_next/image/'):
      qs = urllib.parse.parse_qs(urllib.parse.urlparse(img).query)
      inner = (qs.get('url') or [''])[0]
      img = BASE + inner if inner.startswith('/') else inner
  # Synopsis: first long <p> that isn't the site boilerplate.
  syn = ''
  for p in soup.find_all('p'):
    t = p.get_text(' ', strip=True)
    if len(t) > 150 and 'Nimegami adalah situs' not in t:
      syn = t
      break
  return {'title': title, 'image': img, 'synopsis': syn}


def _payload_links(html_text):
  # RSC payload mirror objects: unescape the JS-string escaping, then walk
  # url/provider/quality/episode tuples in order. Flat scan — the payload
  # is a long JSON-ish blob, no bracket matching needed.
  un = html_text.replace('\\"', '"')
  for m in re.finditer(
      r'"url":"([^"]+)","playUrl":"[^"]*","mode":"[^"]*","provider":"([^"]*)",'
      r'"label":"[^"]*","host":"([^"]*)","quality":"([^"]*)",'
      r'"kind":"([^"]*)"(?:,"episode":(\d+))?', un):
    yield m.groups()  # (url, provider, host, quality, kind, episode-or-None)


@safe([])
@cached(ttl=300)
def episodes(url):
  # Post page = every episode's mirrors in one payload. Episodes are the
  # distinct episode numbers; a movie post has none (single self item).
  # URL carries ?ep=N so downloads() (same URL) can pick its mirrors —
  # fragments would die on fetch, and the app passes this URL straight to
  # /api/downloads (server strips nothing; _same_host compares hostname).
  base = url.split('?')[0].split('#')[0]
  soup = fetch_soup(base)
  nums = sorted({int(ep) for *_, kind, ep in _payload_links(str(soup))
                 if ep and kind == 'episode'})
  if nums:
    return [{'title': f'Episode {n}',
             'url': f'{base}?ep={n}'} for n in nums]
  # Movie / no-mirror post: one item pointing at itself (downloads() empty).
  h1 = soup.find('h1')
  title = h1.get_text(' ', strip=True) if h1 else ''
  return [{'title': title or 'Episode 1', 'url': url}]


# Hosts whose payload URLs the existing ext scrapers can actually resolve.
# Key = payload host for most; server labels route play/download (see
# server._play / _dl_worker): 'BerkasDrive' rides the berkasdrive resolver,
# 'FileDon' the filedon one, 'Mega'/'Pdrain' the legacy paths. Everything
# else (AceFile/VikingFile/GoFile/Krakenfiles/Filesim/LetsUp/Racaty/MegaUp/
# mp4upload/desudrive/workers proxies) is JS-gated or unverified — skipped
# rather than offered dead.
_MIRROR_HOSTS = {
  'mega.nz': 'Mega',
  'pixeldrain.com': 'Pdrain',
  'www.pixeldrain.com': 'Pdrain',
  'filedon.co': 'FileDon',
  'nimegami.id': 'BerkasDrive',
  'gdriveplayer.me': 'GDrive',
  'drive.google.com': 'GDrive',
}


@safe({})
@cached(ttl=60)
def downloads(url):
  # url is the post page; the episode to mirror is encoded by the caller in
  # the URL itself? No — episodes() returns the post URL for every episode,
  # so downloads() needs the episode number. Contract callers pass the
  # episode URL built by episodes(): post URL + '#ep<N>' fragment is NOT
  # used (fragments die on fetch). Instead the post page carries all
  # episodes; return the mirrors for... see _downloads_ep below.
  # (Kept simple: parse ?ep= when present, else episode 1.)
  ep = None
  u = urllib.parse.urlparse(url)
  qs = urllib.parse.parse_qs(u.query)
  if qs.get('ep'):
    try:
      ep = int(qs['ep'][0])
    except ValueError:
      ep = None
  page_url = urllib.parse.urlunparse(u._replace(query='', fragment=''))
  return _downloads_ep(page_url, ep)


def _downloads_ep(page_url, ep):
  soup = fetch_soup(page_url)
  out = {}
  counters = {}
  seen = set()

  def _add(src, provider, host, quality):
    src = _html.unescape((src or '').strip())
    srv = None
    if host == 'nimegami.id' and '/download/' in src:
      srv = 'BerkasDrive'  # /<slug>-sub-indo/download/<ep>/<q>/<hash>/ path
      if src.startswith('/'):
        src = BASE + src
    elif host in ('mega.nz',):
      srv = 'Mega'
    elif host.endswith('pixeldrain.com'):
      srv = 'Pdrain'
    elif host == 'filedon.co':
      srv = 'FileDon'
      m = re.search(r'filedon\.co/(?:view|embed)/([A-Za-z0-9_-]+)', src)
      if not m:
        return
      src = f'https://filedon.co/embed/{m.group(1)}'
    elif host in ('gdriveplayer.me', 'drive.google.com'):
      srv = 'GDrive'
    if srv is None:
      return
    key = (srv, src)
    if key in seen:
      return
    seen.add(key)
    lab = (quality or srv).strip() or srv
    counters[srv] = counters.get(srv, 0) + 1
    out.setdefault(lab, {})[f'{srv} {counters[srv]}'] = src

  for u_, prov, host, quality, kind, epnum in _payload_links(str(soup)):
    if kind != 'episode':
      continue  # batch rows carry no episode number and link to batch zips
    if ep is not None and epnum:
      if int(epnum) != ep:
        continue
    elif epnum:
      continue  # no ep requested → only ep-less (movie) rows qualify below
    _add(u_, prov, host, quality)
  return out
