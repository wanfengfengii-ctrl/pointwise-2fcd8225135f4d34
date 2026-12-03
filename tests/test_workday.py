import argparse
import json
import tempfile
import unittest
from pathlib import Path

from tests.support import LocalService


SAMPLE_DIRECTORY = Path(__file__).resolve().parents[1] / 'samples'


def run_workday(app, assertions, *, emit=False):
    input_document = json.loads((SAMPLE_DIRECTORY / 'workday.json').read_text(encoding='utf-8'))
    expected = json.loads((SAMPLE_DIRECTORY / 'workday_expected.json').read_text(encoding='utf-8'))
    actual = {}
    for step in input_document['steps']:
        step_id = step['id']
        if step_id == 'restart':
            app.restart()
            continue
        status, result = app.request(step['method'], step['path'], step.get('body'))
        assertions.assertEqual(status, 200, (step_id, result))
        assertions.assertIn(step_id, expected)
        observed = {key: result[key] for key in expected[step_id]}
        assertions.assertEqual(observed, expected[step_id], step_id)
        actual[step_id] = result
    assertions.assertEqual(set(actual), set(expected))
    book = actual['book']
    assertions.assertEqual(book['pages'], [actual['old_page'], actual['new_page']])
    assertions.assertEqual(book['reviews'], [
        {'receipt': actual[review], 'current': actual[review]['current']}
        for review in ('moved_review', 'first_single', 'second_single', 'new_streak')
    ])
    assertions.assertEqual(actual['replayed_review'], actual['moved_review'])
    assertions.assertEqual(actual['recovered_page'], actual['old_page'])
    assertions.assertEqual(actual['recovered_receipt'], actual['moved_review'])
    if emit:
        cases = (
            ('v5', ('publish_edit', 'moved_review'), 'moved_review', 'moved_pending',
             ['edition/changes.py', 'edition/revisions.py', 'review/applicability.py', 'review/coverage.py'],
             'Trace the two original lines into II and leave both fresh copies and their transition in I pending.'),
            ('v8', ('first_single', 'second_single', 'pending_close', 'new_streak', 'sealed', 'later_publish', 'restart'),
             'pending_close', 'book', ['review/evidence.py', 'records/close.py', 'records/snapshot.py', 'records/retrieve.py'],
             'Two single checks leave I:1→2 uncovered. After the streak, the signed edition remains R2 after R3 and restart.'),
        )
        for case_id, inputs, upstream, downstream, paths, oracle in cases:
            evidence = {
                'case_id': case_id,
                'input': [step for step in input_document['steps'] if step['id'] in inputs],
                'expected': expected[upstream],
                'actual': {key: actual[upstream][key] for key in expected[upstream]},
                'downstream_expected': expected[downstream],
                'downstream_actual': {key: actual[downstream][key] for key in expected[downstream]},
                'code_paths': paths,
                'oracle': oracle,
            }
            print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))
        print(f"Rehearsal book {book['book']} retains edition {book['edition']['revision']}, "
              f"{len(book['pages'])} issued pages, and {len(book['reviews'])} effective reviews.")


class WorkdayTests(unittest.TestCase):
    def test_full_http_workday(self):
        with tempfile.TemporaryDirectory() as directory, LocalService(Path(directory) / 'workday.sqlite3') as app:
            run_workday(app, self)


def main():
    parser = argparse.ArgumentParser(description='Run the reproducible HTTP workday')
    parser.add_argument('--demo', required=True, action='store_true')
    parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, LocalService(Path(directory) / 'workday.sqlite3') as app:
        run_workday(app, unittest.TestCase(), emit=True)


if __name__ == '__main__':
    main()
