from dataclasses import dataclass

from catalog.store import json_text
from pages.lookup import list_round_pages
from records.readiness import CloseReadiness


@dataclass(frozen=True)
class RehearsalBook:
    round_id: str
    script: str
    revision: int
    edition: dict
    pages: tuple[dict, ...]
    reviews: tuple[dict, ...]
    cast: dict | None = None

    def document(self):
        document = {'round': self.round_id, 'edition': self.edition,
                    'pages': list(self.pages), 'reviews': list(self.reviews)}
        if self.cast is not None:
            document['cast'] = self.cast
        return document


def ensure_book_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rehearsal_book (
        book INTEGER PRIMARY KEY, round_id TEXT NOT NULL REFERENCES rehearsal_round(round_id),
        script TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
        FOREIGN KEY (script, revision) REFERENCES revision(script, revision)
    )''')


def build_book_snapshot(db, readiness: CloseReadiness):
    coverage = readiness.coverage
    revision = coverage.revision
    round_id = coverage.rehearsal.round_id
    pages = tuple(page.document() for page in list_round_pages(db, round_id))
    reviews = tuple({'receipt': receipt.document(), 'current': assessment.location_document()}
                    for receipt, assessment in coverage.evidence.effective)
    cast = None
    if coverage.caster is not None:
        ticket = coverage.caster.ticket
        cast = {'cast': ticket.cast, 'policy': ticket.policy,
                'source': ticket.source.document(),
                'cue': coverage.caster.cue, 'reply': coverage.caster.reply}
    return RehearsalBook(round_id, revision.script, revision.revision, revision.document(),
                         pages, reviews, cast)


def save_book_snapshot(db, book):
    row = db.execute('''INSERT INTO rehearsal_book(round_id, script, revision, payload)
        VALUES (?, ?, ?, ?)''', (book.round_id, book.script, book.revision, json_text(book.document())))
    return row.lastrowid
