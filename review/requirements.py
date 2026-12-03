from dataclasses import dataclass
from itertools import pairwise

from edition.occurrences import OccurrencePosition
from edition.revisions import Revision


@dataclass(frozen=True)
class LineRequirement:
    line: OccurrencePosition

    @property
    def key(self):
        return self.line.occurrence.identity

    def document(self):
        return {'scene': self.line.scene, 'position': self.line.position, 'role': self.line.occurrence.role}


@dataclass(frozen=True)
class HandoffRequirement:
    first: OccurrencePosition
    second: OccurrencePosition

    @property
    def key(self):
        return (self.first.occurrence.identity, self.second.occurrence.identity)

    def document(self):
        return {'scene': self.first.scene, 'positions': [self.first.position, self.second.position],
                'roles': [self.first.occurrence.role, self.second.occurrence.role]}


@dataclass(frozen=True)
class RevisionRequirements:
    lines: tuple[LineRequirement, ...]
    handoffs: tuple[HandoffRequirement, ...]


def build_requirements(revision: Revision):
    lines = []
    handoffs = []
    for scene in revision.scenes:
        lines.extend(LineRequirement(line) for line in scene.lines)
        handoffs.extend(HandoffRequirement(first, second) for first, second in pairwise(scene.lines)
                        if first.occurrence.role != second.occurrence.role)
    return RevisionRequirements(tuple(lines), tuple(handoffs))
