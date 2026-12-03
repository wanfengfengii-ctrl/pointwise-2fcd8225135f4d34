from catalog.store import transaction
from records.readiness import check_readiness
from records.snapshot import build_book_snapshot, save_book_snapshot


def close_round(db, round_id):
    with transaction(db):
        readiness = check_readiness(db, round_id)
        if not readiness.ready:
            return readiness.pending_document()
        book = build_book_snapshot(db, readiness)
        number = save_book_snapshot(db, book)
        return {'status': 'closed', 'book': number, 'revision': book.revision}
