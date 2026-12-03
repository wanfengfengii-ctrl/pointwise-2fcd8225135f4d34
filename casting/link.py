"""HTTP link between the office and the rehearsal site."""

import json
from http.client import HTTPConnection
from urllib.parse import quote, urlsplit

from catalog.store import Problem
from casting.result import Pending


class LinkDown(Exception):
    """The site could not be reached or did not answer conclusively."""


class LocalLink:
    """Single-process fallback: both sides live in the same database."""

    def __init__(self, db):
        self.db = db

    def page(self, page_id):
        from catalog.store import transaction
        from pages.lookup import get_issued_page

        with transaction(self.db, write=False):
            return get_issued_page(self.db, page_id).document()

    def install(self, document):
        from casting import site

        return site.install(self.db, document)

    def replace(self, cast, request_id):
        from casting import site

        return site.replace(self.db, cast, request_id)

    def state(self, cast):
        from casting import site

        return site.state(self.db, cast)

    def reconcile(self, cast, request_id, cue_id, reply_id):
        from casting import site

        return site.accept_reconcile(self.db, cast, request_id, cue_id, reply_id)


class RemoteLink:
    def __init__(self, url):
        self.url = url

    def _call(self, method, path, body=None):
        address = urlsplit(self.url)
        connection = HTTPConnection(address.hostname, address.port, timeout=10)
        try:
            payload = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers = {'Content-Type': 'application/json'}
            if payload is not None:
                headers['Content-Length'] = str(len(payload))
            connection.request(method, path, payload, headers)
            with connection.getresponse() as response:
                return response.status, response.read()
        except (OSError, ValueError) as error:
            raise LinkDown(str(error)) from error
        finally:
            connection.close()

    def _json(self, method, path, body=None):
        status, data = self._call(method, path, body)
        try:
            return status, json.loads(data.decode('utf-8'))
        except ValueError as error:
            raise LinkDown('the site returned no JSON document') from error

    def page(self, page_id):
        status, answer = self._json('GET', f'/pages/{page_id}')
        if status == 200:
            return answer
        if status == 404:
            raise Problem(404, 'unknown_page', 'issued page was not found')
        raise LinkDown(answer.get('message', 'the site could not read the page'))

    def install(self, document):
        status, answer = self._json('POST', '/site-installs', document)
        if status == 200:
            return answer
        if status == 409:
            raise Problem(409, answer.get('error', 'cast_conflict'),
                          answer.get('message', 'the site refused the ticket'))
        raise LinkDown(answer.get('message', 'the site did not install the ticket'))

    def replace(self, cast, request_id):
        status, answer = self._json(
            'POST', f'/site-casts/{quote(cast, safe="")}/replace',
            {'request_id': request_id})
        if status == 200:
            return answer
        if status == 202:
            return Pending(answer)
        if status == 409:
            raise Problem(409, answer.get('error', 'cast_conflict'),
                          answer.get('message', 'the site refused the replacement'))
        raise LinkDown(answer.get('message', 'the site did not answer conclusively'))

    def state(self, cast):
        status, answer = self._json('GET', f'/site-casts/{quote(cast, safe="")}')
        if status == 404:
            raise LinkDown('the site does not know this ticket')
        if status != 200:
            raise LinkDown(answer.get('message', 'the site did not answer'))
        return answer

    def reconcile(self, cast, request_id, cue_id, reply_id):
        status, answer = self._json(
            'POST', f'/site-casts/{quote(cast, safe="")}/reconcile',
            {'request_id': request_id, 'cue_id': cue_id, 'reply_id': reply_id})
        if status == 200:
            return answer
        if status == 202:
            return Pending(answer)
        if status == 409:
            raise Problem(409, answer.get('error', 'cast_conflict'),
                          answer.get('message', 'the site refused the pair'))
        if status == 404:
            raise Problem(404, answer.get('error', 'unknown_record'),
                          answer.get('message', 'the referenced record was not found'))
        raise LinkDown(answer.get('message', 'the site did not confirm the pair'))


def link_for(db, site_url):
    return RemoteLink(site_url) if site_url else LocalLink(db)
