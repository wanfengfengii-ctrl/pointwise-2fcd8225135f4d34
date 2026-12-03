from dataclasses import dataclass


@dataclass(frozen=True)
class SourceLine:
    role: str
    text: str


@dataclass(frozen=True)
class SourceScene:
    scene: str
    lines: tuple[SourceLine, ...]


def fields(value, names):
    if not isinstance(value, dict) or set(value) != set(names):
        raise ValueError('expected fields: ' + ', '.join(names))


def identifier(value):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ValueError('expected a nonempty identifier')
    value.encode('utf-8')
    return value


def line_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('expected nonempty line text')
    value.encode('utf-8')
    return value


def positive_integer(value):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ValueError('expected a positive integer within SQLite integer range')
    return value


def build_source_scenes(raw_scenes):
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError('expected a nonempty scene list')
    seen = set()
    scenes = []
    for raw_scene in raw_scenes:
        fields(raw_scene, ('scene', 'lines'))
        scene = identifier(raw_scene['scene'])
        if scene in seen:
            raise ValueError('duplicate scene: ' + scene)
        seen.add(scene)
        if not isinstance(raw_scene['lines'], list):
            raise ValueError('expected a line list')
        lines = []
        for raw_line in raw_scene['lines']:
            fields(raw_line, ('role', 'text'))
            lines.append(SourceLine(identifier(raw_line['role']), line_text(raw_line['text'])))
        scenes.append(SourceScene(scene, tuple(lines)))
    return tuple(scenes)
