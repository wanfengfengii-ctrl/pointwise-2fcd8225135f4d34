import json
import sqlite3
from contextlib import contextmanager

from catalog.scenes import SourceLine, SourceScene


class Problem(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def connect_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def json_text(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def ensure_catalog_schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS role (role TEXT PRIMARY KEY)')
    db.execute('CREATE TABLE IF NOT EXISTS catalog_setting (name TEXT PRIMARY KEY)')
    db.execute('''CREATE TABLE IF NOT EXISTS script (
        script TEXT PRIMARY KEY, import_parameters TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS source_scene (
        script TEXT NOT NULL REFERENCES script(script), scene TEXT NOT NULL,
        ordinal INTEGER NOT NULL,
        PRIMARY KEY (script, scene), UNIQUE (script, ordinal)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS source_line (
        script TEXT NOT NULL, scene TEXT NOT NULL, position INTEGER NOT NULL,
        role TEXT NOT NULL REFERENCES role(role), text TEXT NOT NULL,
        PRIMARY KEY (script, scene, position),
        FOREIGN KEY (script, scene) REFERENCES source_scene(script, scene)
    )''')


def get_import(db, script):
    row = db.execute('SELECT import_parameters FROM script WHERE script = ?', (script,)).fetchone()
    return None if row is None else row[0]


def save_import(db, script, parameters, scenes):
    db.execute('INSERT INTO script VALUES (?, ?)', (script, parameters))
    for ordinal, scene in enumerate(scenes, 1):
        db.execute('INSERT INTO source_scene VALUES (?, ?, ?)', (script, scene.scene, ordinal))
        db.executemany('INSERT INTO source_line VALUES (?, ?, ?, ?, ?)', (
            (script, scene.scene, position, line.role, line.text)
            for position, line in enumerate(scene.lines, 1)
        ))


def load_script(db, script):
    if get_import(db, script) is None:
        raise Problem(404, 'unknown_script', 'script has not been imported')
    scenes = []
    for (scene,) in db.execute('SELECT scene FROM source_scene WHERE script = ? ORDER BY ordinal', (script,)):
        lines = db.execute('''SELECT role, text FROM source_line
            WHERE script = ? AND scene = ? ORDER BY position''', (script, scene))
        scenes.append(SourceScene(scene, tuple(SourceLine(*row) for row in lines)))
    return tuple(scenes)


def load_role_ids(db):
    return {row[0] for row in db.execute('SELECT role FROM role')}


def roles_initialized(db):
    return db.execute("SELECT 1 FROM catalog_setting WHERE name = 'roles_initialized'").fetchone() is not None


def record_initial_roles(db, roles):
    db.executemany('INSERT OR IGNORE INTO role VALUES (?)', ((role,) for role in roles))
    db.execute("INSERT INTO catalog_setting VALUES ('roles_initialized')")
