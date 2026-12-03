from dataclasses import dataclass

from catalog.store import json_text, transaction
from edition.revisions import load_published_scene
from pages.layout import PageLayout, build_page_layout
from pages.rounds import get_or_open_round


@dataclass(frozen=True)
class IssuedPage:
    page: int
    round_id: str
    script: str
    revision: int
    layout: PageLayout

    def document(self):
        return {'page': self.page, 'round': self.round_id, 'script': self.script,
                'revision': self.revision, 'scene': self.layout.scene, 'lines': self.layout.document()}


def ensure_page_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS issued_page (
        page INTEGER PRIMARY KEY, round_id TEXT NOT NULL REFERENCES rehearsal_round(round_id),
        script TEXT NOT NULL, revision INTEGER NOT NULL, scene TEXT NOT NULL, lines TEXT NOT NULL,
        FOREIGN KEY (script, revision, scene) REFERENCES published_scene(script, revision, scene)
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS issued_page_by_round ON issued_page(round_id, page)')


def issue_page(db, round_id, script, revision, scene):
    with transaction(db):
        published = load_published_scene(db, script, revision, scene)
        rehearsal = get_or_open_round(db, round_id, script)
        layout = build_page_layout(published)
        row = db.execute('''INSERT INTO issued_page(round_id, script, revision, scene, lines)
            VALUES (?, ?, ?, ?, ?)''', (rehearsal.round_id, script, revision, scene, json_text(layout.document())))
        return IssuedPage(row.lastrowid, rehearsal.round_id, script, revision, layout)
