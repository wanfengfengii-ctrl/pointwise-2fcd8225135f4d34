import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from records.service import create_server


class LocalService:
    def __init__(self, database):
        self.database = database
        self.server = None
        self.worker = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.stop()

    def start(self):
        self.server = create_server(self.database, port=0)
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.worker.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.worker.join()
            self.server = None
            self.worker = None

    def restart(self):
        self.stop()
        self.start()

    def request(self, method, path, body=None):
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        request = Request(f'http://127.0.0.1:{self.server.server_port}{path}', method=method,
                          headers={'Content-Type': 'application/json'}, data=payload)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)


def line(role, text):
    return {'role': role, 'text': text}


def scene(name, *lines):
    return {'scene': name, 'lines': list(lines)}


def transfer(op, scene_id, start, count, target, at):
    return {'op': op, 'scene': scene_id, 'start': start, 'count': count, 'target': target, 'at': at}


def delete(scene_id, start, count=1):
    return {'op': 'delete', 'scene': scene_id, 'start': start, 'count': count}


def insert(scene_id, at, role, text):
    return {'op': 'insert', 'scene': scene_id, 'at': at, 'role': role, 'text': text}


class HTTPCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.app = self.enterContext(LocalService(Path(directory) / 'rehearsal.sqlite3'))

    def call(self, method, path, body=None, *, status=200, error=None):
        actual_status, document = self.app.request(method, path, body)
        self.assertEqual(actual_status, status, document)
        if error is not None:
            self.assertEqual(document['error'], error)
        return document

    def get(self, path, **expected):
        return self.call('GET', path, **expected)

    def post(self, path, body, **expected):
        return self.call('POST', path, body, **expected)

    def publish(self, base, actions, *, script='play', **expected):
        return self.post('/publish', {'script': script, 'base': base, 'actions': actions}, **expected)

    def issue(self, *, round_id='table', script='play', revision=1, scene_id='I', **expected):
        return self.post('/issue', {'round': round_id, 'script': script, 'revision': revision,
                                    'scene': scene_id}, **expected)

    def seed(self, *, script='play', scenes=None):
        if scenes is None:
            scenes = [scene('I', line('甲', '进门'), line('乙', '停步')), scene('II')]
        self.post('/import', {'script': script, 'scenes': scenes})
        self.assertEqual(self.publish(None, [], script=script), {'script': script, 'revision': 1})

    def review(self, request_id, page, positions, **expected):
        return self.post('/review', {'request_id': request_id, 'page': page, 'positions': positions}, **expected)

    def coverage(self, round_id='table'):
        return self.get('/coverage/' + round_id)

    def close(self, round_id='table'):
        return self.post('/close', {'round': round_id})

    def pending(self, round_id='table'):
        report = self.coverage(round_id)
        return ([(line['scene'], line['position']) for line in report['pending_lines']],
                [(edge['scene'], *edge['positions']) for edge in report['pending_handoffs']])
