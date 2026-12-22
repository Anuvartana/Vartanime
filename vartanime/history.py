# Watch history storage (SQLite, stdlib only).
# DB location: $VARTANIME_HISTORY_DB overrides (tests/debugging); default
# ~/.vartanime/history.db under HOME (Chaquopy sets HOME=filesDir on Android).
# Also holds discovery_cache (AniList) — see bottom of file. Persisting
# AniList answers across restarts is what structurally kills the cold
# burst that used to eat the 30/min window on every app launch.
import os
import sqlite3
import threading
import time

_SCHEMA = """
CREATE TABLE IF NOT EXISTS series (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  provider    TEXT NOT NULL,
  series_key  TEXT NOT NULL UNIQUE,
  series_url  TEXT NOT NULL,
  anilist_id  TEXT,
  title       TEXT NOT NULL DEFAULT '',
  image       TEXT NOT NULL DEFAULT '',
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS episode_progress (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  series_id     INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  ep_index      INTEGER NOT NULL,
  ep_url        TEXT NOT NULL,
  ep_title      TEXT NOT NULL DEFAULT '',
  position_sec  REAL NOT NULL DEFAULT 0,
  duration_sec  REAL NOT NULL DEFAULT 0,
  status        TEXT NOT NULL DEFAULT 'watching'
                CHECK (status IN ('watching','completed')),
  started_at    INTEGER NOT NULL,
  updated_at    INTEGER NOT NULL,
  UNIQUE (series_id, ep_url)
);
CREATE INDEX IF NOT EXISTS idx_ep_series_updated ON episode_progress(series_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_series_updated ON series(updated_at DESC);
CREATE TABLE IF NOT EXISTS discovery_cache (
  cache_key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  expires_at REAL NOT NULL
);
"""


def db_path():
  return (os.environ.get('VARTANIME_HISTORY_DB')
          or os.path.join(os.path.expanduser('~'), '.vartanime', 'history.db'))


def _conn():
  path = db_path()
  parent = os.path.dirname(path)
  if parent:
    os.makedirs(parent, exist_ok=True)
  conn = sqlite3.connect(path)
  try:
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
  except Exception:
    # Never leak the handle (Windows file lock blocks cleanup/repair);
    # connect() already succeeded, so close before propagating.
    conn.close()
    raise
  return conn


_init_lock = threading.Lock()
_inited_path = [None]

def init_db():
  path = db_path()
  if _inited_path[0] == path:
    return
  with _init_lock:
    if _inited_path[0] == path:
      return
    _inited_path[0] = path
    conn = None
    try:
      conn = _conn()
      conn.executescript(_SCHEMA)
      conn.commit()
    except Exception:
      # Corrupt/unreadable DB: callers (upsert/list/cache) each open
      # their own connection and fail-soft there. Never leak the handle
      # (Windows file lock would block later cleanup/repair), and
      # unmark so the next call retries instead of assuming success.
      _inited_path[0] = None
      raise
    finally:
      if conn is not None:
        conn.close()


def _now():
  # Fractional seconds: two upserts within the same wall-clock second must
  # still order correctly ("newest episode" queries). Columns are declared
  # INTEGER but SQLite affinity stores REAL losslessly when fractional.
  return time.time()


def _status(position_sec, duration_sec):
  if duration_sec > 0 and position_sec >= duration_sec * 0.95:
    return 'completed'
  return 'watching'


def upsert_progress(d):
  # ponytail: input trust boundary (provider allowlist, string truncation)
  # is enforced in server.py where _providers() lives; this layer stores
  # what it is given. Keys are the API contract from the frontend.
  now = _now()
  provider = d.get('provider') or ''
  series_url = d.get('series_url') or ''
  series_key = f"{provider}|{series_url}"
  position_sec = float(d.get('position_sec') or 0)
  duration_sec = float(d.get('duration_sec') or 0)
  status = _status(position_sec, duration_sec)
  init_db()
  conn = _conn()
  try:
    conn.execute(
      "INSERT INTO series (provider, series_key, series_url, anilist_id,"
      " title, image, created_at, updated_at)"
      " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
      " ON CONFLICT(series_key) DO UPDATE SET"
      " anilist_id=COALESCE(excluded.anilist_id, series.anilist_id),"
      " title=excluded.title, image=excluded.image,"
      " updated_at=excluded.updated_at",
      (provider, series_key, series_url, d.get('anilist_id'),
       d.get('title') or '', d.get('image') or '', now, now))
    sid = conn.execute(
      'SELECT id FROM series WHERE series_key=?', (series_key,)).fetchone()[0]
    conn.execute(
      "INSERT INTO episode_progress (series_id, ep_index, ep_url, ep_title,"
      " position_sec, duration_sec, status, started_at, updated_at)"
      " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
      " ON CONFLICT(series_id, ep_url) DO UPDATE SET"
      " ep_index=excluded.ep_index, ep_title=excluded.ep_title,"
      " position_sec=excluded.position_sec,"
      " duration_sec=excluded.duration_sec, status=excluded.status,"
      " updated_at=excluded.updated_at",
      (sid, int(d.get('ep_index') or 0), d.get('ep_url') or '',
       d.get('ep_title') or '', position_sec, duration_sec, status,
       now, now))
    conn.commit()
  finally:
    conn.close()
  return {'status': status, 'series_id': sid}


def _rows(sql, args=()):
  init_db()
  conn = _conn()
  try:
    return [dict(r) for r in conn.execute(sql, args)]
  finally:
    conn.close()


def list_continue(limit=20):
  # One item per series: its newest watching episode, newest first.
  # ponytail: correlated MAX subquery is fine at history scale (hundreds
  # of series, not millions) — no window-function cleverness needed.
  return _rows(
    "SELECT s.id AS series_id, s.provider, s.series_url, s.title, s.image,"
    " e.ep_url, e.ep_title, e.ep_index, e.position_sec, e.duration_sec,"
    " e.updated_at"
    " FROM series s JOIN episode_progress e ON e.series_id = s.id"
    " WHERE e.status = 'watching'"
    " AND e.updated_at = (SELECT MAX(e2.updated_at) FROM episode_progress e2"
    "                     WHERE e2.series_id = s.id AND e2.status = 'watching')"
    " ORDER BY e.updated_at DESC LIMIT ?",
    (int(limit),))


def list_series(limit=20, offset=0):
  # "Last" episode fields come from the series' newest progress row.
  return _rows(
    "SELECT s.id AS series_id, s.title, s.image, s.provider, s.series_url,"
    " s.anilist_id,"
    " (SELECT e.ep_title FROM episode_progress e WHERE e.series_id = s.id"
    "  ORDER BY e.updated_at DESC LIMIT 1) AS last_ep_title,"
    " (SELECT e.position_sec FROM episode_progress e WHERE e.series_id = s.id"
    "  ORDER BY e.updated_at DESC LIMIT 1) AS last_position_sec,"
    " (SELECT MAX(e.updated_at) FROM episode_progress e"
    "  WHERE e.series_id = s.id) AS last_updated_at,"
    " (SELECT COUNT(*) FROM episode_progress e WHERE e.series_id = s.id"
    "  AND e.status = 'watching') AS eps_watching,"
    " (SELECT COUNT(*) FROM episode_progress e WHERE e.series_id = s.id"
    "  AND e.status = 'completed') AS eps_completed"
    " FROM series s ORDER BY s.updated_at DESC LIMIT ? OFFSET ?",
    (int(limit), int(offset)))


def detail(series_id):
  init_db()
  conn = _conn()
  try:
    row = conn.execute('SELECT * FROM series WHERE id=?',
                       (int(series_id),)).fetchone()
    if row is None:
      return None
    eps = [dict(r) for r in conn.execute(
      'SELECT ep_index, ep_url, ep_title, position_sec, duration_sec,'
      ' status, updated_at FROM episode_progress WHERE series_id=?'
      ' ORDER BY ep_index ASC', (int(series_id),))]
    return {'series': dict(row), 'episodes': eps}
  finally:
    conn.close()


def detail_by_key(provider, series_url):
  # Resolve by the stable identity (provider + series_url) — used by the
  # anime page to fetch episode badges without knowing the numeric id.
  init_db()
  conn = _conn()
  try:
    row = conn.execute(
      'SELECT id FROM series WHERE series_key=?',
      (f"{provider}|{series_url}",)).fetchone()
    if row is None:
      return None
    sid = row[0]
  finally:
    conn.close()
  return detail(sid)


def resume(provider, series_url, ep_url, ep_index=None):
  # Exact URL first; ep_index fallback rescues rows whose ep_url moved
  # (provider slug change). Returns {} when never watched.
  init_db()
  conn = _conn()
  try:
    sid_row = conn.execute(
      'SELECT id FROM series WHERE series_key=?',
      (f"{provider}|{series_url}",)).fetchone()
    if sid_row is None:
      return {}
    sid = sid_row[0]
    row = conn.execute(
      'SELECT position_sec, duration_sec, status, ep_index'
      ' FROM episode_progress WHERE series_id=? AND ep_url=?',
      (sid, ep_url)).fetchone()
    if row is None and ep_index is not None:
      row = conn.execute(
        'SELECT position_sec, duration_sec, status, ep_index'
        ' FROM episode_progress WHERE series_id=? AND ep_index=?',
        (sid, int(ep_index))).fetchone()
    if row is None:
      return {}
    return {'position_sec': row[0], 'duration_sec': row[1],
            'status': row[2], 'ep_index': row[3]}
  finally:
    conn.close()


def clear(series_id=None):
  init_db()
  conn = _conn()
  try:
    if series_id is None:
      conn.execute('DELETE FROM series')
    else:
      conn.execute('DELETE FROM series WHERE id=?', (int(series_id),))
    conn.commit()
  finally:
    conn.close()


# -- Discovery cache (AniList) --------------------------------------------
# Persisted @cached answers so a restart doesn't re-burst AniList with
# cold fetches. Keys are built by discovery.py (stable, readable strings
# like 'top:24' / 'lookup:<title>'). Fail-soft everywhere: any DB error
# → treat as miss / skip write. Cache must NEVER break the request path;
# a corrupt/missing DB degrades to in-memory caching only.
def cache_get(key):
  try:
    init_db()
    conn = _conn()
    try:
      row = conn.execute(
        'SELECT value_json FROM discovery_cache'
        ' WHERE cache_key=? AND expires_at>?',
        (key, _now())).fetchone()
      return row[0] if row else None
    finally:
      conn.close()
  except Exception:
    return None


def cache_put(key, value_json, ttl):
  try:
    init_db()
    conn = _conn()
    try:
      conn.execute(
        'INSERT INTO discovery_cache (cache_key, value_json, expires_at)'
        ' VALUES (?, ?, ?)'
        ' ON CONFLICT(cache_key) DO UPDATE SET'
        ' value_json=excluded.value_json, expires_at=excluded.expires_at',
        (key, value_json, _now() + float(ttl)))
      conn.commit()
    finally:
      conn.close()
  except Exception:
    pass
