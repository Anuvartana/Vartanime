# Watch history storage (SQLite, stdlib only).
# DB location: $VARTANIME_HISTORY_DB overrides (tests/debugging); default
# ~/.vartanime/history.db under HOME (Chaquopy sets HOME=filesDir on Android).
import os
import sqlite3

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
