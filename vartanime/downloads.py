# Mega / PixelDrain download helpers shared by the HTTP API server.
import os
import shutil
import time as _time
import time

from .ext import megaNZ, pdrain
from .ext.megaNZ import _mega_fid, _mega_key
from .plugins._base import http_download, resolve_url
from .ui import print_error, print_warning, progress

# Server-name prefixes the app can download from.
_COMPATIBLE = {'pdrain', 'pixeldrain', 'mega', 'gdrive', 'desustream', 'blogger', 'yourupload', 'filedon', 'berkasdrive'}


# Cache verdict redirect desustream (url -> (ts, bool)). Map+FIFO eviction,
# TTL pendek — pola _mega_alive di server.py. Kegagalan jaringan TIDAK
# di-cache (unknown -> False, coba lagi kapan-kapan).
_REDIRECT_VERDICT = {}
_REDIRECT_TTL = 600
_REDIRECT_MAX = 256


def _redirect_is_mega(url):
  hit = _REDIRECT_VERDICT.get(url)
  if hit and _time.monotonic() - hit[0] < _REDIRECT_TTL:
    return hit[1]
  try:
    cur = resolve_url(url, timeout=15)
    verdict = 'mega.nz' in cur or 'mega.co.nz' in cur
  except Exception:
    return False
  if len(_REDIRECT_VERDICT) >= _REDIRECT_MAX:
    _REDIRECT_VERDICT.pop(next(iter(_REDIRECT_VERDICT)), None)
  _REDIRECT_VERDICT[url] = (_time.monotonic(), verdict)
  return verdict


def _is_mega_link(url, name=''):
  # Otakudesu links arrive via the desustream resolver (?id=... → 302). That
  # resolver serves BOTH mega.nz and pixeldrain targets, so "desustream" alone
  # can't classify — follow the redirect once and check the real host.
  s = f'{url} {name}'.lower()
  if 'mega' in s:
    return True
  if 'desustream' not in s:
    return False
  return _redirect_is_mega(url)


# Last-resort check (mirror server._play): provider links labeled pdrain/gdrive
# sometimes 302 to Mega — detect the real redirect target before giving up.
def _redirects_to_mega(url):
  return _redirect_is_mega(url)


def _move_file(src, dst):
  # os.replace bila filesystem sama (hindari tulis 2x); lintas drive
  # (temp Mega di %TEMP% vs Downloads bisa beda drive) -> copy + remove src.
  try:
    os.replace(src, dst)
  except OSError:
    shutil.copy2(src, dst)
    os.remove(src)


def _safe_name(title):
  # Filesystem-safe episode filename stem (shared by dest-path + download fns).
  return "".join(c if c.isalnum() or c in " .-_()[]" else "_" for c in title)[:100]


def _compatible_servers(dl_links):
  # Flatten {quality: {server: url}} → [(label, url)] for compatible servers.
  options = []
  for res, servers in dl_links.items():
    for s_name, s_url in servers.items():
      if any(x in s_name.lower() for x in _COMPATIBLE):
        options.append((f'[{res}] {s_name}', s_url))
  return options


def _expand_blogger_options(options):
  # Otakudesu downloads() returns one Blogger embed per mirror; the embed
  # itself carries 720p+360p muxed renditions. Expand each blogger option
  # into one option per available height ([720p] Blogger…, [360p] Blogger…)
  # so the episode modal can offer it; play/download pass the picked height
  # via the label bracket (see server.py). Non-blogger options pass through.
  # Expense: one embed-page fetch per mirror (cached 120s in blogger.py).
  out = []
  for label, url in options:
    low = label.lower()
    if 'blogger' not in low and 'blogger.com/video.g' not in url.lower():
      out.append((label, url))
      continue
    fmts = None
    try:
      from .ext import blogger as _blogger
      fmts = _blogger.list_formats(url)
    except Exception:
      fmts = None
    if not fmts:
      out.append((label, url))  # unprobeable → keep as-is, scrape() still resolves
      continue
    bare = label.split('] ', 1)[-1] if '] ' in label else label
    for hlabel, _direct in fmts:
      out.append((f'[{hlabel}] {bare}', url))
  return out


def _download_mega(server_url, safe, downloads_dir, out=None, agg=None):
  # Download a Mega file. Returns (dest, size, reason). reason None = success.
  try:
    curr = resolve_url(server_url, timeout=15)
  except Exception as e:
    print_error(f"Network Error: {e}")
    return None, 0, f"Network Error: {e}"

  # Extract key + file_id — try server_url first, then redirect URL
  megakey_raw = _mega_key(server_url) or _mega_key(curr)
  _, f_id = _mega_fid(curr)
  if not f_id:
    _, f_id = _mega_fid(server_url)
  if not f_id:
    print_error("Could not extract Mega file ID.")
    return None, 0, "Could not extract Mega file ID."

  # Reconstruct a clean URL — the host isn't used downstream, only the #key fragment matters
  mega_url = f"https://mega.nz/file/{f_id}#{megakey_raw}"

  try:
    err = []
    stream = megaNZ.resolve_mega_file_stream(mega_url, f_id, err=err)
    if stream is None:
      reason = f" ({err[0]})" if err else ""
      return None, 0, f"Gagal resolve stream Mega{reason}"
    path, ready, stop, dl_thread, bytes_counter, file_size = stream
    if agg:
      agg.add_total(safe, file_size)

    # Wait for the full download — `ready` only means streaming (moov header
    # buffered), NOT a finished download. The right signal: the thread ends.
    with progress(f"⬇ Downloading {safe}...", total=file_size, out=out) as up:
      t0 = time.time()
      last = cur = 0
      while dl_thread.is_alive():
        if time.time() - t0 > 600:
          print_warning("Download timed out (>10 min).")
          stop.set()
          return None, 0, "Download timed out (>10 min)."
        time.sleep(0.15)
        cur = bytes_counter[0]
        if agg and cur != last:
          agg.add_done(cur - last)
        last = cur
        up(cur)
      up(bytes_counter[0])
      if agg and cur != last:
        agg.add_done(bytes_counter[0] - last)
    size = bytes_counter[0]
    if size != file_size:
      # the stream broke mid-way — never copy a truncated file as a "success"
      print_error(f"Download incomplete: {size}/{file_size} bytes")
      stop.set()
      if os.path.exists(path):
        os.remove(path)
      return None, 0, "Download incomplete"

    dest = os.path.join(downloads_dir, f"{safe}.mp4")
    _move_file(path, dest)
    return dest, size, None
  except Exception as e:
    print_error(f"Download failed: {e}")
    return None, 0, f"Download failed: {e}"


def _download_pdrain(server_url, safe, downloads_dir, out=None, scraper=pdrain.scrape, agg=None):
  # Download via a direct-URL resolver (PixelDrain or GDrive).
  # Returns (dest, size, reason). reason None = success.
  try:
    with progress("🌀 Bypassing link...", out=out):
      final_url = scraper(server_url)
    if not final_url:
      # Last resort (mirror server._play): link may redirect to Mega.
      if _redirects_to_mega(server_url):
        return _download_mega(server_url, safe, downloads_dir, out=out, agg=agg)
      print_error("Stream not available.")
      return None, 0, "Stream not available."

    dest = os.path.join(downloads_dir, f"{safe}.mp4")
    size = http_download(final_url, dest, f"⬇ Downloading {safe}...", out=out,
                         on_total=(lambda n: agg.add_total(safe, n)) if agg else None,
                         on_bytes=(lambda n: agg.add_done(n)) if agg else None)
    return dest, size, None
  except Exception as e:
    print_error(f"Download failed: {e}")
    return None, 0, f"Download failed: {e}"
