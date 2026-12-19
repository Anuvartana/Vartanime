# Blogger video embed (blogger.com/video.g?token=...) → direct googlevideo URL.
# The embed page ships the already-resolved stream URL inside its JS config
# (data-p attr), JSON-escaped (\u003d) + HTML-escaped (&quot;) → unescape both.
import html
import re
from urllib.parse import urlparse

from ..plugins._base import HEADERS, http_get

_HOSTS = {'www.blogger.com', 'blogger.com'}


def scrape(url):
  # Returns a playable googlevideo URL for the embed, or None.
  if urlparse(url).hostname not in _HOSTS:
    return None
  headers = {**HEADERS, 'Referer': 'https://otakudesu.la/',
             'Sec-Fetch-Dest': 'iframe', 'Sec-Fetch-Mode': 'navigate',
             'Sec-Fetch-Site': 'cross-site'}
  try:
    _, _, _, body = http_get(url, timeout=20, headers=headers)
  except Exception:
    return None
  page = body.decode('utf-8', 'replace')
  page = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), page)
  page = html.unescape(page)
  urls = re.findall(r'https://[^"\s<>]+googlevideo\.com/videoplayback[^"\s<>]+', page)
  if not urls:
    return None
  # itag=18 = mp4 360p single file (no DASH) — safest for the in-app player.
  return next((u for u in urls if 'itag=18' in u), urls[0])
