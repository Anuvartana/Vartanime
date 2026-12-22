import os
import sqlite3
import tempfile
import unittest

from vartanime import history


class HistoryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old = os.environ.get('VARTANIME_HISTORY_DB')
        self.db = os.path.join(self._tmpdir.name, 'history.db')
        os.environ['VARTANIME_HISTORY_DB'] = self.db

    def tearDown(self):
        if self._old is None:
            os.environ.pop('VARTANIME_HISTORY_DB', None)
        else:
            os.environ['VARTANIME_HISTORY_DB'] = self._old
        self._tmpdir.cleanup()

    def test_init_creates_tables(self):
        self.assertEqual(history.db_path(), self.db)
        history.init_db()
        self.assertTrue(os.path.isfile(self.db))
        conn = sqlite3.connect(self.db)
        try:
            names = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
        self.assertIn('series', names)
        self.assertIn('episode_progress', names)
        self.assertIn('discovery_cache', names)

    def test_cache_get_put_roundtrip_and_expiry(self):
        history.cache_put('top:24', '[{"id": 1}]', ttl=3600)
        self.assertEqual(history.cache_get('top:24'), '[{"id": 1}]')
        self.assertIsNone(history.cache_get('top:999'))
        # ttl=0 → already expired on next read
        history.cache_put('top:0', '[]', ttl=0)
        self.assertIsNone(history.cache_get('top:0'))

    def test_cache_fail_soft_on_corrupt_db(self):
        # Corrupt DB file → cache_get must return None, cache_put must
        # not raise (cache can never break the request path).
        history.cache_put('top:24', '[]', ttl=60)  # create a real DB first
        history._inited_path[0] = None
        with open(self.db, 'wb') as f:
            f.write(b'not a sqlite file at all')
        self.assertIsNone(history.cache_get('top:24'))
        history.cache_put('top:24', '[]', ttl=60)  # must not raise
        # Reset init state so tearDown's tmpdir cleanup can unlink the
        # (still-open-by-sqlite) corrupt file on Windows.
        history._inited_path[0] = None

    # -- Task 2: upsert_progress ------------------------------------------

    def _progress(self, **kw):
        d = {
            'provider': 'otakudesu',
            'series_url': 'https://otakudesu.la/anime/x-one-piece/',
            'title': 'X One Piece',
            'image': 'https://img.example/x.jpg',
            'anilist_id': 'anilist-21',
            'ep_url': 'https://otakudesu.la/episode/x-ep-1/',
            'ep_title': 'Episode 1',
            'ep_index': 0,
            'position_sec': 754.0,
            'duration_sec': 1440.0,
        }
        d.update(kw)
        return d

    def _fetchall(self, sql, args=()):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    def test_upsert_first_watching(self):
        r = history.upsert_progress(self._progress())
        self.assertEqual(r['status'], 'watching')
        self.assertIsInstance(r['series_id'], int)
        series = self._fetchall('SELECT * FROM series')
        eps = self._fetchall('SELECT * FROM episode_progress')
        self.assertEqual(len(series), 1)
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]['position_sec'], 754.0)
        self.assertEqual(eps[0]['status'], 'watching')
        self.assertEqual(eps[0]['series_id'], r['series_id'])

    def test_upsert_completed_at_95_percent(self):
        r = history.upsert_progress(
            self._progress(position_sec=1400.0, duration_sec=1440.0))
        self.assertEqual(r['status'], 'completed')
        eps = self._fetchall('SELECT status FROM episode_progress')
        self.assertEqual(eps[0]['status'], 'completed')

    def test_upsert_same_episode_updates_no_duplicate(self):
        history.upsert_progress(self._progress(position_sec=100.0))
        r2 = history.upsert_progress(self._progress(position_sec=200.0))
        eps = self._fetchall('SELECT * FROM episode_progress')
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]['position_sec'], 200.0)
        self.assertEqual(eps[0]['series_id'], r2['series_id'])

    def test_upsert_second_episode_same_series(self):
        a = history.upsert_progress(self._progress())
        b = history.upsert_progress(self._progress(
            ep_url='https://otakudesu.la/episode/x-ep-2/',
            ep_title='Episode 2', ep_index=1, position_sec=10.0))
        self.assertEqual(a['series_id'], b['series_id'])
        self.assertEqual(len(self._fetchall('SELECT * FROM series')), 1)
        self.assertEqual(len(self._fetchall('SELECT * FROM episode_progress')), 2)

    def test_upsert_same_series_new_session_same_series_id(self):
        a = history.upsert_progress(self._progress())
        b = history.upsert_progress(self._progress(
            ep_url='https://otakudesu.la/episode/x-ep-9/',
            ep_title='Episode 9', ep_index=8, position_sec=5.0))
        self.assertEqual(a['series_id'], b['series_id'])
        self.assertEqual(len(self._fetchall('SELECT * FROM series')), 1)

    # -- Task 3: queries ---------------------------------------------------

    def test_list_continue_only_watching_newest_first(self):
        # Series A: episode watching (older)
        ra = history.upsert_progress(self._progress(position_sec=100.0))
        # Series B: episode completed only -> must not appear
        history.upsert_progress(self._progress(
            series_url='https://otakudesu.la/anime/y-done/',
            title='Y Done',
            ep_url='https://otakudesu.la/episode/y-ep-1/',
            position_sec=1440.0, duration_sec=1440.0))
        # Series A again with a newer episode -> newest watching row
        rb = history.upsert_progress(self._progress(
            ep_url='https://otakudesu.la/episode/x-ep-2/',
            ep_title='Episode 2', ep_index=1, position_sec=300.0))

        items = history.list_continue(20)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it['series_id'], ra['series_id'])
        self.assertEqual(it['series_id'], rb['series_id'])
        self.assertEqual(it['title'], 'X One Piece')
        self.assertEqual(it['ep_title'], 'Episode 2')
        self.assertEqual(it['ep_index'], 1)
        self.assertEqual(it['position_sec'], 300.0)
        self.assertEqual(it['duration_sec'], 1440.0)
        self.assertIn('updated_at', it)

    def test_list_series_counts(self):
        history.upsert_progress(self._progress(position_sec=100.0))
        history.upsert_progress(self._progress(
            ep_url='https://otakudesu.la/episode/x-ep-2/',
            ep_title='Episode 2', ep_index=1,
            position_sec=1440.0, duration_sec=1440.0))
        items = history.list_series(20, 0)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it['eps_watching'], 1)
        self.assertEqual(it['eps_completed'], 1)
        self.assertEqual(it['last_ep_title'], 'Episode 2')
        self.assertEqual(it['last_position_sec'], 1440.0)

    def test_detail_episodes_ordered_by_index(self):
        r = history.upsert_progress(self._progress(
            ep_url='https://otakudesu.la/episode/x-ep-2/',
            ep_title='Episode 2', ep_index=1, position_sec=50.0))
        history.upsert_progress(self._progress(position_sec=900.0))
        d = history.detail(r['series_id'])
        self.assertEqual(d['series']['title'], 'X One Piece')
        self.assertEqual([e['ep_index'] for e in d['episodes']], [0, 1])
        self.assertEqual(d['episodes'][0]['status'], 'watching')

    def test_detail_missing_series_returns_none(self):
        self.assertIsNone(history.detail(99999))

    def test_resume_hit_and_miss_and_ep_index_fallback(self):
        history.upsert_progress(self._progress(position_sec=754.0))
        hit = history.resume('otakudesu',
                             'https://otakudesu.la/anime/x-one-piece/',
                             'https://otakudesu.la/episode/x-ep-1/')
        self.assertEqual(hit['position_sec'], 754.0)
        self.assertEqual(hit['status'], 'watching')
        miss = history.resume('otakudesu',
                              'https://otakudesu.la/anime/x-one-piece/',
                              'https://otakudesu.la/episode/never/')
        self.assertEqual(miss, {})
        # URL changed but same ep_index -> fallback rescue (plan risk #2)
        moved = history.resume('otakudesu',
                               'https://otakudesu.la/anime/x-one-piece/',
                               'https://otakudesu.la/episode/x-ep-1-moved/',
                               ep_index=0)
        self.assertEqual(moved['position_sec'], 754.0)

    def test_clear_series_and_all(self):
        ra = history.upsert_progress(self._progress())
        history.upsert_progress(self._progress(
            series_url='https://otakudesu.la/anime/y-other/',
            title='Y Other',
            ep_url='https://otakudesu.la/episode/y-ep-1/',
            ep_title='Episode 1'))
        history.clear(ra['series_id'])
        self.assertEqual(len(self._fetchall('SELECT * FROM series')), 1)
        self.assertEqual(len(self._fetchall('SELECT * FROM episode_progress')), 1)
        history.clear()
        self.assertEqual(self._fetchall('SELECT * FROM series'), [])
        self.assertEqual(self._fetchall('SELECT * FROM episode_progress'), [])

    def test_init_db_idempotent(self):
        history.init_db()
        history.init_db()  # kedua kali harus no-op, tidak error, tabel tetap ada
        rows = history.list_continue(5)
        self.assertEqual(rows, [])

    def test_detail_by_key_resolves_provider_and_url(self):
        history.upsert_progress(self._progress(position_sec=100.0))
        d = history.detail_by_key('otakudesu',
                                  'https://otakudesu.la/anime/x-one-piece/')
        self.assertEqual(d['series']['title'], 'X One Piece')
        self.assertEqual(len(d['episodes']), 1)
        miss = history.detail_by_key('otakudesu', 'https://otakudesu.la/anime/nope/')
        self.assertIsNone(miss)
        wrong_provider = history.detail_by_key(
            'animasu', 'https://otakudesu.la/anime/x-one-piece/')
        self.assertIsNone(wrong_provider)


if __name__ == '__main__':
    unittest.main()
