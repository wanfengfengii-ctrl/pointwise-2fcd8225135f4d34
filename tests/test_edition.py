from tests.support import HTTPCase, delete, insert, line, scene, transfer


class EditionTests(HTTPCase):
    def test_scene_order_and_publish(self):
        self.seed(scenes=[scene('Z', line('甲', '走到窗前'), line('乙', '关灯'), line('甲', '坐下')),
                          scene('A', line('丙', '候场'))])
        revision = self.get('/revisions/play/current')
        self.assertEqual([entry['scene'] for entry in revision['scenes']], ['Z', 'A'])
        page = self.issue(scene_id='Z')
        self.assertEqual(page['lines'], [
            {'position': 1, 'role': '甲', 'text': '走到窗前'},
            {'position': 2, 'role': '乙', 'text': '关灯'},
            {'position': 3, 'role': '甲', 'text': '坐下'},
        ])
        self.assertEqual(self.issue(scene_id='A')['lines'], [{'position': 1, 'role': '丙', 'text': '候场'}])
        self.assertEqual(self.get('/history/play')['batches'], [{'revision': 1, 'base': None, 'actions': []}])

    def test_unknown_role_leaves_no_script_to_publish(self):
        self.post('/import', {'script': 'bad', 'scenes': [scene('I', line('甲', '进门')),
                                                        scene('II', line('未知', '停步'))]},
                  status=400, error='unknown_role')
        self.publish(None, [], script='bad', status=404, error='unknown_script')
        self.issue(script='bad', status=404, error='unknown_revision')
        self.get('/history/bad', status=404, error='unknown_script')
        self.get('/coverage/table', status=404, error='unknown_round')

    def test_import_conflict(self):
        request = {'script': 'play', 'scenes': [scene('I', line('甲', '进门')), scene('II')]}
        original = self.post('/import', request)
        self.assertEqual(original, {'script': 'play', 'scenes': ['I', 'II']})
        self.assertEqual(self.post('/import', request), original)
        changed = {'script': 'play', 'scenes': [scene('I', line('甲', '转身'))]}
        self.post('/import', changed, status=409, error='import_conflict')
        self.publish(None, [])
        self.assertEqual(self.issue()['lines'], [{'position': 1, 'role': '甲', 'text': '进门'}])
        self.assertEqual(self.issue(scene_id='II')['lines'], [])
        self.assertEqual(self.post('/import', request), original)
        self.publish(None, [], status=409, error='already_published')

    def test_stale_base_preserves_current_and_page(self):
        self.seed()
        page = self.issue()
        actions = [insert('I', 1, '丙', '旁白')]
        self.publish(1, actions)
        current = self.get('/revisions/play/current')
        self.publish(1, [transfer('move', 'I', 2, 1, 'II', 1)], status=409, error='stale_base')
        self.assertEqual(self.get('/revisions/play/current'), current)
        self.assertEqual(self.get(f"/pages/{page['page']}"), page)
        self.assertEqual(self.get('/history/play')['batches'], [
            {'revision': 1, 'base': None, 'actions': []}, {'revision': 2, 'base': 1, 'actions': actions},
        ])

    def test_atomic_batch(self):
        self.seed()
        page = self.issue()
        initial = self.get('/revisions/play/1')
        history = self.get('/history/play')
        moved = transfer('move', 'I', 2, 1, 'II', 1)
        self.publish(1, [moved, delete('I', 2)], status=400, error='invalid_edit')
        self.assertEqual(self.get('/revisions/play/current'), initial)
        self.assertEqual(self.get('/history/play'), history)
        self.assertEqual(self.get(f"/pages/{page['page']}"), page)
        self.get('/revisions/play/2', status=404, error='unknown_revision')
        self.assertEqual(self.publish(1, [moved]), {'script': 'play', 'revision': 2})
        self.assertEqual(self.issue(revision=2, scene_id='II')['lines'],
                         [{'role': '乙', 'text': '停步', 'position': 1}])

    def test_same_scene_positions_follow_earlier_actions(self):
        self.seed(scenes=[scene('I', line('甲', '进门'), line('乙', '停步'), line('丙', '看窗'))])
        actions = [transfer('move', 'I', 1, 1, 'I', 3), transfer('copy', 'I', 1, 2, 'I', 2),
                   delete('I', 4)]
        self.publish(1, actions)
        self.assertEqual([entry['text'] for entry in self.issue(revision=2)['lines']],
                         ['停步', '停步', '看窗', '进门'])
        self.assertEqual(self.get('/history/play')['batches'][1]['actions'], actions)
