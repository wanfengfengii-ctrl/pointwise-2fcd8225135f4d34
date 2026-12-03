from dataclasses import dataclass

from catalog.scenes import positive_integer
from catalog.store import Problem
from pages.lookup import get_issued_page


@dataclass(frozen=True)
class PageSelection:
    page: int
    round_id: str
    script: str
    revision: int
    scene: str
    positions: tuple[int, ...]

    def document(self):
        return {'page': self.page, 'round': self.round_id, 'script': self.script,
                'revision': self.revision, 'scene': self.scene, 'positions': list(self.positions)}


def parse_selection(raw_positions):
    try:
        if not isinstance(raw_positions, list) or not raw_positions:
            raise ValueError('expected one or more page positions')
        return tuple(positive_integer(position) for position in raw_positions)
    except ValueError as error:
        raise Problem(400, 'invalid_selection', str(error)) from error


def resolve_page_selection(db, page_id, positions):
    page = get_issued_page(db, page_id)
    start = positions[0]
    if (start + len(positions) - 1 > len(page.layout.lines)
            or any(position != start + offset for offset, position in enumerate(positions))):
        raise Problem(400, 'invalid_selection', 'positions must be consecutive in source page order')
    return PageSelection(page.page, page.round_id, page.script, page.revision, page.layout.scene, positions)
