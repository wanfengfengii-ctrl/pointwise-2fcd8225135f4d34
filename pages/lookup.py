import json

from catalog.store import Problem
from pages.issue import IssuedPage
from pages.layout import PageLayout, PageLine


def _restore_page(row):
    page, round_id, script, revision, scene, lines = row
    layout = PageLayout(scene, tuple(PageLine(**line) for line in json.loads(lines)))
    return IssuedPage(page, round_id, script, revision, layout)


def get_issued_page(db, page):
    row = db.execute('''SELECT page, round_id, script, revision, scene, lines
        FROM issued_page WHERE page = ?''', (page,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_page', 'issued page was not found')
    return _restore_page(row)


def list_round_pages(db, round_id):
    rows = db.execute('''SELECT page, round_id, script, revision, scene, lines
        FROM issued_page WHERE round_id = ? ORDER BY page''', (round_id,))
    return tuple(_restore_page(row) for row in rows)
