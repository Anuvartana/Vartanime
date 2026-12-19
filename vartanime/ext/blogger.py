# Blogger video embed (blogger.com/video.g?token=...) → direct googlevideo URL(s).
# The embed page ships the already-resolved stream URL(s) inside its JS config
# (data-p attr), JSON-escaped (\u003d) + HTML-escaped (&quot;) → unescape both.
import html
import re
import time
from urllib.parse import parse_qs, urlparse

from ..plugins._base import HEADERS, http_get

_HOSTS = {'www.blogger.com', 'blogger.com'}
# ponytail: host check is suffix-based (any *.blogger.com) — mirrors serve
# embeds from draft.blogger.com too; still anchored, not a wildcard.
_CACHE = {}  # embed url -> (ts, [(label, url)]) — play+download probe the same embed
_CACHE_TTL = 120
# Muxed (video+audio, single-file) itags shown in the embeds we probe live:
# 22 = 720p mp4, 18 = 360p mp4. 480p muxed never appeared (the upload simply
# has no 480p rendition), so preference is 720p-if-present else 360p.
# ponytail: format list is brute-force regex over the page, not a JSON parse
# of streamingData — the URLs are unique and stable regardless of wrapper.
_PREF_ITAGS = ('22', '18')
_LABEL = {'22': '720p', '18': '360p'}


def _formats(page):
  # {itag: url} for every muxed googlevideo format on the embed page.
  page = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), page)
  page = html.unescape(page)
  out = {}
  for u in re.findall(r'https://[^\s"<]+googlevideo\.com/videoplayback[^\s"<]+', page):
    itag = (parse_qs(urlparse(u).query).get('itag') or [''])[0]
    if itag and itag not in out:
      out[itag] = u
  return out


def _is_blogger(url):
  # Host is blogger.com or any *.blogger.com subdomain (draft., www., …).
  host = (urlparse(url).hostname or '').lower()
  return host == 'blogger.com' or host.endswith('.blogger.com') or host in _HOSTS


def list_formats(url):
  # -> [(height_label, url)] available muxed formats, best first (720p, 360p).
  hit = _CACHE.get(url)
  if hit and time.time() - hit[0] < _CACHE_TTL:
    return hit[1]
  if not _is_blogger(url):
    return []
  headers = {**HEADERS, 'Referer': 'https://otakudesu.la/',
             'Sec-Fetch-Dest': 'iframe', 'Sec-Fetch-Mode': 'navigate',
             'Sec-Fetch-Site': 'cross-site'}
  try:
    _, _, _, body = http_get(url, timeout=20, headers=headers)
  except Exception:
    return []
  fmts = _formats(body.decode('utf-8', 'replace'))
  out = [(_LABEL.get(i, i + 'p'), fmts[i]) for i in _PREF_ITAGS if i in fmts]
  if out:
    _CACHE[url] = (time.time(), out)
  return out


def scrape(url, quality=None):
  # Best (or requested-height, e.g. '720p'/'360p') playable googlevideo URL.
  # Unknown/unspecified quality falls back to the best available.
  fmts = list_formats(url)
  if not fmts:
    return None
  if quality:
    for label, u in fmts:
      if label == quality:
        return u
  return fmts[0][1]
