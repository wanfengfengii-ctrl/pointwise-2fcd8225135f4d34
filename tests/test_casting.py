"""End-to-end casting regressions over the two independent services."""

import json
import tempfile
import unittest
from pathlib import Path

from cast_lab import Process, call


SAMPLE = json.loads((Path(__file__).resolve().parents[1] / 'samples' / 'cast.json').read_text(encoding='utf-8'))
SCRIPT = SAMPLE['import']['script']


class CastFlowTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.site = self.enterContext(Process(root / 'site.sqlite3', 'site'))
        self.office = self.enterContext(Process(root / 'office.sqlite3', 'office', self.site.url))

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def seed(self):
        self.call(self.office.url, 'POST', '/import', SAMPLE['import'])
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        return self.call(self.office.url, 'POST', '/issue', SAMPLE['issue'])

    def register(self, *, page=1, request_id='cast-opening', positions=(1, 2),
                 cue='actor-a', original='actor-b', standby='actor-c', status=200):
        body = {'request_id': request_id, 'round': 'evening', 'page': page,
                'positions': list(positions), 'cue_actor': cue,
                'original_actor': original, 'standby_actor': standby}
        return self.call(self.office.url, 'POST', '/casts', body, status=status)

    def cue(self, actor='actor-a', request_id='cue-1', status=200):
        return self.call(self.site.url, 'POST', '/site-casts/1/cue',
                         {'request_id': request_id, 'actor': actor}, status=status)

    def reply(self, actor='actor-b', cue_id='cue-1', request_id='reply-1', status=200):
        return self.call(self.site.url, 'POST', '/site-casts/1/reply',
                         {'request_id': request_id, 'actor': actor, 'cue_id': cue_id},
                         status=status)

    def replace(self, request_id='replace-1', status=200):
        return self.call(self.office.url, 'POST', '/casts/1/replace',
                         {'request_id': request_id}, status=status)

    def reconcile(self, *, cue_id='cue-1', reply_id='reply-1', request_id='reconcile-1',
                  status=200):
        return self.call(self.office.url, 'POST', '/casts/1/reconcile',
                         {'request_id': request_id, 'cue_id': cue_id, 'reply_id': reply_id},
                         status=status)

    # ------------------------------------------------------------------ tests

    def test_register_installs_on_the_site(self):
        self.seed()
        document = self.register()
        self.assertEqual(document, {'cast': '1', 'policy': 'race',
                                    'source': {'round': 'evening', 'page': 1,
                                               'script': SCRIPT, 'revision': 1,
                                               'scene': 'I', 'positions': [1, 2]}})
        site = self.call(self.site.url, 'GET', '/site-casts/1')
        self.assertIsNone(site['cue'])
        self.assertIsNone(site['reply'])
        self.assertFalse(site['paused'] or site['replaced'])

    def test_reconcile_clears_both_lines_and_transition(self):
        self.seed()
        self.register()
        cue = self.cue()
        reply = self.reply()
        self.assertEqual(reply['cue_id'], 'cue-1')
        self.assertEqual(self.reconcile(), {'cast': '1', 'cue': cue, 'reply': reply})
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['pending_lines'], [])
        self.assertEqual(coverage['pending_handoffs'], [])
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'}),
                         {'status': 'closed', 'book': 1, 'revision': 1})
        book = self.call(self.office.url, 'GET', '/books/1')
        self.assertEqual(book['cast']['cue'], cue)
        self.assertEqual(book['cast']['reply'], reply)
        self.assertEqual(book['edition']['revision'], 1)

    def test_normal_review_cannot_clear_specified_transition(self):
        self.seed()
        self.register()
        receipt = self.call(self.office.url, 'POST', '/review',
                            {'request_id': 'normal', 'page': 1, 'positions': [1, 2]})
        self.assertTrue(receipt['applicable'])
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['pending_lines'], [])
        self.assertEqual(coverage['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'})['status'],
                         'pending')

    def test_original_reply_blocks_standby(self):
        self.seed()
        self.register()
        self.cue()
        first = self.reply(actor='actor-b')
        self.assertEqual(first['actor'], 'actor-b')
        self.assertEqual(self.reply(actor='actor-c', request_id='reply-2', status=409)['error'],
                         'reply_exists')
        self.assertEqual(self.replace(status=409)['error'], 'replacement_refused')
        self.assertEqual(self.call(self.office.url, 'GET', '/casts/1')['replacement'], 'refused')

    def test_standby_takes_over_after_cue(self):
        self.seed()
        self.register()
        self.cue()
        self.assertEqual(self.replace(), {'cast': '1', 'actor': 'actor-c'})
        self.assertEqual(self.reply(actor='actor-b', status=409)['error'], 'ineligible_actor')
        self.reply(actor='actor-c')
        self.reconcile()
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'}),
                         {'status': 'closed', 'book': 1, 'revision': 1})

    def test_site_works_while_office_is_down(self):
        self.seed()
        self.register()
        self.cue()
        self.replace()
        self.office.stop()
        self.site.restart()
        self.assertEqual(self.reply(actor='actor-b', request_id='reply-late', status=409)['error'],
                         'ineligible_actor')
        reply = self.reply(actor='actor-c', request_id='reply-live')
        self.assertEqual(reply['actor'], 'actor-c')
        self.assertEqual(self.reply(actor='actor-c', request_id='reply-live'), reply)
        self.reply(actor='actor-b', request_id='reply-live', status=409)

    def test_second_registration_for_round_conflicts(self):
        self.seed()
        self.register()
        self.register(request_id='cast-other', status=409)

    def test_unknown_and_invalid_fields(self):
        self.seed()
        self.register(page=99, status=404)
        self.register(positions=(1, 1), status=400)
        self.register(positions=(1,), status=400)
        self.register(cue='actor-x', original='actor-x', status=400)

    def test_close_keeps_fixed_edition_after_new_publish(self):
        self.seed()
        self.register()
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': 1, 'actions': [
                      {'op': 'insert', 'scene': 'I', 'at': 3, 'role': '丙', 'text': '亮灯'}]})
        self.cue()
        self.reply()
        self.reconcile()
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'}),
                         {'status': 'closed', 'book': 1, 'revision': 1})


class CastRaceTests(unittest.TestCase):
    """The walkthrough in CAST.md, replayed against independent databases."""

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.site = self.enterContext(Process(root / 'site.sqlite3', 'site'))
        self.office = self.enterContext(Process(root / 'office.sqlite3', 'office', self.site.url))
        self.call(self.office.url, 'POST', '/import', SAMPLE['import'])
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        self.call(self.office.url, 'POST', '/issue', SAMPLE['issue'])
        self.call(self.office.url, 'POST', '/casts',
                  {'request_id': 'cast-opening', 'round': 'evening', 'page': 1,
                   'positions': [1, 2], 'cue_actor': 'actor-a',
                   'original_actor': 'actor-b', 'standby_actor': 'actor-c'})

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def test_reply_lost_then_replacement_refused(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        raw = call(self.site.url, 'POST', '/site-casts/1/reply',
                   {'request_id': 'reply-1', 'actor': 'actor-b', 'cue_id': 'cue-1'})
        self.assertEqual(raw[0], 200)  # response discarded, record stands
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}, status=409)['error'],
                         'replacement_refused')
        self.call(self.office.url, 'POST', '/casts/1/reconcile',
                  {'request_id': 'reconcile-1', 'cue_id': 'cue-1', 'reply_id': 'reply-1'})
        book = self.call(self.office.url, 'POST', '/close', {'round': 'evening'})
        self.assertEqual(book['status'], 'closed')
        registry = self.call(self.office.url, 'GET', '/books/1')
        self.assertEqual(registry['cast']['reply']['actor'], 'actor-b')
        self.assertEqual(registry['cast']['reply']['cue_id'], 'cue-1')

    def test_standby_after_cue_before_reply(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}),
                         {'cast': '1', 'actor': 'actor-c'})
        self.office.stop()
        self.site.restart()
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-late', 'actor': 'actor-b', 'cue_id': 'cue-1'},
                  status=409)
        reply = self.call(self.site.url, 'POST', '/site-casts/1/reply',
                          {'request_id': 'reply-live', 'actor': 'actor-c', 'cue_id': 'cue-1'})
        self.assertEqual(self.call(self.site.url, 'POST', '/site-casts/1/reply',
                                   {'request_id': 'reply-live', 'actor': 'actor-c',
                                    'cue_id': 'cue-1'}), reply)
        self.site.stop()
        self.site.start()
        self.assertEqual(self.call(self.site.url, 'POST', '/site-casts/1/reply',
                                   {'request_id': 'reply-live', 'actor': 'actor-c',
                                    'cue_id': 'cue-1'}), reply)
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-live', 'actor': 'actor-b', 'cue_id': 'cue-1'},
                  status=409)


class CastPauseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.site = self.enterContext(Process(root / 'site.sqlite3', 'site', policy='pause'))
        self.office = self.enterContext(
            Process(root / 'office.sqlite3', 'office', self.site.url, policy='pause'))
        self.call(self.office.url, 'POST', '/import', SAMPLE['import'])
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        self.call(self.office.url, 'POST', '/issue', SAMPLE['issue'])
        self.registered = self.call(self.office.url, 'POST', '/casts',
                                    {'request_id': 'cast-opening', 'round': 'evening',
                                     'page': 1, 'positions': [1, 2],
                                     'cue_actor': 'actor-a', 'original_actor': 'actor-b',
                                     'standby_actor': 'actor-c'})

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def test_policy_is_published_in_the_ticket(self):
        self.assertEqual(self.registered['policy'], 'pause')

    def test_pause_defers_both_replies_until_confirmation(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}, status=202),
                         {'cast': '1', 'status': 'pending'})
        state = self.call(self.site.url, 'GET', '/site-casts/1')
        self.assertTrue(state['paused'])
        self.assertFalse(state['replaced'])
        for actor, request_id in (('actor-b', 'reply-old'), ('actor-c', 'reply-new')):
            self.assertEqual(self.call(self.site.url, 'POST', '/site-casts/1/reply',
                                       {'request_id': request_id, 'actor': actor,
                                        'cue_id': 'cue-1'}, status=202),
                             {'cast': '1', 'status': 'pending'})

    def test_retrying_replacement_after_the_pause_completes(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.call(self.office.url, 'POST', '/casts/1/replace',
                  {'request_id': 'replace-1'}, status=202)
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}),
                         {'cast': '1', 'actor': 'actor-c'})
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-old', 'actor': 'actor-b', 'cue_id': 'cue-1'},
                  status=409)
        reply = self.call(self.site.url, 'POST', '/site-casts/1/reply',
                          {'request_id': 'reply-new', 'actor': 'actor-c', 'cue_id': 'cue-1'})
        self.assertEqual(reply['actor'], 'actor-c')

    def test_standby_can_still_race_before_any_pause(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        reply = self.call(self.site.url, 'POST', '/site-casts/1/reply',
                          {'request_id': 'reply-old', 'actor': 'actor-b', 'cue_id': 'cue-1'})
        self.assertEqual(reply['actor'], 'actor-b')
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}, status=409)['error'],
                         'replacement_refused')


class CastFixedEditionTests(unittest.TestCase):
    """A registered round judges both counts and ordinary reviews against its fixed page edition."""

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        self.site = self.enterContext(Process(root / 'site.sqlite3', 'site'))
        self.office = self.enterContext(Process(root / 'office.sqlite3', 'office', self.site.url))
        self.call(self.office.url, 'POST', '/import',
                  {'script': SCRIPT, 'scenes': [
                      {'scene': 'I', 'lines': [{'role': '甲', 'text': '进门'},
                                               {'role': '乙', 'text': '停步'},
                                               {'role': '丙', 'text': '回头'}]}]})
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        self.page = self.call(self.office.url, 'POST', '/issue',
                              {'round': 'evening', 'script': SCRIPT, 'revision': 1, 'scene': 'I'})
        self.call(self.office.url, 'POST', '/casts',
                  {'request_id': 'cast-opening', 'round': 'evening', 'page': self.page['page'],
                   'positions': [1, 2], 'cue_actor': 'actor-a',
                   'original_actor': 'actor-b', 'standby_actor': 'actor-c'})

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def test_other_transition_clears_by_ordinary_streak(self):
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': 1, 'actions': [
                      {'op': 'move', 'scene': 'I', 'start': 2, 'count': 1, 'target': 'I', 'at': 1}]})
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['revision'], 1)
        self.assertEqual(coverage['pending_lines'], [
            {'scene': 'I', 'position': 1, 'role': '甲'},
            {'scene': 'I', 'position': 2, 'role': '乙'},
            {'scene': 'I', 'position': 3, 'role': '丙'}])
        self.assertEqual(coverage['pending_handoffs'], [
            {'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']},
            {'scene': 'I', 'positions': [2, 3], 'roles': ['乙', '丙']}])
        self.call(self.office.url, 'POST', '/review',
                  {'request_id': 'tail', 'page': self.page['page'], 'positions': [2, 3]})
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['pending_lines'],
                         [{'scene': 'I', 'position': 1, 'role': '甲'}])
        self.assertEqual(coverage['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])
        self.call(self.office.url, 'POST', '/review',
                  {'request_id': 'pair', 'page': self.page['page'], 'positions': [1, 2]})
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['pending_lines'], [])
        self.assertEqual(coverage['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']}])

    def test_ordinary_receipt_source_stays_on_the_fixed_page(self):
        receipt = self.call(self.office.url, 'POST', '/review',
                            {'request_id': 'streak', 'page': self.page['page'],
                             'positions': [1, 2]})
        self.assertEqual(receipt['current'], {'scene': 'I', 'positions': [1, 2]})
        self.assertEqual(receipt['revision'], 1)
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': 1, 'actions': [
                      {'op': 'insert', 'scene': 'I', 'at': 1, 'role': '丙', 'text': '灯亮'}]})
        coverage = self.call(self.office.url, 'GET', '/coverage/evening')
        self.assertEqual(coverage['revision'], 1)
        self.assertEqual(coverage['effective_requests'], ['streak'])
        self.assertEqual(coverage['pending_handoffs'],
                         [{'scene': 'I', 'positions': [1, 2], 'roles': ['甲', '乙']},
                          {'scene': 'I', 'positions': [2, 3], 'roles': ['乙', '丙']}])


class CastEditionSurvivalTests(unittest.TestCase):
    """Reconciling pins the fixed page edition even after later publications and restarts."""

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.site = self.enterContext(Process(self.root / 'site.sqlite3', 'site'))
        self.office = self.enterContext(Process(self.root / 'office.sqlite3', 'office', self.site.url))
        self.call(self.office.url, 'POST', '/import', SAMPLE['import'])
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        self.page = self.call(self.office.url, 'POST', '/issue', SAMPLE['issue'])
        self.call(self.office.url, 'POST', '/casts',
                  {'request_id': 'cast-opening', 'round': 'evening',
                   'page': self.page['page'], 'positions': [1, 2],
                   'cue_actor': 'actor-a', 'original_actor': 'actor-b',
                   'standby_actor': 'actor-c'})

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def test_delete_next_revision_then_restart_keeps_the_signed_edition(self):
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': 1, 'actions': [
                      {'op': 'delete', 'scene': 'I', 'start': 2, 'count': 1}]})
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-1', 'actor': 'actor-b', 'cue_id': 'cue-1'})
        self.call(self.office.url, 'POST', '/casts/1/reconcile',
                  {'request_id': 'reconcile-1', 'cue_id': 'cue-1', 'reply_id': 'reply-1'})
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'}),
                         {'status': 'closed', 'book': 1, 'revision': 1})
        self.site.restart()
        self.office.restart()
        book = self.call(self.office.url, 'GET', '/books/1')
        self.assertEqual(book['edition']['revision'], 1)
        self.assertEqual([line['text'] for line in book['edition']['scenes'][0]['lines']],
                         ['进门', '停步'])
        self.assertEqual(book['cast']['cue']['actor'], 'actor-a')
        self.assertEqual(book['cast']['reply']['actor'], 'actor-b')
        self.assertEqual(book['cast']['source']['revision'], 1)

    def test_registration_refused_after_signing(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-1', 'actor': 'actor-b', 'cue_id': 'cue-1'})
        self.call(self.office.url, 'POST', '/casts/1/reconcile',
                  {'request_id': 'reconcile-1', 'cue_id': 'cue-1', 'reply_id': 'reply-1'})
        self.assertEqual(self.call(self.office.url, 'POST', '/close', {'round': 'evening'})['status'],
                         'closed')
        self.call(self.office.url, 'POST', '/casts',
                  {'request_id': 'cast-late', 'round': 'evening', 'page': self.page['page'],
                   'positions': [1, 2], 'cue_actor': 'actor-a',
                   'original_actor': 'actor-b', 'standby_actor': 'actor-c'}, status=409)


class CastStateTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.site = self.enterContext(Process(self.root / 'site.sqlite3', 'site'))
        self.office = self.enterContext(Process(self.root / 'office.sqlite3', 'office', self.site.url))
        self.call(self.office.url, 'POST', '/import', SAMPLE['import'])
        self.call(self.office.url, 'POST', '/publish',
                  {'script': SCRIPT, 'base': None, 'actions': []})
        self.call(self.office.url, 'POST', '/issue', SAMPLE['issue'])
        self.call(self.office.url, 'POST', '/casts',
                  {'request_id': 'cast-opening', 'round': 'evening', 'page': 1,
                   'positions': [1, 2], 'cue_actor': 'actor-a',
                   'original_actor': 'actor-b', 'standby_actor': 'actor-c'})

    def call(self, url, method, path, body=None, *, status=200):
        actual, document = call(url, method, path, body)
        self.assertEqual(actual, status, document)
        return document

    def test_replacement_status_vocabulary(self):
        self.assertEqual(self.call(self.office.url, 'GET', '/casts/1')['replacement'], 'none')
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.call(self.office.url, 'POST', '/casts/1/replace', {'request_id': 'replace-1'})
        self.assertEqual(self.call(self.office.url, 'GET', '/casts/1')['replacement'], 'replaced')
        site = self.call(self.site.url, 'GET', '/site-casts/1')
        self.assertTrue(site['replaced'])
        self.assertFalse(site['paused'])

    def test_replace_before_cue_stays_pending(self):
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}, status=202),
                         {'cast': '1', 'status': 'pending'})
        self.assertEqual(self.call(self.office.url, 'GET', '/casts/1')['replacement'], 'pending')
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/replace',
                                   {'request_id': 'replace-1'}),
                         {'cast': '1', 'actor': 'actor-c'})
        self.assertEqual(self.call(self.office.url, 'GET', '/casts/1')['replacement'], 'replaced')

    def test_reconcile_replays_same_pair(self):
        self.call(self.site.url, 'POST', '/site-casts/1/cue',
                  {'request_id': 'cue-1', 'actor': 'actor-a'})
        self.call(self.site.url, 'POST', '/site-casts/1/reply',
                  {'request_id': 'reply-1', 'actor': 'actor-b', 'cue_id': 'cue-1'})
        first = self.call(self.office.url, 'POST', '/casts/1/reconcile',
                          {'request_id': 'reconcile-1', 'cue_id': 'cue-1', 'reply_id': 'reply-1'})
        self.assertEqual(self.call(self.office.url, 'POST', '/casts/1/reconcile',
                                   {'request_id': 'reconcile-1', 'cue_id': 'cue-1',
                                    'reply_id': 'reply-1'}), first)
        self.call(self.office.url, 'POST', '/casts/1/reconcile',
                  {'request_id': 'reconcile-1', 'cue_id': 'cue-1', 'reply_id': 'other'}, status=409)


class CastSampleTests(unittest.TestCase):
    """The shipped samples/cast.json registers as written (its cast object omits page)."""

    def test_sample_registration(self):
        import json
        sample = json.loads((Path(__file__).resolve().parents[1] / 'samples' / 'cast.json')
                            .read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with Process(root / 'site.sqlite3', 'site') as site:
                with Process(root / 'office.sqlite3', 'office', site.url) as office:
                    assert call(office.url, 'POST', '/import', sample['import'])[0] == 200
                    assert call(office.url, 'POST', '/publish',
                                {'script': 'cast-night', 'base': None, 'actions': []})[0] == 200
                    assert call(office.url, 'POST', '/issue', sample['issue'])[0] == 200
                    status, document = call(office.url, 'POST', '/casts', sample['cast'])
                    self.assertEqual(status, 200, document)
                    self.assertEqual(document['source']['page'], 1)
                    self.assertEqual(document['source']['positions'], [1, 2])
