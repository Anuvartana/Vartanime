import unittest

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


if __name__ == '__main__':
    unittest.main()
