from itertools import count

from catalog.store import Problem, load_script, transaction
from edition.change_log import append_published_batch
from edition.changes import apply_edit_batch
from edition.occurrences import create_occurrence, number_scene
from edition.revisions import PublishedScene, Revision, get_current_revision, save_revision, set_current_revision


def _commit_revision(db, revision, base, actions):
    save_revision(db, revision)
    append_published_batch(db, revision.script, revision.revision, base, actions)
    set_current_revision(db, revision.script, revision.revision)
    return {'script': revision.script, 'revision': revision.revision}


def publish_initial_revision(db, script):
    with transaction(db):
        source = load_script(db, script)
        if db.execute('SELECT 1 FROM revision WHERE script = ? AND revision = 1', (script,)).fetchone():
            raise Problem(409, 'already_published', 'script already has a first revision')
        serial = count(1)
        scenes = []
        for scene in source:
            lines = (create_occurrence(1, serial, line.role, line.text) for line in scene.lines)
            scenes.append(PublishedScene(scene.scene, number_scene(scene.scene, lines)))
        return _commit_revision(db, Revision(script, 1, tuple(scenes)), None, ())


def publish_revision(db, script, base, actions):
    with transaction(db):
        current = get_current_revision(db, script)
        if current.revision != base:
            raise Problem(409, 'stale_base', 'base must be the current published revision')
        revision = base + 1
        scenes = apply_edit_batch(db, current, revision, actions)
        return _commit_revision(db, Revision(script, revision, scenes), base, actions)
