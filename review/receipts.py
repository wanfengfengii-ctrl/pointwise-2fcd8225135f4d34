import json
from dataclasses import dataclass

from catalog.store import Problem, json_text, transaction
from edition.revisions import get_current_revision
from review.applicability import assess_selection
from review.selection import PageSelection, resolve_page_selection


@dataclass(frozen=True)
class ReviewReceipt:
    request_id: str
    source: PageSelection
    revision: int
    applicable: bool
    current_scene: str | None
    current_positions: tuple[int, ...]

    def document(self):
        current = None
        if self.applicable:
            current = {'scene': self.current_scene, 'positions': list(self.current_positions)}
        return {'request_id': self.request_id, 'source': self.source.document(),
                'revision': self.revision, 'applicable': self.applicable, 'current': current}


def ensure_receipt_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS review_receipt (
        seq INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
        round_id TEXT NOT NULL REFERENCES rehearsal_round(round_id),
        page INTEGER NOT NULL REFERENCES issued_page(page), payload TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS receipt_by_round ON review_receipt(round_id, seq)')


def _restore_receipt(payload):
    document = json.loads(payload)
    source = document['source']
    selection = PageSelection(source['page'], source['round'], source['script'], source['revision'],
                              source['scene'], tuple(source['positions']))
    current = document['current']
    return ReviewReceipt(document['request_id'], selection, document['revision'], document['applicable'],
                         current['scene'] if current else None, tuple(current['positions']) if current else ())


def _find_receipt(db, request_id):
    row = db.execute('SELECT payload FROM review_receipt WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else _restore_receipt(row[0])


def _cast_target(db, round_id, script):
    """A cast round judges ordinary reviews against the fixed registered edition."""
    from casting.store import find_ticket_by_round
    from edition.revisions import get_revision

    ticket = find_ticket_by_round(db, round_id)
    if ticket is None or ticket.source.script != script:
        return None
    return get_revision(db, ticket.source.script, ticket.source.revision)


def submit_review(db, request_id, page, positions):
    with transaction(db):
        previous = _find_receipt(db, request_id)
        if previous is not None:
            if (page, positions) != (previous.source.page, previous.source.positions):
                raise Problem(409, 'review_conflict', 'request number already has a different selection')
            return previous
        source = resolve_page_selection(db, page, positions)
        target = _cast_target(db, source.round_id, source.script)
        if target is None:
            current = get_current_revision(db, source.script)
            target_revision = current.revision
        else:
            current = target
            target_revision = target.revision
        assessment = assess_selection(db, source, current)
        location = assessment.location_document()
        receipt = ReviewReceipt(request_id, source, target_revision, assessment.applicable,
                                location['scene'] if location else None,
                                tuple(location['positions']) if location else ())
        db.execute('''INSERT INTO review_receipt(request_id, round_id, page, payload)
            VALUES (?, ?, ?, ?)''', (request_id, source.round_id, page, json_text(receipt.document())))
        return receipt


def get_receipt(db, request_id):
    receipt = _find_receipt(db, request_id)
    if receipt is None:
        raise Problem(404, 'unknown_receipt', 'review receipt was not found')
    return receipt


def list_round_receipts(db, round_id):
    rows = db.execute('SELECT payload FROM review_receipt WHERE round_id = ? ORDER BY seq', (round_id,))
    return tuple(_restore_receipt(payload) for (payload,) in rows)
