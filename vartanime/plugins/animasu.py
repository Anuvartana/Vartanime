# Animasu provider (v21.animasu.dog — WP animestream theme): search, latest,
# catalog, info, episodes, video mirrors. Cards = div.bs > a (img + .tt title).
import base64
import concurrent.futures
import json
import re
import urllib.parse

from ._base import fetch_soup, cached, safe, http_get, HEADERS, full_image

BASE = 'https://v21.animasu.dog'


def _cards(soup):
  # Series cards: div.bs → a (title attr + img + div.tt text).
  out = []
  for c in soup.select('div.bs'):
    a = c.find('a', href=True)
    if not a:
      continue
    img = c.find('img')
    src = (img.get('src') or img.get('data-src') or '') if img else ''
    tt = c.select_one('.tt')
    title = (tt.get_text(strip=True) if tt else '') or (a.get('title') or '').strip()
    if title.startswith('Nonton Anime '):
      title = title[len('Nonton Anime '):]
    out.append({'title': title, 'url': a['href'], 'image': src, 'image_full': src})
  return out


@safe([])
@cached(ttl=300)
def search_anime(query):
  # Native WP search (?s=) returns proper div.bs cards, but only 10/page and
  # base series (e.g. /anime/one-piece/) never appears in it — the site's
  # search ranking buries the canonical entry under spin-offs/movies. So:
  # merge native cards (with images) + WP REST search (full result set,
  # title/url only) + an exact-slug probe of the canonical detail page.
  # The resolver's _score then picks the base series over the spin-off.
  # Tiga leg jalan paralel (native / REST / slug probe); merge serial di
  # urutan lama (native → REST → slug) supaya dedupe + urutan hasil tidak
  # berubah. ponytail: kumpulkan per-leg lalu merge — thread tidak menyentuh
  # out/seen sama sekali, tidak perlu lock.
  q = query.replace(' ', '+')

  def _native():
    return _cards(fetch_soup(f'{BASE}/?s={q}'))

  def _rest():
    # WP REST search — same 28-result set for One Piece, no 10-card cap.
    # ponytail: no images here; the native cards carry the posters for the
    # hits that overlap, REST-only hits just get an empty image.
    try:
      rest_q = urllib.parse.quote(query)
      _, _, _, body = http_get(
        f'{BASE}/wp-json/wp/v2/search?search={rest_q}&per_page=100',
        timeout=15, headers=HEADERS)
      return [{'title': d.get('title') or '', 'url': d.get('url') or '',
               'image': '', 'image_full': ''}
              for d in json.loads(body.decode('utf-8', 'replace'))]
    except Exception:
      return []  # REST down → native cards alone still work

  def _slug():
    # Exact-slug probe: /anime/<slugified-title>/ redirects to the canonical
    # entry (e.g. one-piece → op-indonesia). Only kept when the slug matches
    # the query exactly (after _norm-ish cleanup) so we don't inject junk.
    slug = re.sub(r'[^a-z0-9]+', '-', query.lower()).strip('-')
    if not slug:
      return []
    try:
      final, status, _, _ = http_get(f'{BASE}/anime/{slug}/', timeout=10, headers=HEADERS)
      if status != 200 or '/anime/' not in final:
        return []
      # Satu parse soup untuk h1 + thumb — dulu fetch_soup(final) dipanggil
      # dua kali (title lalu thumb).
      soup = fetch_soup(final)
      h1 = soup.find('h1')
      title = h1.get_text(strip=True) if h1 else ''
      title = re.sub(r'\s*Sub Indo\s*$', '', title)
      thumb = soup.select_one('.thumb img')
      img = (thumb.get('src') or '') if thumb else ''
      return [{'title': title or query, 'url': final,
               'image': img, 'image_full': full_image(img)}]
    except Exception:
      return []  # slug guess miss (404) is fine — search results above stand

  with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
    native, rest, slug_items = list(ex.map(lambda f: f(), [_native, _rest, _slug]))

  out, seen = [], set()
  for leg in (native, rest, slug_items):
    for item in leg:
      u = item.get('url') or ''
      if u and u not in seen:
        seen.add(u)
        out.append(item)
  return out


@safe([])
@cached(ttl=300)
def latest():
  # Home "Rilis Terbaru" rail: div.listupd cards sorted by update.
  return _cards(fetch_soup(BASE + '/'))


@safe([])
# Full catalog — live fuzzy search source. Cached by _get_catalog, not here.
def list_all():
  # WP archive (?post_type=anime&paged=N), 10/page. Cap 100 pages (1000 titles)
  # — ponytail: full catalog is bigger; mirrors refresh progressively instead.
  out, seen = [], set()
  for page in range(1, 101):
    cards = _cards(fetch_soup(f'{BASE}/?post_type=anime&paged={page}'))
    fresh = [c for c in cards if c['url'] not in seen]
    if not fresh:
      break
    for c in fresh:
      seen.add(c['url'])
      out.append({'title': c['title'], 'url': c['url']})
    if len(cards) < 10:
      break
  return out


@safe({})
@cached(ttl=600)
def info(url):
  soup = fetch_soup(url)
  h1 = soup.find('h1')
  thumb = soup.select_one('.thumb img')
  # No real synopsis on animasu — div.sepele is a boilerplate tagline.
  return {
    'title': h1.get_text(strip=True) if h1 else '',
    'image': (thumb.get('src') or '') if thumb else '',
    'synopsis': '',
  }


@safe([])
@cached(ttl=300)
def episodes(url):
  soup = fetch_soup(url)
  eps, seen = [], set()
  for a in soup.select('div.bxcl.epcheck li a[href]'):
    href = a['href']
    if href in seen or 'nonton-' not in href:
      continue
    seen.add(href)
    # Label is in span.lchx ("Episode 12"); span.dt only says "Tonton".
    lbl = a.select_one('.lchx')
    label = lbl.get_text(strip=True) if lbl else ''
    if not label:
      label = a.get_text(' ', strip=True)
    eps.append({'title': label or 'Episode', 'url': href})
  # Site lists newest-first; app expects ascending.
  num = lambda e: int(re.search(r'\d+', e['title']).group()) if re.search(r'\d+', e['title']) else 0
  eps.sort(key=num)
  return eps


@safe({})
@cached(ttl=60)
def downloads(url):
  # Episode page mirrors live in <select.mirror> options (base64 iframe HTML),
  # same scheme as otakudesu. Decode each → group by the quality in its label
  # ("480p [1]", "720p [2]") → {quality: {server_label: embed_url}}. Only
  # Blogger/Mega/YourUpload embeds are resolvable by the existing ext
  # scrapers — others (abyssplayer etc.) are skipped here rather than offered
  # dead. ponytail: embed URL prefixes double as server names for routing.
  import html as _html
  soup = fetch_soup(url)
  out = {}
  counters = {}

  def _add(src, label):
    src = _html.unescape(src.strip())
    if 'blogger.com/video.g' in src:
      kind, srv, final = 'Blogger', 'Blogger', src
    elif 'mega.nz/embed/' in src:
      kind, srv, final = 'Mega', 'Mega', src.replace('/embed/', '/file/')
    elif 'yourupload.com/embed/' in src:
      kind, srv, final = 'YourUpload', 'YourUpload', src
    else:
      return
    m = re.match(r'\s*(\d+p)\b', label or '')
    res = m.group(1) if m else kind
    counters[kind] = counters.get(kind, 0) + 1
    out.setdefault(res, {})[f'{srv} {counters[kind]}'] = final

  sel = soup.find('select', class_='mirror')
  if sel:
    for opt in sel.find_all('option'):
      val = (opt.get('value') or '').strip()
      if not val:
        continue
      try:
        decoded = base64.b64decode(val).decode('utf-8', 'replace')
      except Exception:
        continue
      src = re.search(r'src="([^"]+)"', decoded)
      if src:
        _add(src.group(1), opt.get_text(strip=True))
  if not out:
    # Fallback: default player iframe when no mirror list is rendered.
    fr = soup.select_one('#pembed iframe')
    if fr and fr.get('src'):
      _add(fr['src'], '')
  return out
