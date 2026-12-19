# Watch history storage (SQLite, stdlib only).
# DB location: $VARTANIME_HISTORY_DB overrides (tests/debugging); default
# ~/.vartanime/history.db under HOME (Chaquopy sets HOME=filesDir on Android).
import os
import sqlite3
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
  conn.row_factory = sqlite3.Row
  conn.execute('PRAGMA journal_mode=WAL')
  conn.execute('PRAGMA foreign_keys=ON')
  return conn


def init_db():
  conn = _conn()
  try:
    conn.executescript(_SCHEMA)
    conn.commit()
  finally:
    conn.close()


def _now():
  return int(time.time())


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
