import json

from catalog.store import Problem


def retrieve_book(db, book):
    row = db.execute('SELECT payload FROM rehearsal_book WHERE book = ?', (book,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_book', 'rehearsal book was not found')
    return {'book': book, **json.loads(row[0])}


def find_round_book(db, round_id):
    row = db.execute('SELECT book FROM rehearsal_book WHERE round_id = ?', (round_id,)).fetchone()
    return None if row is None else row[0]
