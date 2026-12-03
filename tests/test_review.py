from contextlib import closing

from catalog.store import connect_database, transaction
from tests.support import HTTPCase, delete, insert, line, scene, transfer


def move_and_copy():
    return [transfer('move', 'I', 1, 2, 'II', 1), transfer('copy', 'II', 1, 2, 'I', 1)]


class ReviewTests(HTTPCase):
    def held_page(self):
        self.seed()
        return self.issue()

    def test_whole_move_only_marks_original(self):
        page = self.held_page()
        self.publish(1, move_and_copy())
        receipt = self.review('old-pair', page['page'], [1, 2])
        self.assertEqual(receipt, {
            'request_id': 'old-pair',
            'source': {'page': page['page'], 'round': 'table', 'script': 'play',
                       'revision': 1, 'scene': 'I', 'positions': [1, 2]},
            'revision': 2, 'applicable': True, 'current': {'scene': 'II', 'positions': [1, 2]},
        })
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2)], [('I', 1, 2)]))
        self.assertEqual(self.coverage()['effective_requests'], ['old-pair'])

    def test_copy_isolated(self):
        page = self.held_page()
        self.publish(1, [transfer('copy', 'I', 1, 1, 'II', 1), delete('I', 1)])
        receipt = self.review('deleted-original', page['page'], [1])
        self.assertFalse(receipt['applicable'])
        self.assertIsNone(receipt['current'])
        self.assertEqual(receipt['source']['positions'], [1])
        self.assertEqual(self.pending(), ([('I', 1), ('II', 1)], []))
        self.assertEqual(self.get('/receipts/deleted-original'), receipt)

    def test_copy_then_move_original(self):
        self.seed(scenes=[scene('I', line('甲', '进门'), line('乙', '停步')), scene('II'), scene('III')])
        page = self.issue()
        self.publish(1, [transfer('copy', 'I', 1, 2, 'II', 1)])
        self.publish(2, [transfer('move', 'I', 1, 2, 'III', 1)])
        self.assertEqual(self.review('original', page['page'], [1, 2])['current'],
                         {'scene': 'III', 'positions': [1, 2]})
        self.assertEqual(self.pending(), ([('II', 1), ('II', 2)], [('II', 1, 2)]))

    def test_equal_replacement(self):
        old = self.held_page()
        self.seed(script='replacement')
        replacement = self.issue(script='replacement', round_id='other')
        self.publish(1, move_and_copy())
        replacement_actions = [delete('I', 1, 2), insert('I', 1, '甲', '进门'), insert('I', 2, '乙', '停步'),
                               insert('II', 1, '甲', '进门'), insert('II', 2, '乙', '停步')]
        self.publish(1, replacement_actions, script='replacement')
        self.assertEqual(self.get('/revisions/play/2')['scenes'], self.get('/revisions/replacement/2')['scenes'])
        self.assertEqual(self.review('moved', old['page'], [1, 2])['current'], {'scene': 'II', 'positions': [1, 2]})
        result = self.review('replaced', replacement['page'], [1, 2])
        self.assertFalse(result['applicable'])
        self.assertIsNone(result['current'])
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2)], [('I', 1, 2)]))
        self.assertEqual(self.pending('other'),
                         ([('I', 1), ('I', 2), ('II', 1), ('II', 2)], [('I', 1, 2), ('II', 1, 2)]))

    def test_old_page_reopen(self):
        old = self.held_page()
        self.publish(1, [transfer('move', 'I', 1, 1, 'II', 1), insert('I', 1, '丙', '亮灯')])
        self.app.restart()
        current = self.issue(revision=2)
        self.assertEqual([entry['text'] for entry in current['lines']], ['亮灯', '停步'])
        self.assertEqual(self.get(f"/pages/{old['page']}"), old)
        self.assertEqual(self.review('old-first', old['page'], [1])['current'], {'scene': 'II', 'positions': [1]})

    def test_split_single(self):
        old = self.held_page()
        self.publish(1, [transfer('move', 'I', 2, 1, 'II', 1)])
        before = self.coverage()
        self.assertEqual(self.pending(), ([('I', 1), ('II', 1)], []))
        streak = self.review('split', old['page'], [1, 2])
        self.assertFalse(streak['applicable'])
        self.assertIsNone(streak['current'])
        self.assertEqual(self.coverage(), before)
        result = self.review('tail', old['page'], [2])
        self.assertEqual(result['current'], {'scene': 'II', 'positions': [1]})
        self.assertEqual(self.pending(), ([('I', 1)], []))
        self.assertEqual(self.coverage()['effective_requests'], ['tail'])

    def test_split_with_same_text_at_old_slot(self):
        old = self.held_page()
        self.publish(1, [transfer('move', 'I', 2, 1, 'II', 1), transfer('copy', 'II', 1, 1, 'I', 2)])
        result = self.review('split-copy', old['page'], [1, 2])
        self.assertFalse(result['applicable'])
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2), ('II', 1)], [('I', 1, 2)]))

    def test_reversed(self):
        old = self.held_page()
        self.publish(1, [transfer('move', 'I', 2, 1, 'I', 1)])
        result = self.review('reversed', old['page'], [1, 2])
        self.assertFalse(result['applicable'])
        self.assertIsNone(result['current'])
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2)], [('I', 1, 2)]))

    def test_inserted_duplicate(self):
        old = self.held_page()
        self.publish(1, [transfer('copy', 'I', 1, 1, 'I', 2)])
        self.assertFalse(self.review('gap', old['page'], [1, 2])['applicable'])
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2), ('I', 3)], [('I', 2, 3)]))

    def test_invalid_selection(self):
        self.seed(scenes=[scene('I', line('甲', '进门'), line('乙', '停步'), line('丙', '回头')), scene('II')])
        old = self.issue()
        empty = self.issue(scene_id='II')
        for selection in ([], [0], [True], [4], [1, 3], [2, 1], [1, 1]):
            with self.subTest(selection=selection):
                self.review('retry', old['page'], selection, status=400, error='invalid_selection')
        self.review('retry', empty['page'], [1], status=400, error='invalid_selection')
        self.review('retry', 99, [1], status=404, error='unknown_page')
        self.get('/receipts/retry', status=404, error='unknown_receipt')
        self.assertEqual(self.coverage()['effective_requests'], [])
        self.publish(1, [delete('I', 2)])
        self.assertFalse(self.review('retry', old['page'], [1, 2])['applicable'])
        self.assertEqual(self.get('/receipts/retry')['source']['positions'], [1, 2])
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2)], [('I', 1, 2)]))

    def test_retry_after_rejoin(self):
        old = self.held_page()
        self.publish(1, [insert('I', 2, '丙', '等灯')])
        first = self.review('same', old['page'], [1, 2])
        self.assertFalse(first['applicable'])
        self.publish(2, [delete('I', 2)])
        self.app.restart()
        prior = self.coverage()
        self.assertEqual(prior['revision'], 3)
        self.assertEqual(self.review('same', old['page'], [1, 2]), first)
        self.review('same', old['page'], [1], status=409, error='review_conflict')
        self.assertEqual(self.get('/receipts/same'), first)
        self.assertEqual(self.coverage(), prior)
        new = self.review('new', old['page'], [1, 2])
        self.assertEqual(new['current'], {'scene': 'I', 'positions': [1, 2]})
        self.assertEqual(new['revision'], 3)
        self.assertEqual(self.pending(), ([], []))
        self.assertEqual(self.coverage()['effective_requests'], ['new'])

    def test_reopen_initialized(self):
        old = self.held_page()
        with closing(connect_database(self.app.database)) as db, transaction(db):
            db.execute('DELETE FROM role WHERE role = ?', ('丙',))
            db.execute('INSERT INTO role VALUES (?)', ('丁',))
        self.publish(1, [insert('I', 3, '丁', '合门')])
        receipt = self.review('saved', old['page'], [1, 2])
        report = self.coverage()
        self.assertEqual(self.pending(), ([('I', 3)], [('I', 2, 3)]))
        self.app.restart()
        self.assertEqual(self.get('/revisions/play/current')['scenes'][0]['lines'][2],
                         {'position': 3, 'role': '丁', 'text': '合门'})
        self.assertEqual(self.get(f"/pages/{old['page']}"), old)
        self.assertEqual(self.get('/receipts/saved'), receipt)
        self.assertEqual(self.review('saved', old['page'], [1, 2]), receipt)
        self.assertEqual(self.coverage(), report)
        self.post('/import', {'script': 'custom', 'scenes': [scene('I', line('丁', '合门'))]})
        self.post('/import', {'script': 'removed', 'scenes': [scene('I', line('丙', '候场'))]},
                  status=400, error='unknown_role')
