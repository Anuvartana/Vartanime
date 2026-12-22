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

    def test_static_headers_font_hashed(self):
        # Font Metro: Outfit_500Medium.<hash>.ttf — count('-')=0 tapi ekstensi
        # font + hash di nama -> harus immutable, bukan no-cache.
        from vartanime.server import _static_headers
        h = _static_headers('Outfit_500Medium.3af2e072a31b85b3.ttf',
                            'assets/node_modules/@expo-google-fonts/outfit/500Medium/Outfit_500Medium.3af2e072a31b85b3.ttf')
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

    def test_play_mega_substring_loses_to_specific_host(self):
        # Regresi smoke 2026-12-22: URL nimegami mengandung substring "mega"
        # (ni-mega-mi) — di _play lama cek berkasdrive/blogger DULU, mega
        # belakangan. _play harus pertahankan urutan itu.
        from vartanime.server import _play_host_first
        self.assertEqual(
            _play_host_first('https://nimegami.id/one-piece/download/1/720p/x/', '[720p] BerkasDrive 1'),
            'berkasdrive')
        self.assertEqual(
            _play_host_first('https://mega.nz/file/x#k', '[720p] Mega 1'), 'mega')
        self.assertEqual(
            _play_host_first('https://www.blogger.com/video.g?t=x', '[720p] Blogger 1'), 'blogger')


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


class AnimasuSearchTest(unittest.TestCase):
    def test_animasu_slug_probe_single_parse(self):
        # Hasil search pada fixture mini: 1 card native + slug redirect.
        # Assertion: isi hasil benar DAN fetch_soup(final) terpanggil 1x.
        import json as _json
        from vartanime.plugins import animasu

        soup_calls = []

        class FakeEl:
            def __init__(self, text='', attrs=None):
                self._text = text
                self._attrs = attrs or {}
            def get_text(self, strip=False):
                return self._text.strip() if strip else self._text
            def get(self, k, default=None):
                return self._attrs.get(k, default)
            def __getitem__(self, k):
                return self._attrs[k]
            def find(self, tag, **kw):
                return None
            def select_one(self, sel):
                return None
            def select(self, sel):
                return []

        class FakeSoup:
            def __init__(self, url):
                self.url = url
            def find(self, tag):
                if tag == 'h1' and self.url.endswith('/anime/one-piece/'):
                    return FakeEl('One Piece Sub Indo')
                return None
            def select_one(self, sel):
                if sel == '.thumb img' and self.url.endswith('/anime/one-piece/'):
                    return FakeEl(attrs={'src': 'https://img.example/op.jpg'})
                return None
            def select(self, sel):
                # native search page: 1 card
                if self.url.startswith(f'{animasu.BASE}/?s='):
                    a = FakeEl(attrs={'href': 'https://v21.animasu.dog/anime/one-piece/'})
                    img = FakeEl(attrs={'src': 'https://img.example/op.jpg'})
                    tt = FakeEl('One Piece')
                    card = _FakeCard(a, img, tt)
                    return [card]
                return []

        class _FakeCard:
            def __init__(self, a, img, tt):
                self._a, self._img, self._tt = a, img, tt
            def find(self, tag, href=False):
                if tag == 'a':
                    return self._a
                if tag == 'img':
                    return self._img
                return None
            def select_one(self, sel):
                if sel == '.tt':
                    return self._tt
                return None

        def fake_fetch_soup(url, timeout=15):
            soup_calls.append(url)
            return FakeSoup(url)

        def fake_http_get(url, timeout=15, headers=None):
            if '/anime/one-piece/' in url:
                return ('https://v21.animasu.dog/anime/one-piece/', 200, {}, b'<html></html>')
            if '/wp-json/' in url:
                body = _json.dumps([{'title': 'One Piece', 'url': 'https://v21.animasu.dog/anime/one-piece/'}]).encode()
                return (url, 200, {}, body)
            return (url, 404, {}, b'')

        orig_fetch = animasu.fetch_soup
        orig_get = animasu.http_get
        animasu.fetch_soup = fake_fetch_soup
        animasu.http_get = fake_http_get
        try:
            out = animasu.search_anime('One Piece')
        finally:
            animasu.fetch_soup = orig_fetch
            animasu.http_get = orig_get

        urls = [i['url'] for i in out]
        self.assertIn('https://v21.animasu.dog/anime/one-piece/', urls)
        base = [i for i in out if i['url'] == 'https://v21.animasu.dog/anime/one-piece/'][0]
        self.assertEqual(base['title'], 'One Piece')
        self.assertEqual(base['image'], 'https://img.example/op.jpg')
        final_calls = [u for u in soup_calls if u.endswith('/anime/one-piece/')]
        self.assertEqual(len(final_calls), 1)  # FAIL sebelum fix: 2


class MegaMoveTest(unittest.TestCase):
    def test_move_file_replace_preferred(self):
        # _move_file memakai os.replace dan fallback copy bila lintas fs.
        import os
        import tempfile
        from vartanime import downloads
        d = tempfile.mkdtemp()
        src = os.path.join(d, 'src.mp4')
        dst = os.path.join(d, 'dst.mp4')
        with open(src, 'wb') as f:
            f.write(b'x' * 100)
        downloads._move_file(src, dst)
        self.assertTrue(os.path.isfile(dst))
        self.assertFalse(os.path.exists(src))
        self.assertEqual(os.path.getsize(dst), 100)

    def test_reorder_moov_streaming(self):
        # MP4 sintetis: ftyp + mdat + moov di akhir → setelah reorder:
        # ftyp + moov(patched) + mdat, isi byte-identik selain urutan.
        import os
        import tempfile
        from vartanime.ext.megaNZ import _reorder_moov_to_front, _patch_moov

        def box(typ, payload):
            return (len(payload) + 8).to_bytes(4, 'big') + typ + payload

        ftyp = box(b'ftyp', b'isom' + b'\x00' * 8)
        mdat_payload = b'M' * 5000
        mdat = box(b'mdat', mdat_payload)
        # moov dengan satu chunk offset absolut (stco) yang harus dipatch +delta
        moov_payload = b'\x00' * 4 + (len(ftyp)).to_bytes(4, 'big')
        moov = box(b'moov', moov_payload)
        orig = ftyp + mdat + moov

        d = tempfile.mkdtemp()
        p = os.path.join(d, 'f.mp4')
        with open(p, 'wb') as f:
            f.write(orig)
        _reorder_moov_to_front(p)
        got = open(p, 'rb').read()
        # Layout baru: ftyp | moov | mdat — panjang sama persis.
        self.assertEqual(len(got), len(orig))
        self.assertEqual(got[:len(ftyp)], ftyp)
        self.assertEqual(got[len(ftyp):len(ftyp) + 4], len(moov).to_bytes(4, 'big'))
        self.assertEqual(got[len(ftyp) + 4:len(ftyp) + 8], b'moov')
        # mdat payload utuh di belakang moov
        self.assertTrue(got.endswith(mdat_payload))
        self.assertEqual(got[len(ftyp) + len(moov):len(ftyp) + len(moov) + 8],
                         len(mdat).to_bytes(4, 'big') + b'mdat')
        # offset di moov hasil patch = nilai lama + delta (ukuran moov)
        patched = bytearray(moov)
        _patch_moov(patched, 0, len(patched), len(moov))
        self.assertEqual(bytes(patched), got[len(ftyp):len(ftyp) + len(moov)])

    def test_reorder_noop_when_moov_first(self):
        import os
        import tempfile
        from vartanime.ext.megaNZ import _reorder_moov_to_front

        def box(typ, payload):
            return (len(payload) + 8).to_bytes(4, 'big') + typ + payload

        orig = box(b'ftyp', b'isom' + b'\x00' * 8) + box(b'moov', b'\x00' * 16) + box(b'mdat', b'D' * 100)
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'g.mp4')
        with open(p, 'wb') as f:
            f.write(orig)
        _reorder_moov_to_front(p)
        self.assertEqual(open(p, 'rb').read(), orig)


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


class BerkasDriveDirectTest(unittest.TestCase):
    def test_direct_mp4_redirect_returned(self):
        # Regresi Tensei Goblin ep2 (2026-12-22): URL nimegami /download/...
        # 302 langsung ke MP4 directdl.moldocloud.com — scrape() lama cuma
        # nyari href /public/download/ → selalu None ("cannot resolve").
        from vartanime.ext import berkasdrive
        orig = berkasdrive.http_get
        def fake_get(url, timeout=20, headers=None):
            if 'nimegami.id' in url:
                return ('https://directdl.moldocloud.com/download/abc', 200,
                        {'Content-Type': 'video/mp4'}, b'')
            return orig(url, timeout=timeout, headers=headers)
        berkasdrive.http_get = fake_get
        try:
            out = berkasdrive.scrape(
                'https://nimegami.id/x-sub-indo/download/2/720p/abc/')
        finally:
            berkasdrive.http_get = orig
        self.assertTrue((out or '').startswith('https://directdl.moldocloud.com/'))

    def test_interstitial_href_still_followed(self):
        # Jalur lama tetap jalan: interstitial HTML dengan href /public/download/.
        from vartanime.ext import berkasdrive
        orig = berkasdrive.http_get
        def fake_get(url, timeout=20, headers=None):
            if '/public/download/' in url:
                return ('https://directdl.moldocloud.com/download/final', 200,
                        {'Content-Type': 'video/mp4'}, b'')
            return (url, 200, {'Content-Type': 'text/html'},
                    b'<a href="https://berkasdrive.com/public/download/uuid9">x</a>')
        berkasdrive.http_get = fake_get
        try:
            out = berkasdrive.scrape('https://berkasdrive.com/hal/download/x')
        finally:
            berkasdrive.http_get = orig
        self.assertEqual(out, 'https://directdl.moldocloud.com/download/final')


class ProbePlayableTest(unittest.TestCase):
    def test_probe_206_true(self):
        from vartanime import server
        class R:
            status = 206
            def __enter__(self): return self
            def __exit__(self, *a): return False
        orig = server.http_stream
        server.http_stream = lambda url, timeout=30, headers=None: R()
        try:
            self.assertTrue(server._probe_playable('https://pixeldrain.com/api/file/x'))
        finally:
            server.http_stream = orig

    def test_probe_error_false(self):
        from vartanime import server
        def boom(url, timeout=30, headers=None):
            raise Exception('HTTP 500')
        orig = server.http_stream
        server.http_stream = boom
        try:
            self.assertFalse(server._probe_playable('https://vidcache.net/x/video.mp4'))
        finally:
            server.http_stream = orig

