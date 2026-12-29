import os
import tempfile
import unittest

from vartanime import update as upd


def _release(assets, tag='v2.0.0', body='notes'):
    return {'tag_name': tag, 'body': body, 'html_url': 'https://example.com/r',
            'assets': assets}


def _exe_asset(name='Vartanime.exe', digest='sha256:ABCDEF', size=123):
    return {'name': name, 'browser_download_url': 'https://example.com/x.exe',
            'size': size, 'digest': digest}


def _apk_asset():
    return {'name': 'Vartanime-2.0.0.apk', 'browser_download_url': 'https://example.com/x.apk',
            'size': 456, 'digest': 'sha256:123456'}


class ParseReleaseTest(unittest.TestCase):

    def test_windows_picks_exe_and_detects_update(self):
        info = upd.parse_release(
            _release([_apk_asset(), _exe_asset()]), cur='1.0.2', platform='windows')
        self.assertEqual(info['version'], '2.0.0')
        self.assertTrue(info['update_available'])
        self.assertEqual(info['name'], 'Vartanime.exe')
        self.assertEqual(info['sha256'], 'abcdef')  # digest di-lowercase

    def test_no_update_when_equal_or_older(self):
        for cur in ('2.0.0', '3.0.0'):
            info = upd.parse_release(_release([_exe_asset()]), cur=cur, platform='windows')
            self.assertFalse(info['update_available'], cur)

    def test_android_picks_apk(self):
        info = upd.parse_release(
            _release([_exe_asset(), _apk_asset()]), cur='1.0.2', platform='android')
        self.assertEqual(info['name'], 'Vartanime-2.0.0.apk')
        self.assertTrue(info['update_available'])

    def test_missing_asset_returns_none(self):
        self.assertIsNone(upd.parse_release(_release([_apk_asset()]),
                                            cur='1.0.2', platform='windows'))
        self.assertIsNone(upd.parse_release(_release([]),
                                            cur='1.0.2', platform='android'))

    def test_digest_without_prefix_is_ignored(self):
        info = upd.parse_release(
            _release([_exe_asset(digest='abc123')]), cur='1.0.2', platform='windows')
        self.assertIsNone(info['sha256'])


class NormalizeTest(unittest.TestCase):

    def test_normalize(self):
        self.assertEqual(upd._normalize('v1.2.3'), (1, 2, 3))
        self.assertEqual(upd._normalize('1.10.0'), (1, 10, 0))
        self.assertEqual(upd._normalize(''), (0, 0, 0))
        self.assertEqual(upd._normalize('bukan-versi'), (0, 0, 0))


class CurrentVersionTest(unittest.TestCase):

    def test_env_override_wins(self):
        old = os.environ.get('VARTANIME_VERSION')
        os.environ['VARTANIME_VERSION'] = 'v9.9.9'
        try:
            self.assertEqual(upd.current_version(), '9.9.9')
        finally:
            if old is None:
                os.environ.pop('VARTANIME_VERSION', None)
            else:
                os.environ['VARTANIME_VERSION'] = old


class UserSummaryTest(unittest.TestCase):

    BODY = ("Vartanime 1.0.1 — update dari 1.0.0.\n\n"

            "Ringkasan singkat buat user:\n"
            "- Nonton anime sub Indo langsung di app.\n"
            "- Windows: Vartanime.exe.\n\n"
            "Yang baru / berubah di 1.0.1:\n"
            "- Mega jadi pilihan terakhir.\n\n"
            "Catatan teknis untuk release ini:\n"
            "- SHA256 `Vartanime.exe`: abc123\n")

    def test_extracts_only_user_section(self):
        s = upd._user_summary(self.BODY)
        self.assertIn('Nonton anime', s)
        self.assertIn('Vartanime.exe', s)
        self.assertNotIn('Yang baru', s)
        self.assertNotIn('SHA256', s)
        self.assertNotIn('Mega jadi', s)

    def test_missing_section_returns_none_and_falls_back_to_body(self):
        self.assertIsNone(upd._user_summary('rilis tanpa seksi ringkasan'))
        info = upd.parse_release(
            {'tag_name': 'v2.0.0', 'body': 'catatan polos',
             'assets': [_exe_asset()]}, cur='1.0.2', platform='windows')
        self.assertEqual(info['notes'], 'catatan polos')


class JobTest(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old_tmpdir = os.environ.get('TMPDIR')
        os.environ['TMPDIR'] = self._tmpdir.name
        upd._job.update(status='idle', done=0, total=0, error=None, path=None)

    def tearDown(self):
        if self._old_tmpdir is None:
            os.environ.pop('TMPDIR', None)
        else:
            os.environ['TMPDIR'] = self._old_tmpdir
        self._tmpdir.cleanup()

    def test_sha_mismatch_fails_and_deletes_file(self):
        dest = os.path.join(self._tmpdir.name, 'vartanime-update.exe')

        def fake_download(url, path, on_progress=None, timeout=120):
            with open(path, 'wb') as f:
                f.write(b'x')
            return 1, 1

        orig = upd._download
        upd._download = fake_download
        try:
            upd._work('https://example.com/x.exe', 'bukan-sha-asli', 'windows', dest)
        finally:
            upd._download = orig
        j = upd.job()
        self.assertEqual(j['status'], 'failed')
        self.assertFalse(os.path.exists(dest))


if __name__ == '__main__':
    unittest.main()
