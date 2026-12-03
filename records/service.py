import argparse
import json
import os
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from catalog.intake import import_script
from catalog.roles import initialize_roles
from catalog.scenes import fields, identifier, positive_integer
from catalog.store import Problem, connect_database, ensure_catalog_schema, json_text, transaction
from edition.change_log import ensure_change_log_schema, read_revision_batches
from edition.changes import parse_edit_batch
from edition.publish import publish_initial_revision, publish_revision
from edition.revisions import ensure_revision_schema, get_current_revision, get_revision
from pages.issue import ensure_page_schema, issue_page
from pages.lookup import get_issued_page
from pages.rounds import ensure_round_schema
from records.close import close_round
from records.retrieve import retrieve_book
from records.snapshot import ensure_book_schema
from review.coverage import get_round_coverage
from review.receipts import ensure_receipt_schema, get_receipt, submit_review
from review.selection import parse_selection

from casting import api as casting_api
from casting import office as casting_office
from casting import site as casting_site
from casting.link import link_for
from casting.result import Pending


def initialize_database(path, side='office'):
    with closing(connect_database(path)) as db, transaction(db):
        ensure_catalog_schema(db)
        ensure_revision_schema(db)
        ensure_change_log_schema(db)
        ensure_round_schema(db)
        ensure_page_schema(db)
        ensure_receipt_schema(db)
        ensure_book_schema(db)
        initialize_roles(db)
        casting_office.initialize(db)
        casting_site.initialize(db)


def _post(db, path, request):
    match path:
        case '/import':
            return import_script(db, request)
        case '/publish':
            fields(request, ('script', 'base', 'actions'))
            script = identifier(request['script'])
            actions = parse_edit_batch(request['actions'])
            if request['base'] is None:
                if actions:
                    raise Problem(400, 'invalid_edit', 'the first publication uses the imported script')
                return publish_initial_revision(db, script)
            return publish_revision(db, script, positive_integer(request['base']), actions)
        case '/issue':
            fields(request, ('round', 'script', 'revision', 'scene'))
            return issue_page(db, identifier(request['round']), identifier(request['script']),
                              positive_integer(request['revision']), identifier(request['scene'])).document()
        case '/review':
            fields(request, ('request_id', 'page', 'positions'))
            return submit_review(db, identifier(request['request_id']), positive_integer(request['page']),
                                 parse_selection(request['positions'])).document()
        case '/close':
            fields(request, ('round',))
            return close_round(db, identifier(request['round']))
        case _:
            return casting_api.post(db, path, request, _link(db))


def _link(db):
    return link_for(db, os.environ.get('CAST_SITE_URL', ''))


def _url_number(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise ValueError('expected a decimal resource number')
    return positive_integer(int(value))


def _get(db, path):
    parts = [unquote(part, errors='strict') for part in path.removeprefix('/').split('/')]
    match parts:
        case ['revisions', script, 'current']:
            return get_current_revision(db, identifier(script)).document()
        case ['revisions', script, revision]:
            return get_revision(db, identifier(script), _url_number(revision)).document()
        case ['history', script]:
            script = identifier(script)
            return {'script': script, 'batches': read_revision_batches(db, script)}
        case ['pages', page]:
            return get_issued_page(db, _url_number(page)).document()
        case ['receipts', request_id]:
            return get_receipt(db, identifier(request_id)).document()
        case ['coverage', round_id]:
            return get_round_coverage(db, identifier(round_id)).document()
        case ['books', book]:
            return retrieve_book(db, _url_number(book))
        case _:
            return casting_api.get(db, path)


def _json_object(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError('duplicate JSON field')
        document[key] = value
    return document


def _invalid_constant(value):
    raise ValueError('invalid JSON constant: ' + value)


class _RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _body(self):
        length = self.headers.get('Content-Length', '')
        if (self.headers.get('Transfer-Encoding') or not length.isascii()
                or not length.isdecimal() or len(length) > 7):
            raise ValueError('expected a bounded JSON request with Content-Length')
        size = int(length)
        if not 0 < size <= 1_048_576:
            raise ValueError('request body must be between 1 byte and 1 MiB')
        return json.loads(self.rfile.read(size).decode('utf-8'),
                          object_pairs_hook=_json_object, parse_constant=_invalid_constant)

    def _respond(self, status, document):
        payload = json_text(document).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _dispatch(self, *, post):
        try:
            address = urlsplit(self.path)
            if address.query or address.fragment:
                raise ValueError('this API accepts parameters in paths and JSON bodies')
            path = address.path
            with closing(connect_database(self.server.database)) as db:
                document = _post(db, path, self._body()) if post else _get(db, path)
        except Problem as error:
            self._respond(error.status, {'error': error.code, 'message': str(error)})
        except (ValueError, RecursionError) as error:
            self._respond(400, {'error': 'invalid_request', 'message': str(error)})
        except sqlite3.Error:
            self._respond(500, {'error': 'storage_error', 'message': 'storage operation failed'})
        else:
            if isinstance(document, Pending):
                self._respond(202, document.document)
            else:
                self._respond(200, document)

    def do_POST(self):
        self._dispatch(post=True)

    def do_GET(self):
        self._dispatch(post=False)


def create_server(path, *, port=8765):
    side = os.environ.get('CAST_SIDE', 'office')
    if side not in ('office', 'site'):
        raise ValueError('CAST_SIDE must be office or site')
    initialize_database(path, side)
    server = ThreadingHTTPServer(('127.0.0.1', port), _RequestHandler)
    server.database = path
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the Qinghuai rehearsal HTTP service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    with create_server(args.db, port=args.port) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
