import time as _time
import unittest
import urllib.error

from vartanime import discovery


class DiscoveryItemsTest(unittest.TestCase):
    def _a(self, **kw):
        d = {
            'id': 21,
            'isAdult': False,
            'title': {'romaji': 'One Piece'},
            'coverImage': {'large': '', 'extraLarge': ''},
            'description': '',
            'genres': ['Shounen'],
            'averageScore': 87,
            'startDate': {'year': 1999},
        }
        d.update(kw)
        return d

    def test_nsfw_filtered_and_order_preserved(self):
        items = discovery._items([
            self._a(id=1),
            self._a(id=2, isAdult=True, title={'romaji': 'Adult X'}),
            self._a(id=3, title={'romaji': 'Bleach'}),
        ], take=24)
        self.assertEqual([it['id'] for it in items],
                         ['anilist-1', 'anilist-3'])

    def test_missing_isadult_field_passes_through(self):
        a = self._a()
        a.pop('isAdult')
        self.assertEqual(len(discovery._items([a])), 1)

    def test_adult_filter_does_not_fill_from_filtered(self):
        items = discovery._items([self._a(isAdult=True)], take=24)
        self.assertEqual(items, [])

    def test_hentai_genre_hidden_outright(self):
        items = discovery._items([self._a(genres=['Hentai'])], take=24)
        self.assertEqual(items, [])

    def test_adult_sexual_tag_high_rank_hidden_outright(self):
        items = discovery._items([self._a(tags=[
            {'name': 'Defloration', 'category': 'Sexual Content',
             'isAdult': True, 'rank': 91},
        ])], take=24)
        self.assertEqual(items, [])

    def test_adult_sexual_tag_mid_rank_kept_but_blurred(self):
        # Ecchi TV stray tags (Dark Summoner Hypersexuality 77, Prison
        # School Femdom 85) must not vanish — kept, cover blurred.
        items = discovery._items([self._a(tags=[
            {'name': 'Hypersexuality', 'category': 'Sexual Content',
             'isAdult': True, 'rank': 77},
        ])], take=24)
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['blur_cover'])

    def test_adult_sexual_tag_low_rank_ignored(self):
        # Below the blur gate a stray tag (Tentacles 20) does nothing.
        items = discovery._items([self._a(tags=[
            {'name': 'Tentacles', 'category': 'Sexual Content',
             'isAdult': True, 'rank': 20},
        ])], take=24)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['blur_cover'])

    def test_plot_sexual_tag_high_rank_not_blurred(self):
        # Prostitution (Kusuriya S3, rank 80) is a plot tag, not visual —
        # high rank must not blur a normal cover.
        items = discovery._items([self._a(tags=[
            {'name': 'Prostitution', 'category': 'Sexual Content',
             'isAdult': True, 'rank': 80},
        ])], take=24)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['blur_cover'])

    def test_ecchi_genre_kept_but_blurred(self):
        items = discovery._items(
            [self._a(genres=['Action', 'Ecchi'])], take=24)
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['blur_cover'])

    def test_nudity_tag_high_rank_blurred(self):
        items = discovery._items([self._a(tags=[
            {'name': 'Nudity', 'category': 'Cast-Traits', 'isAdult': False,
             'rank': 95},
        ])], take=24)
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['blur_cover'])

    def test_nudity_tag_low_rank_not_blurred(self):
        # Bare tag presence used to blur normal covers (Vinland Saga
        # rank 26, AoT 20) — below the rank gate it must not.
        items = discovery._items([self._a(tags=[
            {'name': 'Nudity', 'category': 'Cast-Traits', 'isAdult': False,
             'rank': 26},
        ])], take=24)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['blur_cover'])

    def test_clean_item_not_blurred(self):
        items = discovery._items([self._a()], take=24)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]['blur_cover'])


class DiscoveryApplyFlagsTest(unittest.TestCase):
    def _item(self, **kw):
        d = {'title': 'One Piece',
             'url': 'https://otakudesu.la/series/one-piece/',
             'image': 'https://img.example/x.jpg'}
        d.update(kw)
        return d

    def test_hide_dropped_blur_tagged_clean_kept(self):
        table = {
            'Adult X': {'hide': True, 'blur': False},
            'Ecchi Y': {'hide': False, 'blur': True},
            'One Piece': {'hide': False, 'blur': False},
        }
        orig = discovery.lookup_flags
        discovery.lookup_flags = \
            lambda t: table.get(t)
        try:
            out = discovery.apply_nsfw_flags([
                self._item(title='Adult X'),
                self._item(title='Ecchi Y'),
                self._item(title='One Piece'),
            ])
        finally:
            discovery.lookup_flags = orig
        self.assertEqual([i['title'] for i in out],
                         ['Ecchi Y', 'One Piece'])
        self.assertTrue(out[0]['blur_cover'])
        self.assertNotIn('blur_cover', out[1])

    def test_lookup_miss_fail_open(self):
        orig = discovery.lookup_flags
        discovery.lookup_flags = lambda t: None
        try:
            out = discovery.apply_nsfw_flags([self._item()])
        finally:
            discovery.lookup_flags = orig
        self.assertEqual(len(out), 1)
        self.assertNotIn('blur_cover', out[0])

    def test_apply_nsfw_flags_parallel_cold_lookup(self):
        # 8 lookup @0.3s: serial = 2.4s, paralel 4 worker ≈ 0.6s. Urutan
        # hasil WAJIB sama dengan input (plan: merge serial setelah map).
        import time as _t
        orig = discovery.lookup_flags
        def slow(title):
            _t.sleep(0.3)
            return {'hide': title == 'Judul 3', 'blur': title == 'Judul 5'}
        discovery.lookup_flags = slow
        try:
            items = [self._item(title=f'Judul {i}') for i in range(8)]
            t0 = _t.monotonic()
            out = discovery.apply_nsfw_flags(items)
            elapsed = _t.monotonic() - t0
        finally:
            discovery.lookup_flags = orig
        self.assertLess(elapsed, 1.5)  # FAIL sebelum fix (serial ~2.4s)
        self.assertEqual([i['title'] for i in out],
                         [f'Judul {i}' for i in range(8) if i != 3])
        blurred = [i for i in out if i.get('blur_cover')]
        self.assertEqual([i['title'] for i in blurred], ['Judul 5'])


class DiscoveryRateLimitTest(unittest.TestCase):
    def setUp(self):
        # Isolate the persist layer too: real-DB hits would make these
        # tests order-dependent (a title once persisted never re-asks).
        import os, tempfile
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get('VARTANIME_HISTORY_DB')
        os.environ['VARTANIME_HISTORY_DB'] = os.path.join(
            self._tmpdir.name, 'history.db')
        from vartanime import history as _hist
        _hist._inited_path[0] = None
        from vartanime.plugins._base import _CACHE, _CACHE_AT
        _CACHE.clear(); _CACHE_AT.clear()
        self.calls = []
        self.sleeps = []
        self._orig_post = discovery.http_post_json_with_headers
        self._orig_sleep = _time.sleep
        self._orig_cooldown = getattr(discovery, '_cooldown_until', 0.0)
        self._orig_remaining = getattr(discovery, '_rl_remaining', None)
        self._orig_reset = getattr(discovery, '_rl_reset_at', 0.0)
        discovery._cooldown_until = 0.0
        discovery._rl_remaining = None
        discovery._rl_reset_at = 0.0
        discovery._LOOKUP_MISS.clear()
        _time.sleep = self.sleeps.append

    def tearDown(self):
        import os
        discovery.http_post_json_with_headers = self._orig_post
        _time.sleep = self._orig_sleep
        discovery._cooldown_until = self._orig_cooldown
        discovery._rl_remaining = self._orig_remaining
        discovery._rl_reset_at = self._orig_reset
        discovery._LOOKUP_MISS.clear()
        if self._old_db is None:
            os.environ.pop('VARTANIME_HISTORY_DB', None)
        else:
            os.environ['VARTANIME_HISTORY_DB'] = self._old_db
        from vartanime import history as _hist
        _hist._inited_path[0] = None
        from vartanime.plugins._base import _CACHE, _CACHE_AT
        _CACHE.clear(); _CACHE_AT.clear()
        self._tmpdir.cleanup()

    def _headers(self, remaining='29', reset='9999999999', limit='30'):
        import email.message
        h = email.message.Message()
        if remaining is not None:
            h['X-RateLimit-Remaining'] = remaining
        if reset is not None:
            h['X-RateLimit-Reset'] = reset
        if limit is not None:
            h['X-RateLimit-Limit'] = limit
        return h

    def _429(self, retry_after='2'):
        return urllib.error.HTTPError(
            discovery.BASE + '/', 429, 'Too Many Requests',
            {'Retry-After': retry_after}, None)

    def test_get_retries_once_after_retry_after_then_succeeds(self):
        def fake(url, payload, timeout=15):
            self.calls.append(1)
            if len(self.calls) == 1:
                raise self._429()
            return {'data': {'Page': {'media': []}}}, self._headers()
        discovery.http_post_json_with_headers = fake
        self.assertEqual(discovery._get({'perPage': 1}, 1), [])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.sleeps, [2])

    def test_get_second_429_raises_and_sets_cooldown(self):
        def fake(url, payload, timeout=15):
            self.calls.append(1)
            raise self._429()
        discovery.http_post_json_with_headers = fake
        with self.assertRaises(urllib.error.HTTPError):
            discovery._get({'perPage': 1}, 1)
        self.assertEqual(len(self.calls), 2)
        self.assertGreater(discovery._cooldown_until, _time.monotonic())

    def test_lookup_miss_cached_briefly(self):
        # lookup_flags miss/error → None; @cached does not store None, so a
        # miss must be negative-cached separately or every rail reload
        # re-asks AniList for the same dead title.
        def fake(url, payload, timeout=15):
            self.calls.append(1)
            return {'data': {'Page': {'media': []}}}, self._headers()
        discovery.http_post_json_with_headers = fake
        discovery._LOOKUP_MISS.clear()
        discovery.lookup_flags('Judul Tidak Ada XYZ')
        discovery.lookup_flags('Judul Tidak Ada XYZ')
        self.assertEqual(len(self.calls), 1)  # FAIL sebelum fix

    def test_acquire_blocks_when_remaining_zero_and_reset_future(self):
        # Header snapshot says window exhausted until far future → no
        # network call may fire (proactive throttle, fix #1).
        discovery._rl_remaining = 0
        discovery._rl_reset_at = _time.monotonic() + 9999
        def fake(url, payload, timeout=15):
            self.calls.append(1)
            return {'data': {'Page': {'media': []}}}, self._headers()
        discovery.http_post_json_with_headers = fake
        self.assertFalse(discovery._acquire())
        self.assertEqual(self.calls, [])
        # _post surfaces it as the usual 429 without touching network.
        with self.assertRaises(urllib.error.HTTPError) as cm:
            discovery._post(discovery._QUERY, {})
        self.assertEqual(cm.exception.code, 429)
        self.assertEqual(self.calls, [])

    def test_note_headers_seeds_snapshot(self):
        import email.message
        h = email.message.Message()
        h['X-RateLimit-Remaining'] = '7'
        h['X-RateLimit-Limit'] = '30'
        h['X-RateLimit-Reset'] = str(int(_time.time()) + 42)
        discovery._note_headers(h)
        self.assertEqual(discovery._rl_remaining, 7)
        self.assertEqual(discovery._rl_limit, 30)
        self.assertGreater(discovery._rl_reset_at, _time.monotonic())

    def test_apply_flags_budget_caps_fresh_lookups(self):
        # Rail of 24 fresh titles: only _LOOKUP_BUDGET AniList asks may
        # fire; the rest fail open unflagged (fix #1 budget).
        def fake(url, payload, timeout=15):
            self.calls.append(payload)
            return {'data': {'Page': {'media': []}}}, self._headers()
        discovery.http_post_json_with_headers = fake
        discovery._LOOKUP_MISS.clear()
        items = [{'title': f'Judul Fresh {i}'} for i in range(24)]
        out = discovery.apply_nsfw_flags(items)
        self.assertEqual(len(self.calls), discovery._LOOKUP_BUDGET)
        self.assertEqual(len(out), 24)  # fail-open: everything passes

    def test_lookup_429_does_not_poison_miss_cache(self):
        # A throttled lookup never asked AniList → title must be retried
        # next reload, not miss-cached for an hour.
        def fake(url, payload, timeout=15):
            self.calls.append(1)
            raise self._429()
        discovery.http_post_json_with_headers = fake
        discovery._LOOKUP_MISS.clear()
        discovery.lookup_flags('Judul Kena Throttle')
        self.assertNotIn('Judul Kena Throttle', discovery._LOOKUP_MISS)


class DiscoveryPersistTest(unittest.TestCase):
    # Persist layer: restart (RAM cache cleared) must not re-ask AniList.
    def setUp(self):
        import os, tempfile
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get('VARTANIME_HISTORY_DB')
        os.environ['VARTANIME_HISTORY_DB'] = os.path.join(
            self._tmpdir.name, 'history.db')
        from vartanime import history
        from vartanime.plugins._base import _CACHE, _CACHE_AT
        history._inited_path[0] = None
        _CACHE.clear(); _CACHE_AT.clear()
        discovery._LOOKUP_MISS.clear()
        discovery._rl_remaining = None
        discovery._rl_reset_at = 0.0
        discovery._cooldown_until = 0.0
        self.calls = []
        self._orig_post = discovery.http_post_json_with_headers
        def fake(url, payload, timeout=15):
            self.calls.append(payload)
            return ({'data': {'Page': {'media': [
                {'id': 21, 'isAdult': False,
                 'title': {'romaji': 'One Piece', 'english': 'One Piece'},
                 'coverImage': {'large': 'x', 'extraLarge': 'y'},
                 'description': '', 'genres': ['Shounen'],
                 'tags': [], 'averageScore': 87,
                 'startDate': {'year': 1999}}]}}},
                self._h())
        discovery.http_post_json_with_headers = fake

    def _h(self):
        import email.message
        h = email.message.Message()
        h['X-RateLimit-Remaining'] = '29'
        h['X-RateLimit-Reset'] = '9999999999'
        h['X-RateLimit-Limit'] = '30'
        return h

    def tearDown(self):
        import os
        discovery.http_post_json_with_headers = self._orig_post
        if self._old_db is None:
            os.environ.pop('VARTANIME_HISTORY_DB', None)
        else:
            os.environ['VARTANIME_HISTORY_DB'] = self._old_db
        from vartanime import history
        history._inited_path[0] = None
        self._tmpdir.cleanup()

    def _simulate_restart(self):
        from vartanime.plugins._base import _CACHE, _CACHE_AT
        _CACHE.clear(); _CACHE_AT.clear()
        discovery._LOOKUP_MISS.clear()
        discovery._rl_remaining = None
        discovery._rl_reset_at = 0.0
        discovery._cooldown_until = 0.0

    def test_top_survives_restart_zero_new_asks(self):
        a = discovery.top(3)
        self.assertEqual(len(a), 1)
        n1 = len(self.calls)
        self._simulate_restart()
        b = discovery.top(3)
        self.assertEqual(a, b)
        self.assertEqual(len(self.calls), n1)  # FAIL sebelum persist

    def test_lookup_hit_and_miss_survive_restart(self):
        hit = discovery.lookup_flags('One Piece')
        self.assertIsNotNone(hit)
        miss = discovery.lookup_flags('Judul Gaib XYZ')
        self.assertIsNone(miss)
        n1 = len(self.calls)
        self._simulate_restart()
        self.assertEqual(discovery.lookup_flags('One Piece'), hit)
        self.assertIsNone(discovery.lookup_flags('Judul Gaib XYZ'))
        self.assertEqual(len(self.calls), n1)  # nol ask baru setelah restart


class SeasonalSharedPoolTest(unittest.TestCase):
    def test_seasonal_reads_shared_ongoing_pool(self):
        # seasonal() must not fire its own AniList query when the
        # ongoing() pool (hero) is already fetched (fix #3).
        import os, tempfile
        tmpdir = tempfile.TemporaryDirectory()
        old_db = os.environ.get('VARTANIME_HISTORY_DB')
        os.environ['VARTANIME_HISTORY_DB'] = os.path.join(
            tmpdir.name, 'history.db')
        from vartanime import history as _hist
        _hist._inited_path[0] = None
        calls = []
        orig_get = discovery._get
        pool = [{'id': f'anilist-{i}'} for i in range(50)]
        def fake_get(variables, take=24):
            calls.append((variables, take))
            return pool[:take] if take <= 50 else pool
        discovery._get = fake_get
        try:
            from vartanime.plugins._base import _CACHE, _CACHE_AT
            _CACHE.clear(); _CACHE_AT.clear()
            out = discovery.seasonal(24)
            self.assertEqual(out, pool[:24])
            # exactly one upstream ask total (ongoing), seasonal reuses it
            self.assertEqual(len(calls), 1)
            self.assertIn('status', calls[0][0])  # ongoing RELEASING query
        finally:
            discovery._get = orig_get
            if old_db is None:
                os.environ.pop('VARTANIME_HISTORY_DB', None)
            else:
                os.environ['VARTANIME_HISTORY_DB'] = old_db
            _hist._inited_path[0] = None
            from vartanime.plugins._base import _CACHE, _CACHE_AT
            _CACHE.clear(); _CACHE_AT.clear()
            tmpdir.cleanup()


class CachedSingleFlightTest(unittest.TestCase):
    def test_cached_concurrent_cold_calls_fetch_once(self):
        # Two threads racing a cold key: single-flight must collapse to
        # one upstream fetch (fix #2).
        import threading
        from vartanime.plugins._base import cached, _CACHE, _CACHE_AT, _PERSIST
        _CACHE.clear(); _CACHE_AT.clear(); _PERSIST.clear()
        runs = []
        barrier = threading.Barrier(2)
        @cached(ttl=300)
        def f(x):
            runs.append(x)
            _time.sleep(0.2)
            return x * 2
        results = []
        def worker():
            barrier.wait()
            results.append(f(21))
        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(sorted(results), [42, 42])
        self.assertEqual(len(runs), 1)  # FAIL sebelum fix (2 fetches)
        _CACHE.clear(); _CACHE_AT.clear(); _PERSIST.clear()


if __name__ == '__main__':
    unittest.main()
