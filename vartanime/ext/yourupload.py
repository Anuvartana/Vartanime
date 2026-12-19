# YourUpload embed (yourupload.com/embed/<id>) → direct vidcache MP4.
# The embed page ships the playable file URL in a <source> tag
# (vidcache.net …/video.mp4). The /watch page's Download button bounces
# through reCAPTCHA, so the embed source is the only scriptable path.
# Any www.yourupload.com URL works here (watch links are normalized to the
# embed path before calling scrape()).
import re
from urllib.parse import urlparse

from ..plugins._base import HEADERS, http_get

_HOSTS = {'yourupload.com', 'www.yourupload.com'}
_MP4_RE = re.compile(r'https://[^\s"\'<>]+\.mp4[^\s"\'<>]*')


def _is_yourupload(url):
  host = (urlparse(url).hostname or '').lower()
  return host in _HOSTS


def _embed_url(url):
  # watch/<id> → embed/<id>; embed/<id> stays. Anything else → None.
  path = urlparse(url).path.strip('/')
  parts = path.split('/')
  if len(parts) == 2 and parts[0] in ('embed', 'watch') and parts[1]:
    return f'https://www.yourupload.com/embed/{parts[1]}'
  return None


def scrape(url):
  if not _is_yourupload(url):
    return None
  embed = _embed_url(url)
  if embed is None:
    return None
  try:
    _, _, _, body = http_get(embed, timeout=20, headers=HEADERS)
  except Exception:
    return None
  m = _MP4_RE.search(body.decode('utf-8', 'replace'))
  return m.group(0) if m else None
