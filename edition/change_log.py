import json

from catalog.store import Problem, get_import, json_text


def ensure_change_log_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS published_batch (
        script TEXT NOT NULL, revision INTEGER NOT NULL, base INTEGER, actions TEXT NOT NULL,
        PRIMARY KEY (script, revision),
        FOREIGN KEY (script, revision) REFERENCES revision(script, revision),
        FOREIGN KEY (script, base) REFERENCES revision(script, revision)
    )''')


def append_published_batch(db, script, revision, base, actions):
    db.execute('INSERT INTO published_batch VALUES (?, ?, ?, ?)',
               (script, revision, base, json_text([action.document() for action in actions])))


def read_revision_batches(db, script):
    if get_import(db, script) is None:
        raise Problem(404, 'unknown_script', 'script has not been imported')
    rows = db.execute('''SELECT revision, base, actions FROM published_batch
        WHERE script = ? ORDER BY revision''', (script,))
    return [{'revision': revision, 'base': base, 'actions': json.loads(actions)}
            for revision, base, actions in rows]
