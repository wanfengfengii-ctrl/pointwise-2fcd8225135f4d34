from dataclasses import dataclass

from edition.occurrences import OccurrencePosition
from edition.revisions import resolve_source_positions
from review.selection import PageSelection


@dataclass(frozen=True)
class ApplicabilityResult:
    positions: tuple[OccurrencePosition, ...]

    @property
    def applicable(self):
        return bool(self.positions)

    def location_document(self):
        if not self.positions:
            return None
        return {'scene': self.positions[0].scene, 'positions': [line.position for line in self.positions]}


def assess_selection(db, source: PageSelection, target):
    resolved = resolve_source_positions(db, source.script, source.revision, source.scene, source.positions, target)
    if any(line is None for line in resolved):
        return ApplicabilityResult(())
    first = resolved[0]
    if any(line.scene != first.scene or line.position != first.position + offset
           for offset, line in enumerate(resolved)):
        return ApplicabilityResult(())
    return ApplicabilityResult(resolved)
