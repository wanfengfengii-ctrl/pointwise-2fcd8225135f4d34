from dataclasses import dataclass
from itertools import count

from catalog.roles import require_registered_roles
from catalog.scenes import fields, identifier, line_text, positive_integer
from catalog.store import Problem
from edition.occurrences import copy_occurrence, create_occurrence, move_occurrence, number_scene
from edition.revisions import PublishedScene


@dataclass(frozen=True)
class EditAction:
    op: str
    scene: str
    position: int
    count: int = 1
    target: str | None = None
    at: int | None = None
    role: str | None = None
    text: str | None = None

    def document(self):
        if self.op == 'insert':
            return {'op': self.op, 'scene': self.scene, 'at': self.position,
                    'role': self.role, 'text': self.text}
        result = {'op': self.op, 'scene': self.scene, 'start': self.position, 'count': self.count}
        if self.op != 'delete':
            result.update(target=self.target, at=self.at)
        return result


def _parse_action(raw):
    op = raw.get('op') if isinstance(raw, dict) else None
    if op == 'insert':
        fields(raw, ('op', 'scene', 'at', 'role', 'text'))
        return EditAction(op, identifier(raw['scene']), positive_integer(raw['at']),
                          role=identifier(raw['role']), text=line_text(raw['text']))
    if op == 'delete':
        fields(raw, ('op', 'scene', 'start', 'count'))
        return EditAction(op, identifier(raw['scene']), positive_integer(raw['start']),
                          positive_integer(raw['count']))
    if op in ('move', 'copy'):
        fields(raw, ('op', 'scene', 'start', 'count', 'target', 'at'))
        return EditAction(op, identifier(raw['scene']), positive_integer(raw['start']),
                          positive_integer(raw['count']), identifier(raw['target']), positive_integer(raw['at']))
    raise ValueError('unknown edit operation')


def parse_edit_batch(raw_actions):
    try:
        if not isinstance(raw_actions, list):
            raise ValueError('expected an ordered action list')
        return tuple(_parse_action(raw) for raw in raw_actions)
    except ValueError as error:
        raise Problem(400, 'invalid_edit', str(error)) from error


def _get_scene(scenes, name):
    if name not in scenes:
        raise Problem(400, 'invalid_edit', 'edit refers to an unknown scene')
    return scenes[name]


def _insert_block(lines, position, block):
    if position > len(lines) + 1:
        raise Problem(400, 'invalid_edit', 'destination is outside the scene')
    offset = position - 1
    lines[offset:offset] = block


def apply_edit_batch(db, base, revision, actions):
    scenes = {scene.scene: [line.occurrence for line in scene.lines] for scene in base.scenes}
    require_registered_roles(db, (action.role for action in actions if action.op == 'insert'))
    serial = count(1)
    for action in actions:
        source = _get_scene(scenes, action.scene)
        if action.op == 'insert':
            occurrence = create_occurrence(revision, serial, action.role, action.text)
            _insert_block(source, action.position, [occurrence])
            continue
        offset = action.position - 1
        end = offset + action.count
        if end > len(source):
            raise Problem(400, 'invalid_edit', 'source range is outside the scene')
        if action.op == 'delete':
            del source[offset:end]
            continue
        target = _get_scene(scenes, action.target)
        if action.op == 'move':
            block = move_occurrence(source, offset, action.count)
        else:
            block = [copy_occurrence(line, revision, serial) for line in source[offset:end]]
        _insert_block(target, action.at, block)
    return tuple(PublishedScene(scene, number_scene(scene, lines)) for scene, lines in scenes.items())
