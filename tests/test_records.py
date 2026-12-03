from tests.support import HTTPCase, insert, line, scene, transfer


class RecordTests(HTTPCase):
    def test_pending_union(self):
        self.seed(scenes=[scene('I', line('甲', '进门'), line('甲', '招手'), line('乙', '停步'),
                                line('甲', '合门')), scene('II')])
        page = self.issue()['page']
        for position in range(1, 5):
            self.review(f'line-{position}', page, [position])
        self.review('again', page, [2])
        early = self.close()
        self.assertEqual(early['status'], 'pending')
        self.assertNotIn('book', early)
        self.assertEqual(early['coverage']['pending_lines'], [])
        self.assertEqual(early['coverage']['pending_handoffs'], [
            {'scene': 'I', 'positions': [2, 3], 'roles': ['甲', '乙']},
            {'scene': 'I', 'positions': [3, 4], 'roles': ['乙', '甲']},
        ])
        self.get('/books/1', status=404, error='unknown_book')
        self.review('first-streak', page, [1, 2, 3])
        self.assertEqual(self.pending(), ([], [('I', 3, 4)]))
        self.review('second-streak', page, [3, 4])
        self.assertEqual(self.close(), {'status': 'closed', 'book': 1, 'revision': 1})
        self.assertEqual([entry['receipt']['request_id'] for entry in self.get('/books/1')['reviews']],
                         ['line-1', 'line-2', 'line-3', 'line-4', 'again', 'first-streak', 'second-streak'])

    def test_expired_read(self):
        self.seed()
        page = self.issue()['page']
        original = self.review('streak', page, [1, 2])
        self.assertEqual(self.pending(), ([], []))
        self.review('first-single', page, [1])
        self.publish(1, [transfer('move', 'I', 2, 1, 'II', 1)])
        report = self.close()
        self.assertEqual(report['status'], 'pending')
        self.assertEqual(report['coverage']['effective_requests'], ['first-single'])
        self.assertEqual(report['coverage']['pending_lines'], [{'scene': 'II', 'position': 1, 'role': '乙'}])
        self.assertEqual(report['coverage']['pending_handoffs'], [])
        self.assertEqual(self.get('/receipts/streak'), original)
        self.review('tail-now', page, [2])
        self.assertEqual(self.close(), {'status': 'closed', 'book': 1, 'revision': 2})
        self.assertEqual([row['receipt']['request_id'] for row in self.get('/books/1')['reviews']],
                         ['first-single', 'tail-now'])

    def test_freeze_cutoff(self):
        self.seed()
        first = self.issue()
        self.publish(1, [transfer('move', 'I', 1, 2, 'II', 1)])
        empty = self.issue(revision=2)
        historical = self.review('old-reading', first['page'], [1, 2])
        edition = self.get('/revisions/play/2')
        self.assertEqual(edition['scenes'][0], {'scene': 'I', 'lines': []})
        self.assertEqual(self.close(), {'status': 'closed', 'book': 1, 'revision': 2})
        self.publish(2, [insert('II', 2, '丙', '亮灯')])
        new_page = self.issue(round_id='later', revision=3, scene_id='II')
        self.review('later-reading', new_page['page'], [2])
        later_same_round = self.issue(round_id='table', revision=3, scene_id='II')
        self.review('original-round-later-reading', later_same_round['page'], [2])
        self.app.restart()
        self.assertEqual(self.get('/books/1'), {
            'book': 1, 'round': 'table', 'edition': edition, 'pages': [first, empty],
            'reviews': [{'receipt': historical, 'current': {'scene': 'II', 'positions': [1, 2]}}],
        })
        self.assertEqual(self.get('/receipts/old-reading'), historical)
        self.assertEqual(self.get(f"/pages/{first['page']}"), first)
        self.assertEqual(self.coverage()['revision'], 3)
        self.assertEqual(self.coverage()['effective_requests'], ['original-round-later-reading'])

    def test_unknown_book(self):
        self.get('/books/99', status=404, error='unknown_book')
        self.post('/close', {'round': 'missing'}, status=404, error='unknown_round')

    def test_empty_rehearsal_can_close(self):
        self.seed(scenes=[scene('I'), scene('II')])
        empty = self.issue(scene_id='II')
        self.assertEqual(self.pending(), ([], []))
        self.assertEqual(self.close(), {'status': 'closed', 'book': 1, 'revision': 1})
        book = self.get('/books/1')
        self.assertEqual(book['pages'], [empty])
        self.assertEqual(book['reviews'], [])
        self.assertEqual(book['edition']['scenes'], [{'scene': 'I', 'lines': []}, {'scene': 'II', 'lines': []}])
