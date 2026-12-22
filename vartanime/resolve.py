# Map AniList title → detail URL per provider. Search each provider once per
# title, cache results to disk to avoid re-hits. Multi-provider: every matching
# provider is stored → gap-filling (per-episode/source fallback).
import concurrent.futures
import json
import os
import re
import threading
import time

_MAP_FILE = os.path.join(os.path.expanduser("~"), ".vartanime", "map.json")
# Bump tiap scorer/ladder di file ini berubah → entry cache lama (yang bisa
# ngarah ke season/entry salah) otomatis diabaikan tanpa migrasi manual.
_MAP_VER = 'v7|'
_map = {}
try:
  with open(_MAP_FILE) as f:
    # Buang entry versi lama (scorer sebelumnya bisa ngarah ke season atau
    # provider yang salah). Regenerate sendiri saat judul dibuka lagi.
    _map = {k: v for k, v in json.load(f).items() if k.startswith(_MAP_VER)}
except (FileNotFoundError, json.JSONDecodeError):
  pass


_map_lock = threading.Lock()
_save_dirty = [False]
_last_save = [0.0]
_SAVE_MIN_INTERVAL = 5  # detik: flush sinkron maks 1x/5s lewat flag waktu

def _request_save():
  # ponytail: tandai kotor saja; flush di _save_soon oleh pemanggil berikutnya
  # (deterministic, tanpa timer/thread). Judul berikutnya dalam jendela sama
  # tidak menulis file — entry-nya ikut ke-flush bareng save berikutnya,
  # atau oleh _save_soon eksplisit bila app idle cukup lama.
  _save_dirty[0] = True

def _save_soon():
  now = time.monotonic()
  if _save_dirty[0] and now - _last_save[0] >= _SAVE_MIN_INTERVAL:
    _save()
    _last_save[0] = now
    _save_dirty[0] = False

def _save():
  # Dump di bawah _map_lock ke .tmp unik per-thread lalu os.replace — dua
  # thread tidak lagi balapan di file .tmp yang sama.
  tmp = _MAP_FILE + f".tmp{threading.get_ident()}"
  os.makedirs(os.path.dirname(tmp), exist_ok=True)
  with _map_lock:
    data = json.dumps(_map)
  with open(tmp, "w") as f:
    f.write(data)
  os.replace(tmp, _MAP_FILE)


def _norm(s):
  # buang suffix umum provider (Subtitle Indonesia/Batch/TV/OVA...) + non-alnum
  s = s.lower()
  s = re.sub(r'\b(\d+)(?:st|nd|rd|th)\b', r'\1', s)  # "2nd Season" == "Season 2"
  s = re.sub(r'\bs(\d+)\b', r'season \1', s)         # "S3" == "Season 3"
  # Rentang episode "(Episode 1-170)" bukan pembeda judul → buang, biar
  # entry series utuh nggak kalah dari entry part lanjutan (Bleach TYBW
  # "Kashin-tan" dulu menang 0.80 vs entry dasar 0.73).
  s = re.sub(r'\(\s*(?:episode|eps?)\b[^)]*\)', ' ', s)
  s = re.sub(r'\b(subtitle indonesia|batch|bd|tv|movie|ova|ona)\b', ' ', s)
  s = re.sub(r'[^a-z0-9]+', ' ', s)
  return ' '.join(s.split())


def _bracket_alias(s):
  # Animasu-style "[ English Title ]" suffix carries the alias the AniList
  # query uses: "Ore dake Level Up na Ken [ Solo Leveling ]" must score
  # against "Solo Leveling", not the romaji head. Return the bracket text
  # (normalized like _norm's tail) or '' when there's no [ ... ] group.
  m = re.search(r'\[([^\]]+)\]', s or '')
  if not m:
    return ''
  return _norm(m.group(1))


def _seasons(s):
  # Nomor season/part/cour dari judul mentah ("2nd Season", "Season 2",
  # "S2", "Part 2"). Dipakai buat nolak match antar-season di _score.
  s = s.lower()
  nums = set()
  nums |= {int(n) for n in re.findall(r'\bseason\s*(\d+)', s)}
  nums |= {int(n) for n in re.findall(r'\bs(\d+)\b', s)}
  nums |= {int(n) for n in re.findall(r'\b(\d+)(?:st|nd|rd|th)\s+season', s)}
  nums |= {int(n) for n in re.findall(r'\b(?:part|cour)\s*(\d+)', s)}
  return nums


def _variants(title):
  # Otakudesu (WP search) butuh SEMUA kata cocok → "Black Clover 2nd Season"
  # balikin 0 hasil padahal "Season 2" ada. Ladder: judul asli → "Season N"
  # → judul tanpa season. Provider lain tetap dapat query asli dulu.
  out = [title]
  alt = re.sub(r'\b(\d+)(?:st|nd|rd|th)\s+season\b', r'Season \1', title, flags=re.I)
  if alt not in out:
    out.append(alt)
  base = ' '.join(_SEASON_RE.sub(' ', title).split())
  if base and base not in out:
    out.append(base)
  return out


_SEASON_RE = re.compile(r'\b(?:\d+(?:st|nd|rd|th)\s+season|season\s*\d+|s\d+|part\s*\d+|cour\s*\d+)\b', re.I)


def _score(a, b, b_url=''):
  raw_a, raw_b = a, b
  # Kandidat punya alias Inggris dalam [ ... ] ("Ore dake Level Up na Ken
  # [ Solo Leveling ]") → skor juga lawan alias itu, ambil yang terbaik.
  # Tanpa ini F1 ketekan token romaji dan spin-off berbahasa Inggris
  # (Solo Leveling: ReAwakening) yang menang padahal isinya movie.
  b_alias = _bracket_alias(b)
  a_n, b_n = _norm(a), _norm(b)
  if b_alias and b_alias != b_n:
    # best-of: full title vs alias-only, both through the same F1 below.
    full = _score_f1(a_n, b_n, raw_a, raw_b)
    alias = _score_f1(a_n, b_alias, raw_a, b_alias)
    best = max(full, alias)
  else:
    best = _score_f1(a_n, b_n, raw_a, raw_b)
  # Skor dari slug URL: "solo-leveling" == query persis (1.00) walau judul
  # halamannya romaji. Slug itu identitas kanonis situs, bukan dekorasi —
  # tapi cuma dipakai sebagai tie-breaker/penyelamat, bukan penentu utama,
  # karena banyak slug berakhiran -subtitle-indo/-movie yang _norm buang
  # persis sama seperti judul.
  if b_url:
    slug = b_url.rstrip('/').split('/')[-1].replace('-', ' ')
    slug_n = _norm(slug)
    if slug_n and slug_n != b_n:
      s_slug = _score_f1(a_n, slug_n, raw_a, slug)
      best = max(best, s_slug)
  return _penalize_spin_off(a_n, b, b_url, best)


def _penalize_spin_off(a_n, b, b_url, score):
  # Tie-breaker buat kandidat spin-off yang skor F1-nya seri sama base
  # series: "One Piece: Heroines" / "One Piece Movie 1" / "... Recap" sama-
  # sama 0.80-1.00 lawan query telanjang karena _norm buang movie/recap
  # cuma sebagian. Hukum: kalau query TIDAK menyebut kata spin-off tapi
  # kandidat (judul/slug) menyebutnya, skor dikali 0.6 — cukup buat jatuh
  # di bawah base series (yang bersih 1.00/0.80) tapi tetap di atas ambang
  # supaya tetap muncul di daftar kandidat manual.
  # ponytail: daftar kata pendek by design — spin-off yang beneran dicari
  # user lewat query eksplisit ("One Piece Movie Red") tidak kena karena
  # a_n ikut mengandung kata itu.
  spin = ('recap', 'movie', 'live action', 'special', 'ova', 'ona',
          'heroines', 'fan letter', 'remastered', 'batch')
  ship = ' '.join([b or '', (b_url or '').replace('-', ' ')]).lower()
  a_low = a_n.lower()
  if not any(w in ship for w in spin):
    return score
  if any(w in a_low for w in spin):
    return score
  # Query telanjang ("One Piece") × kandidat spin-off → turunkan.
  return score * 0.6


def _score_f1(a, b, raw_a, raw_b):
  if not a or not b:
    return 0.0
  # Season mismatch → 0. "X Season 2" vs "X Season 3" beda konten walau
  # token-nya hampir sama; part/cour ikut dihitung supaya "Final Season
  # Part 2" nggak nyasar ke "Final Season".
  sa_n, sb_n = _seasons(raw_a), _seasons(raw_b)
  if sa_n and sb_n and not (sa_n & sb_n):
    return 0.0
  if a == b:
    return 1.0
  sa, sb = set(a.split()), set(b.split())
  inter = sa & sb
  if not inter:
    return 0.0
  # F1 dari recall (token query kecover?) + precision (kandidat minim
  # embel-embel?). Jaccard + bonus lama meloloskan "Bleach" vs sekuel
  # "Bleach: Sennen Kessen-hen ..." (0.47 >= threshold) → judul salah
  # ke-resolve otomatis. F1 menekan itu (<0.45) → resolve kosong → GUI
  # nawarin kandidat manual. ponytail: alias English→romaji
  # (Thousand-Year Blood War → Sennen Kessen-hen) belum ditangani —
  # kecuali yang eksplisit di judul kandidatnya ([ Solo Leveling ]).
  recall = len(inter) / len(sa)
  precision = len(inter) / len(sb)
  return 2 * recall * precision / (recall + precision)


def _ladder(plugin, title, min_score):
  # Coba query ladder sampai ada hit yang lolos min_score. Kalau nggak ada,
  # balikin hasil query pertama yang ada isinya (buat daftar kandidat).
  fallback = []
  for q in _variants(title):
    hits = plugin.search_anime(q) or []
    if not hits:
      continue
    # Skor best dihitung sekali (dulu: max() + cek threshold masing-masing
    # manggil _score — _score itu regex-heavy, 2x kerja per hits).
    best, best_score = None, -1.0
    for h in hits:
      s = _score(title, h.get('title', ''), h.get('url', ''))
      if s > best_score:
        best, best_score = h, s
    if best_score >= min_score:
      return hits, best
    fallback = fallback or hits
  return fallback, None


def _search_all(plugin_list, title, min_score=0.45):
  """Search all providers in parallel, return {name: (hits, best)}."""
  with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(plugin_list), 8)) as ex:
    futures = {ex.submit(_ladder, p, title, min_score): name for name, p in plugin_list}
    results = {}
    for f in concurrent.futures.as_completed(futures):
      results[futures[f]] = f.result()
  return results


def resolve(plugin_list, title, min_score=0.45):
  # plugin_list: [(name, plugin), ...] fallback order. Return {provider: url}
  # for every match; empty when nothing matches.
  # ponytail: prefix versi di key cache → hasil lama (dari scorer/ladder yang
  # lebih lemah) diabaikan, nggak perlu migrasi map.json.
  # Empty results are NOT cached: a miss caused by a transient provider
  # outage (or a scorer miss before a fix lands) would otherwise stick
  # forever — the title keeps resolving to {} until _MAP_VER is bumped.
  key = _MAP_VER + title
  if key in _map:
    return _map[key]
  results = _search_all(plugin_list, title, min_score)
  out = {}
  for name, _ in plugin_list:
    best = (results.get(name) or ([], None))[1]
    if best:
      out[name] = best['url']
  if out:
    with _map_lock:
      _map[key] = out
    _request_save()
    _save_soon()
  return out


def candidates(plugin_list, title, min_score=0.15, limit=6, rel=0.55):
  # All provider search results → UI manual pick list (saat resolve kosong atau
  # sumbernya nggak aktif). Tanpa filter ini daftarnya isi judul acak dari
  # hasil search mentah ("pilihannya ngaco"). Aturan: skor tiap hit, buang yang
  # di bawah min_score ATAU jauh di bawah hit teratas (< rel × top) — ambang
  # relatif bikin "Sousou no Frieren" tetap muncul buat query bahasa Inggris
  # walau skornya rendah, tapi "Futari Solo Camp" nggak ikut buat "Solo
  # Leveling". Lalu dedupe URL, urut paling mirip, batasi `limit`.
  # ponytail: alias English→romaji belum dinormalisasi (lihat _score).
  results = _search_all(plugin_list, title)
  qnums = set(re.findall(r'\d+', title))  # "Kaiju No. 8", "86", "Dr. Stone 3"
  scored, seen = [], set()
  for name, _ in plugin_list:
    hits = (results.get(name) or ([], None))[0]
    for h in hits:
      url = h.get('url') or ''
      if not url or url in seen:
        continue
      hit_title = h.get('title', '')
      # Angka di judul itu pembeda keras: "Kaiju No. 8" jangan nawarin
      # "Kaijuu no Kodomo" cuma karena token 'kaijuu'/'no' kebetulan sama.
      if qnums and not (qnums & set(re.findall(r'\d+', hit_title))):
        continue
      s = _score(title, hit_title, url)
      if s < min_score:
        continue
      seen.add(url)
      scored.append((s, name, hit_title, url))
  if not scored:
    return []
  scored.sort(key=lambda x: x[0], reverse=True)  # stabil: skor sama → urutan provider
  cut = max(min_score, scored[0][0] * rel)
  return [(name, t, u) for s, name, t, u in scored if s >= cut][:limit]
