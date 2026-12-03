from dataclasses import dataclass

from catalog.store import Problem
from edition.occurrences import Occurrence, OccurrencePosition


@dataclass(frozen=True)
class PublishedScene:
    scene: str
    lines: tuple[OccurrencePosition, ...]

    def document(self):
        return {'scene': self.scene, 'lines': [line.line_document() for line in self.lines]}


@dataclass(frozen=True)
class Revision:
    script: str
    revision: int
    scenes: tuple[PublishedScene, ...]

    def document(self):
        return {'script': self.script, 'revision': self.revision,
                'scenes': [scene.document() for scene in self.scenes]}


def ensure_revision_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS revision (
        script TEXT NOT NULL REFERENCES script(script), revision INTEGER NOT NULL,
        PRIMARY KEY (script, revision)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS current_revision (
        script TEXT PRIMARY KEY, revision INTEGER NOT NULL,
        FOREIGN KEY (script, revision) REFERENCES revision(script, revision)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS published_scene (
        script TEXT NOT NULL, revision INTEGER NOT NULL, scene TEXT NOT NULL, ordinal INTEGER NOT NULL,
        PRIMARY KEY (script, revision, scene), UNIQUE (script, revision, ordinal),
        FOREIGN KEY (script, revision) REFERENCES revision(script, revision)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS published_line (
        script TEXT NOT NULL, revision INTEGER NOT NULL, scene TEXT NOT NULL, position INTEGER NOT NULL,
        identity TEXT NOT NULL, role TEXT NOT NULL REFERENCES role(role), text TEXT NOT NULL,
        PRIMARY KEY (script, revision, scene, position), UNIQUE (script, revision, identity),
        FOREIGN KEY (script, revision, scene) REFERENCES published_scene(script, revision, scene)
    )''')


def _require_revision(db, script, revision):
    if db.execute('SELECT 1 FROM revision WHERE script = ? AND revision = ?', (script, revision)).fetchone() is None:
        raise Problem(404, 'unknown_revision', 'published revision was not found')


def load_published_scene(db, script, revision, scene):
    key = (script, revision, scene)
    if db.execute('''SELECT 1 FROM published_scene
            WHERE script = ? AND revision = ? AND scene = ?''', key).fetchone() is None:
        _require_revision(db, script, revision)
        raise Problem(404, 'unknown_scene', 'scene was not found in the published revision')
    rows = db.execute('''SELECT position, identity, role, text FROM published_line
        WHERE script = ? AND revision = ? AND scene = ? ORDER BY position''', key)
    return PublishedScene(scene, tuple(OccurrencePosition(scene, position, Occurrence(identity, role, text))
                                      for position, identity, role, text in rows))


def get_revision(db, script, revision):
    _require_revision(db, script, revision)
    rows = db.execute('''SELECT scene FROM published_scene
        WHERE script = ? AND revision = ? ORDER BY ordinal''', (script, revision))
    return Revision(script, revision, tuple(load_published_scene(db, script, revision, scene)
                                             for (scene,) in rows))


def get_current_revision(db, script):
    row = db.execute('SELECT revision FROM current_revision WHERE script = ?', (script,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_revision', 'script has no published revision')
    return get_revision(db, script, row[0])


def save_revision(db, revision):
    key = (revision.script, revision.revision)
    db.execute('INSERT INTO revision VALUES (?, ?)', key)
    for ordinal, scene in enumerate(revision.scenes, 1):
        db.execute('INSERT INTO published_scene VALUES (?, ?, ?, ?)', (*key, scene.scene, ordinal))
        db.executemany('INSERT INTO published_line VALUES (?, ?, ?, ?, ?, ?, ?)', (
            (*key, scene.scene, line.position, line.occurrence.identity, line.occurrence.role, line.occurrence.text)
            for line in scene.lines
        ))


def set_current_revision(db, script, revision):
    db.execute('''INSERT INTO current_revision VALUES (?, ?)
        ON CONFLICT(script) DO UPDATE SET revision = excluded.revision''', (script, revision))


def resolve_source_positions(db, script, source_revision, source_scene, positions, target):
    if target.script != script:
        raise ValueError('source and target must belong to the same script')
    source = load_published_scene(db, script, source_revision, source_scene)
    origin = {line.position: line.occurrence.identity for line in source.lines}
    current = {line.occurrence.identity: line for scene in target.scenes for line in scene.lines}
    return tuple(current.get(origin[position]) for position in positions)
