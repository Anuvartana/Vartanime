# AniList discovery client — replaces list_all/latest/search_anime as the
# list source. Public GraphQL, no auth, native urllib (http_post_json),
# 90 req/min limit → @cached TTL is enough, no throttle.
import json
import random
import re

from .plugins._base import cached, http_post_json

BASE = 'https://graphql.anilist.co'

# AniList seasons (JST): WINTER=Jan-Mar, SPRING=Apr-Jun, SUMMER=Jul-Sep, FALL=Oct-Dec
_SEASONS = ['WINTER', 'SPRING', 'SUMMER', 'FALL']

_QUERY = '''query ($page: Int, $perPage: Int, $search: String, $season: MediaSeason,
                  $seasonYear: Int, $genre: String, $sort: [MediaSort],
                  $status: MediaStatus) {
  Page(page: $page, perPage: $perPage) {
    media(type: ANIME, search: $search, season: $season, seasonYear: $seasonYear,
          genre: $genre, sort: $sort, status: $status) {
      id
      isAdult
      title { romaji english }
      coverImage { large extraLarge }
      description
      genres
      tags { name category isAdult }
      averageScore
      startDate { year }
    }
  }
}'''


# AniList descriptions can run 800+ chars; the UI shows them whole (detail
# page) or capped at 3 lines (hero). Cut at the last space before the cap so
# we never end mid-word, and mark it with an ellipsis. Short ones pass through.
_DESC_CAP = 400

# NSFW/ecchi handling: isAdult alone misses ecchi whose covers are
# suggestive but AniList doesn't flag adult (verified live: DxD, To Love-Ru,
# Prison School all isAdult=false yet carry Ecchi genre + Nudity tag rank
# 80-97). Two tiers in _items:
#   - hide outright: isAdult, genre Hentai, or any adult-flagged Sexual
#     Content tag — never surface.
#   - blur_cover: genre Ecchi or tag Nudity (AniList's own tag, not flagged
#     adult) — item stays, frontend blurs the cover until hover.
_BLOCK_GENRES = {'Hentai'}
_BLUR_GENRES = {'Ecchi'}
_BLUR_TAGS = {'Nudity'}


def _hide(a):
  if a.get('isAdult'):
    return True
  if _BLOCK_GENRES & set(a.get('genres') or []):
    return True
  return any(t.get('category') == 'Sexual Content' and t.get('isAdult')
             for t in a.get('tags') or [])


def _blur_cover(a):
  if _BLUR_GENRES & set(a.get('genres') or []):
    return True
  return any(t.get('name') in _BLUR_TAGS for t in a.get('tags') or [])


def _clean_desc(raw):
  txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', raw or '')).strip()
  if len(txt) <= _DESC_CAP:
    return txt
  cut = txt[:_DESC_CAP]
  sp = cut.rfind(' ')
  if sp > 0:
    cut = cut[:sp]
  return cut.rstrip() + '…'


def _items(media_list, take=24):
  # AniList → item contract {id, title, image, image_full, synopsis, genres, score, year, blur_cover}
  out = []
  for a in media_list or []:
    if _hide(a):  # adult/hentai — never surface in UI (see _hide)
      continue
    t = a.get('title') or {}
    img = a.get('coverImage') or {}
    desc = _clean_desc(a.get('description') or '')
    out.append({
      'id': f"anilist-{a.get('id')}",
      'title': t.get('romaji') or t.get('english') or '',
      'image': img.get('large') or '',
      'image_full': img.get('extraLarge') or '',
      'synopsis': desc,
      'genres': sorted(a.get('genres') or []),
      'score': round((a.get('averageScore') or 0) / 10, 2) or None,
      'year': (a.get('startDate') or {}).get('year'),
      'blur_cover': _blur_cover(a),
    })
  return out[:take]


def _get(variables, take=24):
  # AniList intermittent 5xx/gateway → retry 1x (empty results aren't cached,
  # so transient errors don't stick; one retry covers web + RN).
  # Overfetch +25 (cap 50) so filtering adult/hentai out in _items doesn't
  # shrink grids/search below the requested count.
  import time
  _per = int(variables.get('perPage', take))
  variables = {**variables, 'perPage': min(50, _per + 25)}
  last = None
  for attempt in range(2):
    try:
      payload = http_post_json(f'{BASE}/', {'query': _QUERY, 'variables': variables})
      if 'data' not in payload:
        raise RuntimeError(f'AniList error: {payload.get("errors") or payload}')
      return _items(payload['data'].get('Page', {}).get('media'), take)
    except Exception as e:
      last = e
      if attempt == 0:
        time.sleep(0.8)
  raise last


@cached(ttl=86400)
def top(n=24):
  return _get({'perPage': n, 'sort': ['POPULARITY_DESC']}, n)


@cached(ttl=3600)
def seasonal(n=24):
  import datetime
  now = datetime.datetime.now()
  season = _SEASONS[(now.month - 1) // 3]
  return _get({'perPage': n, 'season': season, 'seasonYear': now.year,
               'sort': ['POPULARITY_DESC']}, n)


_HERO_POOL = 50  # ongoing seasonal pool the banner samples from
_HERO_N = 6


@cached(ttl=1800)
def ongoing(n=_HERO_POOL):
  # Airing right now in the current season (AniList status RELEASING).
  import datetime
  now = datetime.datetime.now()
  season = _SEASONS[(now.month - 1) // 3]
  return _get({'perPage': n, 'season': season, 'seasonYear': now.year,
               'status': 'RELEASING', 'sort': ['POPULARITY_DESC']}, n)


def hero(n=_HERO_N):
  # Random sample per request so the banner rotates; the pool itself is cached.
  pool = [it for it in ongoing() if it.get('image_full') or it.get('image')]
  if not pool:
    return seasonal(n)
  return random.sample(pool, min(n, len(pool)))


@cached(ttl=86400)
def by_genre(genre, n=24):
  return _get({'perPage': n, 'genre': genre, 'sort': ['POPULARITY_DESC']}, n)


@cached(ttl=300)
def search(query, n=8):
  return _get({'perPage': n, 'search': query, 'sort': ['SEARCH_MATCH']}, n)


@cached(ttl=86400)
def browse(sort='POPULARITY_DESC', n=50, page=1):
  return _get({'page': page, 'perPage': n, 'sort': [sort]}, n)


# Common genres from AniList's taxonomy (popular in Indonesia).
GENRES = ['Action', 'Adventure', 'Comedy', 'Drama', 'Fantasy', 'Romance',
          'Sci-Fi', 'Shounen', 'Slice of Life', 'Supernatural', 'Sports',
          'Mystery']
