from dataclasses import dataclass


@dataclass(frozen=True)
class Occurrence:
    identity: str
    role: str
    text: str


@dataclass(frozen=True)
class OccurrencePosition:
    scene: str
    position: int
    occurrence: Occurrence

    def line_document(self):
        return {'position': self.position, 'role': self.occurrence.role, 'text': self.occurrence.text}


def create_occurrence(revision, serial, role, text):
    return Occurrence(f'{revision}:{next(serial)}', role, text)


def move_occurrence(source, offset, count):
    moving = source[offset:offset + count]
    del source[offset:offset + count]
    return moving


def copy_occurrence(original, revision, serial):
    return create_occurrence(revision, serial, original.role, original.text)


def number_scene(scene, occurrences):
    return tuple(OccurrencePosition(scene, position, occurrence)
                 for position, occurrence in enumerate(occurrences, 1))
