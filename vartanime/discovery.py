# AniList discovery client — replaces list_all/latest/search_anime as the
# list source. Public GraphQL, no auth, native urllib
# (http_post_json_with_headers), unauthenticated limit is 30 req/min per
# IP (x-ratelimit-limit header, measured live 2026-12-22 — NOT 90) →
# @cached TTL + proactive header throttle below.
import concurrent.futures
import json
import random
import re
import sys
import threading
import time
import urllib.error

from . import history
from .plugins._base import cached, http_post_json_with_headers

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
      tags { name category isAdult rank }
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
#   - hide outright: isAdult, genre Hentai, or an adult-flagged Sexual
#     Content tag at rank >= _HIDE_MIN_RANK — never surface.
#   - blur_cover: genre Ecchi, a high-rank Nudity tag, or an adult-flagged
#     *visual* Sexual Content tag (_BLUR_SEXUAL_TAGS) at rank >=
#     _BLUR_TAG_RANK — item stays, frontend blurs the cover until hover.
#     Plot/theme Sexual Content tags (e.g. Prostitution on Kusuriya S3,
#     rank 80) do NOT blur: they describe the story, not the cover. Both
#     gates are rank-based, not bare
#     presence: the Nudity tag sits on plenty of normal covers (Vinland
#     Saga rank 26, AoT 20 — one fanservice scene is enough), and ecchi TV
#     carries stray adult tags (measured live 2026-12-22: Dark Summoner to
#     Dekiteiru Hypersexuality 77, Prison School Femdom 85) while real
#     hentai stacks isAdult + Hentai genre + tags at rank 91-97. So the
#     hide gate sits at 90 (below it: safety net only, the top signals
#     stay redundant) and survivors with a >=70 adult tag blur instead of
#     vanishing — Dark Summoner/Prison School stay listed, cover blurred.
_BLUR_MIN_RANK = 80
_BLUR_TAG_RANK = 70
_HIDE_MIN_RANK = 90
_BLOCK_GENRES = {'Hentai'}
_BLUR_GENRES = {'Ecchi'}
_BLUR_TAGS = {'Nudity'}
# Visual-only Sexual Content tags that signal a suggestive cover. Plot/theme
# tags (Prostitution, Slavery, ...) stay unblurred even at high rank.
_BLUR_SEXUAL_TAGS = {'Nudity', 'Hypersexuality', 'Femdom', 'Boobjob',
                     'Fellatio', 'Large Breasts', 'Tentacles'}

_LOOKUP_BUDGET = 10  # fresh AniList asks allowed per apply_nsfw_flags rail load
_LOOKUP_MIN = 0.8
# Season/part suffixes that don't change identity of the base series on
# provider scrapes ("... 2nd Season", "Part 2"). _normTitle strips these so
# lookup matches the base AniList entry (Dark Summoner to Dekiteiru vs
# "JK Dark Summoner to Deki......Teinai!?" shares only the english side).
_LOOKUP_SUFFIX = re.compile(
    r'\b(?:season\s*\d+|\d+(?:st|nd|rd|th)\s*season|part\s*\d+|cour\s*\d+|'
    r'final\s*season|ova|ona|movie|special|pv)\b')

# Rate-limit / 429 handling (AniList unauth: 30 req/min per IP):
#  - _note_headers: snapshot X-RateLimit-{Remaining,Reset} from every
#    response (incl. 429s) → _acquire fails fast/down-waits BEFORE the
#    server has to say 429, instead of eating one and parking 60-120s.
#  - _acquire: global pacer serializing actual POSTs through a token
#    bucket seeded from the last header snapshot — stop firing when
#    remaining hits 0, sleep until Reset only when needed.
#  - A hard 429 still honors Retry-After once and trips a global
#    cooldown so later callers fail fast / fail open. Positive results
#    ride the @cached TTLs; misses get a longer negative cache below
#    because @cached deliberately never stores None.
_cooldown_until = 0.0
_COOLDOWN_FALLBACK = 60  # no/invalid Retry-After header
_LOOKUP_MISS = {}        # title -> monotonic ts
_LOOKUP_MISS_TTL = 3600  # was 300: dead titles re-asked hourly, not 5-minutely

# Header snapshot from the most recent AniList response (any thread).
# _GUARD protects the triple; _remaining=None means "unknown yet" (no
# response seen) → pacer assumes full bucket and lets the first burst
# through, whose headers then seed the real values.
_RL_LOCK = threading.Lock()
_rl_remaining = None     # int | None
_rl_reset_at = 0.0       # monotonic ts when the window refills
_rl_limit = 30           # unauth default; header overrides when seen


def _geth(headers, name):
  try:
    return headers.get(name) if headers else None
  except Exception:
    return None


def _note_headers(headers):
  global _rl_remaining, _rl_reset_at, _rl_limit
  rem = _geth(headers, 'X-RateLimit-Remaining')
  rst = _geth(headers, 'X-RateLimit-Reset')
  lim = _geth(headers, 'X-RateLimit-Limit')
  if rem is None and rst is None and lim is None:
    return
  with _RL_LOCK:
    try:
      _rl_remaining = int(rem) if rem is not None else _rl_remaining
    except (TypeError, ValueError):
      pass
    try:
      _rl_limit = int(lim) if lim is not None else _rl_limit
    except (TypeError, ValueError):
      pass
    try:
      if rst is not None:
        _rl_reset_at = max(_rl_reset_at, float(rst) - time.time()
                           + time.monotonic())
    except (TypeError, ValueError):
      pass


def _acquire():
  global _rl_remaining
  # Proactive throttle, called before every AniList POST. Returns True
  # when the caller may fire now, False when the server-side window is
  # exhausted/unknown-exhausted and the caller should fail fast (lookup:
  # fail-open None) or raise the cooldown-style 429 (_get). Does NOT
  # sleep-hammer: one bounded wait until Reset (cap 120s), then re-check
  # once — the next caller's _note_headers refresh moves the goalposts
  # anyway.
  if _cooldown_left() > 0:
    return False
  with _RL_LOCK:
    rem, reset_at = _rl_remaining, _rl_reset_at
  now = time.monotonic()
  if rem is None:
    return True  # no snapshot yet — first requests seed it
  if rem > 0:
    # Reserve one slot so parallel workers don't all see "5 left" and
    # fire 5 at once past the limit.
    with _RL_LOCK:
      if _rl_remaining is not None and _rl_remaining > 0:
        _rl_remaining -= 1
        return True
    return False
  # rem == 0: window exhausted on the server's count. Wait until Reset
  # (bounded) then let ONE caller through to re-seed via its headers.
  # If Reset already passed (or was never sent, e.g. a bare 429) fall
  # through to the optimistic refill below — otherwise _rl_remaining
  # would sit at 0 forever with nobody able to fire the request that
  # would refresh it.
  if reset_at > now:
    wait = reset_at - now
    if wait > 120:
      return False
    time.sleep(wait)
    now = time.monotonic()
    if now < reset_at:
      return False  # sleep was cut short / clock moved; fail fast
  with _RL_LOCK:
    if _rl_remaining == 0:
      _rl_remaining = _rl_limit  # optimistic refill; headers correct it
      _rl_remaining -= 1
      return True
  return False


def _post(query, variables):
  # Single AniList POST choke point: throttle-gated, header-noted.
  # Raises urllib.error.HTTPError (429 incl.) on failure — callers keep
  # their existing 429 handling. _acquire=False → synthesize the same
  # 429 _get raises during cooldown so callers surface it uniformly.
  if not _acquire():
    raise urllib.error.HTTPError(
        f'{BASE}/', 429, 'Too Many Requests (AniList rate-limit)', None, None)
  payload, headers = http_post_json_with_headers(
      f'{BASE}/', {'query': query, 'variables': variables})
  _note_headers(headers)
  return payload


def _cooldown_left():
  return max(0.0, _cooldown_until - time.monotonic())


def _wait_hint(e, attempt):
  # Seconds to wait before retrying a 429: Retry-After when the server
  # sent a sane one, else exponential-ish fallback. Capped so a hostile
  # header can't park a worker thread for minutes.
  hdr = None
  try:
    hdr = e.headers.get('Retry-After') if e.headers else None
  except Exception:
    hdr = None
  try:
    wait = int(hdr)
  except (TypeError, ValueError):
    wait = _COOLDOWN_FALLBACK * (attempt + 1)
  return max(1, min(wait, 120))


def _trip_cooldown(e, attempt):
  global _cooldown_until
  _cooldown_until = time.monotonic() + _wait_hint(e, attempt)
  print(f'[discovery] AniList 429 cooldown {_cooldown_until - time.monotonic():.0f}s',
        file=sys.stderr)


def _hide(a):
  if a.get('isAdult'):
    return True
  if _BLOCK_GENRES & set(a.get('genres') or []):
    return True
  return any(t.get('category') == 'Sexual Content' and t.get('isAdult')
             and (t.get('rank') or 0) >= _HIDE_MIN_RANK
             for t in a.get('tags') or [])


def _blur_cover(a):
  if _BLUR_GENRES & set(a.get('genres') or []):
    return True
  return any(
      (t.get('name') in _BLUR_TAGS and (t.get('rank') or 0) >= _BLUR_MIN_RANK)
      or (t.get('category') == 'Sexual Content' and t.get('isAdult')
          and t.get('name') in _BLUR_SEXUAL_TAGS
          and (t.get('rank') or 0) >= _BLUR_TAG_RANK)
      for t in a.get('tags') or [])


_LOOKUP_QUERY = '''query ($search: String) {
  Page(perPage: 3) {
    media(type: ANIME, search: $search, sort: SEARCH_MATCH) {
      id
      isAdult
      title { romaji english }
      genres
      tags { name category isAdult rank }
    }
  }
}'''


def _norm_title(s):
  s = (s or '').lower()
  s = _LOOKUP_SUFFIX.sub(' ', s)
  s = re.sub(r'[^a-z0-9]+', ' ', s)
  return ' '.join(s.split())


# -- Persist layer ---------------------------------------------------------
# In-memory @cached dies on restart → cold burst re-fires every launch.
# These helpers sit UNDER @cached: on memory miss, check SQLite first
# (warm across restarts, zero AniList asks); after a fresh fetch, write
# through. Fail-soft: history.cache_get/put never raise, and JSON
# round-trips are guarded here too.
def _persist_get(key):
  raw = history.cache_get(key)
  if raw is None:
    return None
  try:
    return json.loads(raw)
  except Exception:
    return None


def _persist_put(key, value, ttl):
  try:
    history.cache_put(key, json.dumps(value), ttl)
  except Exception:
    pass


def _cached_persist(key, ttl, fn):
  # L2 (SQLite) check → fn() → L1+L2 fill. Caller wraps with @cached so
  # the hot path stays in RAM; this only runs on L1 miss/cold start.
  # Empty results are not persisted (same rule as _base.cached) so a
  # transient empty doesn't stick for the whole TTL.
  hit = _persist_get(key)
  if hit is not None:
    return hit
  val = fn()
  if val not in (None, [], {}):
    _persist_put(key, val, ttl)
  return val


@cached(ttl=3600)
def lookup_flags(title):
  # Persist wrapper: L2 hit (incl. persisted miss sentinel) short-circuits
  # before any AniList ask; L1 is @cached above. _lookup_flags_uncached
  # holds the real logic (throttle/budget/miss-cache) untouched.
  if not title:
    return None
  key = f'lookup:{title}'
  hit = _persist_get(key)
  if hit is not None:
    return None if hit.get('_miss') else hit
  val = _lookup_flags_uncached(title)
  if val is None:
    # Persist the miss too: a dead title would otherwise be re-asked on
    # every restart. Sentinel row with the miss TTL (3600s).
    _persist_put(key, {'_miss': True}, _LOOKUP_MISS_TTL)
  else:
    _persist_put(key, val, 3600)
  return val


def _lookup_flags_uncached(title):
  # ponytail: per-title AniList SEARCH_MATCH, token-overlap guard (>=0.8
  # seperti resolve._score) buat ngindarin match judul tetangga. Return
  # None kalau miss/error → caller fail-open (item tetep tampil). Misses
  # are negative-cached 3600s (see _LOOKUP_MISS) so long sessions don't
  # re-ask AniList the same dead title on every rail reload.
  if not title:
    return None
  ts = _LOOKUP_MISS.get(title)
  if ts is not None and time.monotonic() - ts < _LOOKUP_MISS_TTL:
    return None
  if _cooldown_left() > 0:
    return None
  # Proactive: budget exhausted → fail open now, not after a 429.
  # _post/_acquire will also gate, but checking the snapshot here keeps
  # the miss-cache write below from poisoning a throttled title for an
  # hour when we never actually asked.
  with _RL_LOCK:
    _rem = _rl_remaining
  if _rem is not None and _rem <= 0:
    return None
  try:
    payload = _post(_LOOKUP_QUERY, {'search': title})
    media = (payload.get('data') or {}).get('Page', {}).get('media') or []
  except urllib.error.HTTPError as e:
    if e.code == 429:
      _trip_cooldown(e, 0)
      # Local throttle 429s (cooldown / header budget / synthetic) mean
      # we never asked AniList — don't miss-cache this title for an hour,
      # next rail reload should retry it. A real server 429 also lands
      # here, but it trips the global cooldown above anyway, so the
      # title gets retried after cooldown either way.
      return None
    _LOOKUP_MISS[title] = time.monotonic()
    return None
  except Exception:
    # Transient (network/timeout/5xx-ish): don't poison the miss cache
    # for an hour on an outage blip.
    return None
  want = set(_norm_title(title).split())
  if not want:
    return None
  best = None
  best_f1 = 0.0
  for m in media:
    t = m.get('title') or {}
    # Score romaji and english separately: union-ing both token sets tanks
    # precision (Dark Summoner to Dekiteiru romaji=4 tokens vs english
    # "I'm Dating a Dark Summoner" = 5 — union 8 → precision 0.5 → F1 0.67
    # < 0.8 despite exact romaji match). Take the best single-side F1.
    for cand_s in (t.get('romaji'), t.get('english')):
      cand = set(_norm_title(cand_s).split())
      if not cand:
        continue
      inter = want & cand
      if not inter:
        continue
      recall = len(inter) / len(want)
      precision = len(inter) / len(cand)
      f1 = 2 * recall * precision / (recall + precision)
      if f1 > best_f1:
        best_f1 = f1
        best = m
  if best is None or best_f1 < _LOOKUP_MIN:
    _LOOKUP_MISS[title] = time.monotonic()
    return None
  return {'hide': _hide(best), 'blur': _blur_cover(best)}


def apply_nsfw_flags(items):
  # Provider-scraped rail items carry no AniList metadata (title/url/image
  # only) — lookup by title, drop hide-flagged, tag blur_cover on ecchi.
  # Fail-open: miss/error → item passes through unflagged.
  # Cold lookup diparalelkan (2 worker; AniList 30 req/min unauth, cache
  # menahan sebagian besar) — merge tetap serial, urutan hasil = urutan
  # input. Budget: at most _LOOKUP_BUDGET fresh AniList asks per rail
  # reload (remaining beyond that pass through unflagged); cached/miss
  # hits above are free and don't count. This was the burst that ate the
  # whole 30/min window in one rail load.
  items = items or []
  if not items:
    return []
  budget = [_LOOKUP_BUDGET]

  def _lookup(it):
    title = it.get('title') or ''
    # Free paths (cache hit / miss-cache / throttle-skip) return quickly
    # without touching budget; only a real fresh ask decrements. We
    # approximate "fresh" by checking budget around the call: snapshot
    # before, and if the call actually went to AniList the miss-cache /
    # result state changed — simpler and honest enough: count every
    # title not short-circuited by the miss-cache/cooldown pre-checks.
    ts = _LOOKUP_MISS.get(title)
    if ts is not None and time.monotonic() - ts < _LOOKUP_MISS_TTL:
      return lookup_flags(title)
    if _cooldown_left() > 0:
      return None
    with _RL_LOCK:
      rem = _rl_remaining
    if rem is not None and rem <= 0:
      return None
    if budget[0] <= 0:
      return None
    budget[0] -= 1
    return lookup_flags(title)

  with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    flags_list = list(ex.map(_lookup, items))
  out = []
  for it, flags in zip(items, flags_list):
    if flags and flags.get('hide'):
      continue
    if flags and flags.get('blur'):
      it = {**it, 'blur_cover': True}
    out.append(it)
  return out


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
  # so transient errors don't stick; one retry covers web + RN). A 429 is
  # different: wait out Retry-After once, and if the server still says no,
  # trip a global cooldown (later calls raise immediately instead of
  # burning quota) and re-raise so the caller surfaces it. Proactive
  # gating lives in _post/_acquire (header snapshot) — here we just keep
  # the hard-429 path.
  # Overfetch +25 (cap 50) so filtering adult/hentai out in _items doesn't
  # shrink grids/search below the requested count.
  _per = int(variables.get('perPage', take))
  variables = {**variables, 'perPage': min(50, _per + 25)}
  last = None
  for attempt in range(2):
    if _cooldown_left() > 0:
      raise urllib.error.HTTPError(
          f'{BASE}/', 429, 'Too Many Requests (AniList cooldown)', None, None)
    try:
      payload = _post(_QUERY, variables)
      if 'data' not in payload:
        raise RuntimeError(f'AniList error: {payload.get("errors") or payload}')
      return _items(payload['data'].get('Page', {}).get('media'), take)
    except urllib.error.HTTPError as e:
      last = e
      if e.code == 429:
        if attempt == 0:
          time.sleep(_wait_hint(e, attempt))
          continue
        _trip_cooldown(e, attempt)
      elif attempt == 0:
        time.sleep(0.8)
    except Exception as e:
      last = e
      if attempt == 0:
        time.sleep(0.8)
  raise last


# Catalog/list endpoints: @cached (L1 RAM) + _cached_persist (L2 SQLite)
# so a restart is warm instead of re-bursting AniList. Keys mirror the
# function signature (stable across restarts; season/year included where
# the query depends on the calendar).
@cached(ttl=86400)
def top(n=24):
  return _cached_persist(f'top:{n}', 86400, lambda: _get(
      {'perPage': n, 'sort': ['POPULARITY_DESC']}, n))


@cached(ttl=3600)
def seasonal(n=24):
  # Was its own query (POPULARITY_DESC this season) separate from
  # ongoing() (RELEASING this season) — two near-identical cold fetches
  # per Home load. Now reads the shared ongoing() pool (one AniList ask
  # serves hero + seasonal); ongoing is POPULARITY_DESC RELEASING so the
  # pool order still matches. Pool is 50 deep; asking n>50 falls back to
  # a direct query so callers aren't silently capped.
  def _seasonal_pool():
    pool = ongoing(_HERO_POOL)
    if n <= len(pool):
      return pool[:n]
    import datetime
    now = datetime.datetime.now()
    season = _SEASONS[(now.month - 1) // 3]
    return _get({'perPage': n, 'season': season, 'seasonYear': now.year,
                 'sort': ['POPULARITY_DESC']}, n)
  import datetime
  now = datetime.datetime.now()
  skey = f"seasonal:{now.year}:{_SEASONS[(now.month - 1) // 3]}:{n}"
  return _cached_persist(skey, 3600, _seasonal_pool)


_HERO_POOL = 50  # ongoing seasonal pool the banner samples from
_HERO_N = 6


@cached(ttl=1800)
def ongoing(n=_HERO_POOL):
  # Airing right now in the current season (AniList status RELEASING).
  import datetime
  now = datetime.datetime.now()
  season = _SEASONS[(now.month - 1) // 3]
  okey = f'ongoing:{now.year}:{season}:{n}'
  return _cached_persist(okey, 1800, lambda: _get(
      {'perPage': n, 'season': season, 'seasonYear': now.year,
       'status': 'RELEASING', 'sort': ['POPULARITY_DESC']}, n))


def hero(n=_HERO_N):
  # Random sample per request so the banner rotates; the pool itself is cached.
  pool = [it for it in ongoing() if it.get('image_full') or it.get('image')]
  if not pool:
    return seasonal(n)
  return random.sample(pool, min(n, len(pool)))


@cached(ttl=86400)
def by_genre(genre, n=24):
  return _cached_persist(f'genre:{genre}:{n}', 86400, lambda: _get(
      {'perPage': n, 'genre': genre, 'sort': ['POPULARITY_DESC']}, n))


@cached(ttl=300)
def search(query, n=8):
  # ponytail: search stays RAM-only — query space is unbounded (user
  # typing) and TTL is 5 min; persisting it would bloat the table with
  # one-off typos. The throttle in _post still gates every ask.
  return _get({'perPage': n, 'search': query, 'sort': ['SEARCH_MATCH']}, n)


@cached(ttl=86400)
def browse(sort='POPULARITY_DESC', n=50, page=1):
  return _cached_persist(f'browse:{sort}:{n}:{page}', 86400, lambda: _get(
      {'page': page, 'perPage': n, 'sort': [sort]}, n))


# Common genres from AniList's taxonomy (popular in Indonesia).
GENRES = ['Action', 'Adventure', 'Comedy', 'Drama', 'Fantasy', 'Romance',
          'Sci-Fi', 'Shounen', 'Slice of Life', 'Supernatural', 'Sports',
          'Mystery']
