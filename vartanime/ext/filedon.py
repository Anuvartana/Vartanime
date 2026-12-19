# FileDon embed (filedon.co/embed/<id>) → signed R2 file URL.
# The embed page is Laravel/Inertia: its `data-page` JSON carries
# props.url = a presigned cloudflarestorage URL (expiry 3600s in the
# X-Amz-Expires param) — fetch fresh on every scrape, never cache it.
# The /view/<id> page has NO file URL in its props; plugins normalize
# share links to /embed/ before calling scrape() (mirrors yourupload).
import html as _html
import json
import re
from urllib.parse import urlparse

from ..plugins._base import HEADERS, http_get

_HOSTS = {'filedon.co'}
# Final file host: <acct>.r2.cloudflarestorage.com (also allowlisted in _base).
_CDN_SUFFIX = '.r2.cloudflarestorage.com'


def _is_filedon(url):
  host = (urlparse(url).hostname or '').lower()
  return host in _HOSTS


def _embed_url(url):
  # view/<id> | embed/<id> → embed/<id>. Anything else → None.
  parts = urlparse(url).path.strip('/').split('/')
  if len(parts) == 2 and parts[0] in ('embed', 'view') and parts[1]:
    return f'https://filedon.co/embed/{parts[1]}'
  return None


def scrape(url):
  if not _is_filedon(url):
    return None
  embed = _embed_url(url)
  if embed is None:
    return None
  try:
    _, _, _, body = http_get(embed, timeout=20, headers=HEADERS)
  except Exception:
    return None
  m = re.search(r'data-page="([^"]+)"', body.decode('utf-8', 'replace'))
  if not m:
    return None
  try:
    page = json.loads(_html.unescape(m.group(1)))
  except Exception:
    return None
  final = ((page.get('props') or {}).get('url') or '').strip()
  # Host-checked, not substring: only the R2 storage host can be a file URL.
  host = (urlparse(final).hostname or '').lower()
  if not final or not host.endswith(_CDN_SUFFIX):
    return None
  return final
