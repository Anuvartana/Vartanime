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


if __name__ == '__main__':
    unittest.main()
