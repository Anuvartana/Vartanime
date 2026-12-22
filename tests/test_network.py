import unittest

from vartanime.plugins import oploverz
from vartanime.ext.megaNZ import _is_faststart, _moov_complete


class OploverzLazyTest(unittest.TestCase):
    def test_episodes_page_returns_tuple_and_sorts(self):
        def fake_api(path):
            return {'data': [{'episodeNumber': '3'}, {'episodeNumber': '1'}],
                    'meta': {'lastPage': 5}}
        orig = oploverz._api
        oploverz._api = fake_api
        try:
            eps, total, page = oploverz.episodes_page('https://oploverz.xin/series/one-piece', 2)
        finally:
            oploverz._api = orig
        self.assertEqual([e['title'] for e in eps], ['Episode 1', 'Episode 3'])
        self.assertEqual(total, 5)
        self.assertEqual(page, 2)

    def test_episodes_lazy_window_only_first_and_last(self):
        calls = []
        def fake_api(path):
            calls.append(path)
            if 'page=1' in path:
                return {'data': [{'episodeNumber': '1100'}], 'meta': {'lastPage': 3}}
            return {'data': [{'episodeNumber': '1'}], 'meta': {'lastPage': 3}}
        orig = oploverz._api
        oploverz._api = fake_api
        try:
            eps = oploverz.episodes('https://oploverz.xin/series/one-piece')
        finally:
            oploverz._api = orig
        # Cuma page 1 + page terakhir (3) — BUKAN walk semua halaman.
        self.assertEqual(len(calls), 2)
        self.assertTrue(any('page=1' in c for c in calls))
        self.assertTrue(any('page=3' in c for c in calls))
        self.assertEqual([e['title'] for e in eps], ['Episode 1', 'Episode 1100'])


class FaststartProbeTest(unittest.TestCase):
    def _head(self, moov_first=True):
        # Minimal MP4-ish head: ftyp + moov/mdat. _is_faststart/_moov_complete
        # cuma cari byte pattern + box size, bukan parse penuh.
        moov_body = b'moov' + b'\x00' * 4
        moov_box = (len(moov_body) + 4).to_bytes(4, 'big') + moov_body
        mdat_body = b'mdat' + b'\x00' * 4
        mdat_box = (len(mdat_body) + 4).to_bytes(4, 'big') + mdat_body
        ftyp = (8).to_bytes(4, 'big') + b'ftyp'
        return ftyp + (moov_box + mdat_box if moov_first else mdat_box + moov_box)

    def test_faststart_head_detected(self):
        head = self._head(True)
        self.assertTrue(_is_faststart(head))
        self.assertTrue(_moov_complete(head))

    def test_non_faststart_head_rejected(self):
        head = self._head(False)
        self.assertFalse(_is_faststart(head))


class StaticHeadersTest(unittest.TestCase):
    def test_static_cache_headers(self):
        from vartanime.server import _static_headers
        h = _static_headers('index-abc123.js')
        self.assertIn('immutable', h['Cache-Control'])
        h2 = _static_headers('index.html')
        self.assertEqual(h2['Cache-Control'], 'no-cache')

    def test_static_headers_expo_path(self):
        from vartanime.server import _static_headers
        h = _static_headers('_expo/static/js/web/index-abc123.js')
        self.assertIn('immutable', h['Cache-Control'])


class PickScraperTest(unittest.TestCase):
    def test_pick_scraper_routes(self):
        from vartanime.server import pick_scraper
        self.assertEqual(pick_scraper('https://www.blogger.com/video.g?token=x', '[720p] Blogger 1')[0], 'blogger')
        self.assertEqual(pick_scraper('https://filedon.co/embed/abc', '[720p] FileDon 1')[0], 'filedon')
        self.assertEqual(pick_scraper('https://mega.nz/file/x#k', '[720p] Mega 1')[0], 'mega')
        self.assertEqual(pick_scraper('https://pixeldrain.com/u/x', '[720p] PixelDrain 1')[0], 'pdrain')

    def test_pick_scraper_misc(self):
        from vartanime.server import pick_scraper
        self.assertEqual(pick_scraper('https://yourupload.com/embed/x', '[720p] YourUpload 1')[0], 'yourupload')
        self.assertEqual(pick_scraper('https://berkasdrive.example/download/x', '[720p] BerkasDrive 1')[0], 'berkasdrive')
        self.assertEqual(pick_scraper('https://drive.google.com/file/x', '[720p] GDrive 1')[0], 'gdrive')
        # label mega menang walau URL bukan mega (jalur _play/_play_cache_worker)
        self.assertEqual(pick_scraper('https://link.desustream.com/?id=1', '[720p] Mega 1')[0], 'mega')


class CacheBoundTest(unittest.TestCase):
    def test_cached_evicts_oldest(self):
        from vartanime.plugins._base import cached, _CACHE, _CACHE_AT, _PERSIST
        _CACHE.clear(); _CACHE_AT.clear(); _PERSIST.clear()
        @cached(ttl=300)
        def f(x):
            return x
        for i in range(600):
            f(i)
        self.assertLessEqual(len(_CACHE), 512)  # FAIL sebelum fix (600)


class DesustreamCacheTest(unittest.TestCase):
    def test_desustream_verdict_cached(self):
        from vartanime import downloads
        downloads._REDIRECT_VERDICT.clear()
        calls = []
        def fake_resolve(url, timeout=15):
            calls.append(url)
            return 'https://mega.nz/file/x#k'
        orig = downloads.resolve_url
        downloads.resolve_url = fake_resolve
        try:
            self.assertTrue(downloads._is_mega_link('https://link.desustream.com/?id=1'))
            self.assertTrue(downloads._is_mega_link('https://link.desustream.com/?id=1'))
            self.assertEqual(len(calls), 1)  # kedua -> FAIL sebelum fix
        finally:
            downloads.resolve_url = orig
            downloads._REDIRECT_VERDICT.clear()
            downloads.resolve_url = orig


class JobsPruneTest(unittest.TestCase):
    def test_jobs_pruned_to_recent(self):
        from vartanime import server
        with server._jobs_lock:
            old = dict(server._jobs)
            server._jobs.clear()
            try:
                for i in range(80):
                    server._jobs[i] = {'id': i, 'status': 'done', 'done': 0, 'total': 0}
                server._prune_jobs_locked()  # belum ada -> test gagal dulu
                self.assertLessEqual(len(server._jobs), 30)
                self.assertEqual(max(server._jobs), 79)
            finally:
                server._jobs.clear()
                server._jobs.update(old)

