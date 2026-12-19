# Otakudesu provider (otakudesu.la — redesign WP theme): search, latest,
# catalog, info, episodes, video embeds. Cards = article.bs > a.tip.
import base64
import re
from ._base import fetch_soup, cached, safe, full_image

BASE = 'https://otakudesu.la'


def _cards(soup):
  # Series cards: article.bs → a.tip (href, title attr) + poster img.
  out = []
  for c in soup.select('article.bs'):
    a = c.select_one('a.tip[href]')
    if not a:
      continue
    img = c.find('img')
    src = (img.get('src') or img.get('data-src') or '') if img else ''
    out.append({
      'title': (a.get('title') or a.get_text(' ', strip=True)).strip(),
      'url': a['href'],
      'image': src,
      'image_full': full_image(src),
    })
  return out


@safe([])
@cached(ttl=300)
def search_anime(query):
  q = query.replace(' ', '+')
  return _cards(fetch_soup(f'{BASE}/?s={q}&post_type=anime'))


@safe([])
@cached(ttl=300)
def latest():
  # "Rilis Terbaru" rail: series archive sorted by update.
  return _cards(fetch_soup(f'{BASE}/series/?status=&type=&order=update'))


@safe([])
# Full catalog — live fuzzy search source. Cached by _get_catalog, not here.
def list_all():
  # Series archive, 30/page. Cap 20 pages (600 titles) — ponytail.
  out, seen = [], set()
  for page in range(1, 21):
    cards = _cards(fetch_soup(f'{BASE}/series/?page={page}&status=&type=&order=update'))
    fresh = [c for c in cards if c['url'] not in seen]
    if not fresh:
      break
    for c in fresh:
      seen.add(c['url'])
      out.append({'title': c['title'], 'url': c['url']})
    if len(cards) < 30:
      break
  return out


@safe({})
@cached(ttl=600)
def info(url):
  soup = fetch_soup(url)
  h1 = soup.find('h1')
  thumb = soup.select_one('.thumb img')
  syn = soup.select_one('div.synp .entry-content')
  return {
    'title': h1.get_text(strip=True) if h1 else '',
    'image': (thumb.get('src') or '') if thumb else '',
    'synopsis': syn.get_text(' ', strip=True) if syn else '',
  }


@safe([])
@cached(ttl=300)
def episodes(url):
  soup = fetch_soup(url)
  eps = []
  for a in soup.select('div.eplister li a[href]'):
    if 'episode' not in a['href']:
      continue
    num = a.select_one('.epl-num')
    label = num.get_text(strip=True) if num else ''
    title = f'Episode {label}' if label else a.get_text(' ', strip=True)
    # Site list order is scrambled (extra old eps appended) → sort by number.
    eps.append((int(label) if label.isdigit() else None, {'title': title, 'url': a['href']}))
  eps.sort(key=lambda x: (x[0] is None, x[0] or 0))
  return [e for _, e in eps]


@safe({})
@cached(ttl=60)
def downloads(url):
  # Episode page has no download links — only <select.mirror> options holding
  # base64 of an iframe (Blogger video player). Decode → return embed URLs;
  # ext/blogger.scrape resolves the embed to a googlevideo stream later.
  soup = fetch_soup(url)
  sel = soup.find('select', class_='mirror')
  embeds = []
  for opt in (sel.find_all('option') if sel else []):
    val = (opt.get('value') or '').strip()
    if not val:
      continue
    try:
      html_txt = base64.b64decode(val).decode('utf-8', 'replace')
    except Exception:
      continue
    src = re.search(r'src="([^"]+)"', html_txt)
    if src and src.group(1) not in embeds:
      embeds.append(src.group(1))
  return {'Blogger': {f'Blogger {i}': u for i, u in enumerate(embeds, 1)}}
