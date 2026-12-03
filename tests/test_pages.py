from tests.support import HTTPCase, insert


class PageTests(HTTPCase):
    def test_empty_layout(self):
        self.seed()
        self.issue(scene_id='III', status=404, error='unknown_scene')
        self.get('/coverage/table', status=404, error='unknown_round')
        self.issue(revision=2, status=404, error='unknown_revision')
        page = self.issue(scene_id='II')
        self.assertEqual(page, {'page': 1, 'round': 'table', 'script': 'play', 'revision': 1,
                                'scene': 'II', 'lines': []})
        self.assertEqual(self.get('/pages/1'), page)
        self.assertEqual(self.pending(), ([('I', 1), ('I', 2)], [('I', 1, 2)]))

    def test_historical_issue_and_round_ownership(self):
        self.seed()
        self.seed(script='second')
        self.publish(1, [insert('I', 2, '甲', '看窗')])
        first = self.issue(revision=1)
        self.issue(script='second', status=409, error='round_script_conflict')
        second = self.issue(revision=2)
        self.assertEqual(second['page'], first['page'] + 1)
        self.assertEqual([row['text'] for row in first['lines']], ['进门', '停步'])
        self.assertEqual([row['text'] for row in second['lines']], ['进门', '看窗', '停步'])
        self.assertEqual(self.get(f"/pages/{first['page']}"), first)
        self.get('/pages/90', status=404, error='unknown_page')
