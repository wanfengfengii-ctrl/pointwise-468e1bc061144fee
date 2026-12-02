from tests.support import ShowCase


class ShiftCutTests(ShowCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def open_cut(self, book_id='B', main=(1, 1), aux=(1, 1), *, expected=200):
        return self.site.post('/shift-cut', show_id=self.show, book_id=book_id,
                              bounds={'main': list(main), 'aux': list(aux)}, expected=expected)

    def cut_view(self, book_id='B', *, expected=200):
        return self.site.get('/shift-cut', book_id=book_id, expected=expected)

    def test_open_requires_both_screens_out_and_occurred_bounds(self):
        self.open_cut(expected=409)
        self.play('main', 'Z8', 'm1')
        self.open_cut(expected=409)
        self.play('aux', 'A8', 'a1')
        self.open_cut(main=(1, 2), aux=(1, 1), expected=409)
        self.open_cut(main=(1, 1), aux=(2, 2), expected=409)
        self.cut_view(expected=404)
        opened = self.open_cut()
        self.assertEqual(opened, {'show_id': self.show, 'book_id': 'B',
                                  'bounds': {'main': [1, 1], 'aux': [1, 1]},
                                  'policy': 'at_open', 'status': 'open',
                                  'cut': {'main': 1, 'aux': 1}})

    def test_open_validates_request_shape(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        for bounds in (
            {'main': [1, 1]},
            {'main': [1, 1], 'aux': [1, 1], 'left': [1, 1]},
            {'main': [1], 'aux': [1, 1]},
            {'main': [1, 1, 1], 'aux': [1, 1]},
            {'main': [2, 1], 'aux': [1, 1]},
            {'main': [0, 1], 'aux': [1, 1]},
            {'main': [-1, 1], 'aux': [1, 1]},
            {'main': [True, 1], 'aux': [1, 1]},
            {'main': ['1', 1], 'aux': [1, 1]},
            {'main': [1.0, 1], 'aux': [1, 1]},
            {'main': 1, 'aux': [1, 1]},
            ['main', 'aux'],
            'bounds',
        ):
            with self.subTest(bounds=bounds):
                self.site.post('/shift-cut', show_id=self.show, book_id='B',
                               bounds=bounds, expected=400)
        self.site.post('/shift-cut', show_id=self.show, book_id='B', expected=400)
        self.site.post('/shift-cut', show_id=self.show, bounds={'main': [1, 1], 'aux': [1, 1]},
                       expected=400)
        self.cut_view(expected=404)

    def test_unknown_references_and_query_validation(self):
        self.site.post('/shift-cut', show_id='absent', book_id='B',
                       bounds={'main': [1, 1], 'aux': [1, 1]}, expected=404)
        self.site.get('/shift-cut', book_id='absent', expected=404)
        self.site.get('/shift-cut', expected=400)
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        opened = self.open_cut()
        self.assertEqual(self.cut_view(), opened)

    def test_reopen_same_order_and_reject_changes(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        opened = self.open_cut()
        self.assertEqual(self.open_cut(), opened)
        self.play('aux', 'A8-new', 'a2')
        self.open_cut(main=(1, 1), aux=(1, 2), expected=409)
        self.open_cut(book_id='second', expected=409)
        self.site.restart()
        self.assertEqual(self.cut_view(), opened)
        self.assertEqual(self.open_cut(), opened)

    def test_open_conflicts_with_handover_books(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.site.hold('m1')
        self.assertEqual(self.press('waiting')['status'], 'pending')
        self.assertEqual(self.close_book('normal-book')['status'], 'pending')
        self.open_cut(expected=409)
        self.open_cut(book_id='normal-book', expected=409)
        self.site.release_report('m1')
        self.assertEqual(self.close_book('normal-book')['status'], 'sealed')
        self.open_cut(expected=409)
        self.site.seed('other')
        self.site.play('other', 'main', 'Z8', 'om')
        self.site.play('other', 'aux', 'A8', 'oa')
        self.site.post('/close', show_id='other', book_id='taken')
        self.site.seed('fresh')
        self.site.play('fresh', 'main', 'Z8', 'fm')
        self.site.play('fresh', 'aux', 'A8', 'fa')
        self.site.post('/shift-cut', show_id='fresh', book_id='taken',
                       bounds={'main': [1, 1], 'aux': [1, 1]}, expected=409)

    def test_reserved_book_id_blocks_other_shows(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.open_cut(book_id='reserved')
        self.site.seed('other')
        self.site.play('other', 'main', 'Z8', 'om')
        self.site.play('other', 'aux', 'A8', 'oa')
        self.site.post('/close', show_id='other', book_id='reserved', expected=409)
        self.site.post('/shift-cut', show_id='other', book_id='reserved',
                       bounds={'main': [1, 1], 'aux': [1, 1]}, expected=409)
        self.assertEqual(self.site.post('/close', show_id='other',
                                        book_id='other-book')['status'], 'sealed')

    def test_open_rejects_capture_missing_screen_evidence(self):
        self.play('main', 'Z8', 'm1')
        self.assertEqual(self.press('aux-dark')['status'], 'pending')
        self.play('aux', 'A8', 'a1')
        self.open_cut(expected=409)

    def test_open_rejects_when_every_cut_splits_a_capture(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.play('aux', 'A8-new', 'a2')
        self.assertEqual(self.press('split')['status'], 'issued')
        self.open_cut(main=(1, 1), aux=(1, 1), expected=409)
        opened = self.open_cut(main=(1, 1), aux=(1, 2))
        self.assertEqual(opened['cut'], {'main': 1, 'aux': 2})

    def test_cut_prefers_largest_main_then_largest_aux(self):
        self.play('main', 'Z8', 'm1')
        self.play('main', 'Z8', 'm2')
        self.play('aux', 'A8', 'a1')
        self.play('aux', 'A8-new', 'a2')
        self.play('aux', 'A8', 'a3')
        self.assertEqual(self.press('late-aux')['status'], 'issued')
        opened = self.open_cut(main=(1, 2), aux=(1, 2))
        # Aux 3 is new-shift at any candidate cut, so main must stay new-shift too.
        self.assertEqual(opened['cut'], {'main': 1, 'aux': 2})

    def test_first_press_split_rejected_and_id_reusable(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.assertEqual(self.open_cut()['cut'], {'main': 1, 'aux': 1})
        both_old = self.press('old-press')
        self.assertEqual(both_old['status'], 'issued')
        self.assertEqual(self.play('main', 'Z8', 'm2')['sequence'], 2)
        self.site.post('/request', show_id=self.show, capture_id='late', expected=409)
        self.site.get('/status', capture_id='late', expected=404)
        self.assertEqual(self.play('aux', 'A8-new', 'a2')['sequence'], 2)
        both_new = self.press('late')
        self.assertEqual(both_new['status'], 'issued')
        self.assertEqual(self.status('late'), both_new)

    def test_shift_cut_show_closes_only_with_registered_book(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.open_cut(book_id='evening')
        self.site.post('/close', show_id=self.show, book_id='other', expected=409)
        sealed = self.site.post('/close', show_id=self.show, book_id='evening')
        self.assertEqual(sealed['status'], 'sealed')
        self.assertEqual(sealed['book']['cut'], {'main': 1, 'aux': 1})
        self.site.post('/close', show_id=self.show, book_id='other', expected=409)
        self.assertEqual(self.site.post('/close', show_id=self.show, book_id='evening'), sealed)

    def test_close_waits_only_for_old_shift_and_seals_with_cut(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.site.hold('a1')
        self.assertEqual(self.press('C1')['status'], 'pending')
        self.play('aux', 'A8-new', 'a2')
        self.assertEqual(self.open_cut(main=(1, 1), aux=(1, 2))['cut'], {'main': 1, 'aux': 2})
        self.play('main', 'Z8', 'm2')
        self.play('aux', 'A8', 'a3')
        self.site.hold('a3')
        self.assertEqual(self.press('C2')['status'], 'pending')
        pending = self.site.post('/close', show_id=self.show, book_id='B', expected=202)
        self.assertEqual(pending, {'book_id': 'B', 'show_id': self.show,
                                   'status': 'pending', 'pending': ['C1']})
        self.site.get('/book', book_id='B', expected=404)
        self.site.release_report('a1')
        sealed = self.close_book('B')
        self.assertEqual(sealed['status'], 'sealed')
        book = sealed['book']
        self.assertEqual(book['cut'], {'main': 1, 'aux': 2})
        self.assertEqual([[entry['sequence'] for entry in book['display'][screen]]
                          for screen in ('main', 'aux')], [[1], [1, 2]])
        self.assertEqual([item['capture_id'] for item in book['issued']], ['C1'])
        self.assertEqual(book['mixed'], [])
        self.assertEqual(self.status('C2')['status'], 'pending')
        self.site.release_report('a3')
        self.assertEqual(self.status('C2')['status'], 'issued')
        self.assertEqual(self.site.get('/book', book_id='B'), book)
        self.assertEqual(self.close_book('B'), sealed)

    def test_after_seal_first_press_needs_both_screens_in_new_shift(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A8', 'a1')
        self.open_cut()
        old = self.press('old-press')
        self.assertEqual(old['status'], 'issued')
        sealed = self.close_book('B')
        self.assertEqual(sealed['status'], 'sealed')
        self.site.post('/request', show_id=self.show, capture_id='next', expected=409)
        self.play('main', 'Z8', 'm2')
        self.site.post('/request', show_id=self.show, capture_id='next', expected=409)
        self.site.get('/status', capture_id='next', expected=404)
        self.play('aux', 'A8-new', 'a2')
        settled = self.press('next')
        self.assertEqual(settled['status'], 'issued')
        self.assertEqual(self.press('old-press'), old)
        self.assertEqual(self.site.get('/book', book_id='B'), sealed['book'])
        view = self.cut_view()
        self.assertEqual((view['status'], view['cut']), ('sealed', {'main': 1, 'aux': 1}))

    def test_mixed_old_shift_capture_is_listed_in_book(self):
        self.play('main', 'Z8', 'm1')
        self.play('aux', 'A7', 'a1')
        mixed = self.press('mixed-one')
        self.assertEqual(mixed['status'], 'mixed')
        self.open_cut()
        sealed = self.close_book('B')
        self.assertEqual(sealed['book']['issued'], [])
        self.assertEqual([item['capture_id'] for item in sealed['book']['mixed']], ['mixed-one'])
        self.assertEqual(sealed['book']['mixed'][0], mixed)
