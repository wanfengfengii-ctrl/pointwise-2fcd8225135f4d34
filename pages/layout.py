from dataclasses import asdict, dataclass

from edition.revisions import PublishedScene


@dataclass(frozen=True)
class PageLine:
    position: int
    role: str
    text: str


@dataclass(frozen=True)
class PageLayout:
    scene: str
    lines: tuple[PageLine, ...]

    def document(self):
        return [asdict(line) for line in self.lines]


def build_page_layout(scene: PublishedScene):
    return PageLayout(scene.scene, tuple(PageLine(line.position, line.occurrence.role, line.occurrence.text)
                                         for line in scene.lines))
