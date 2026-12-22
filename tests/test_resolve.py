import unittest

from vartanime import resolve as R


class ResolveSaveTest(unittest.TestCase):
    def test_save_batched_not_per_call(self):
        # _save langsung tidak boleh dipanggil dari resolve(); tandai dengan monkeypatch
        calls = []
        orig = R._save
        R._save = lambda *a, **k: calls.append(1)
        try:
            R._map.clear()
            R._map['v7|A'] = {'otakudesu': 'https://x/a'}
            R._request_save()
            R._request_save()
            self.assertEqual(calls, [])  # FAIL sebelum fix: _request_save belum ada
        finally:
            R._save = orig
            R._map.clear()


if __name__ == '__main__':
    unittest.main()
