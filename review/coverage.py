from dataclasses import dataclass

from catalog.store import transaction
from edition.revisions import Revision, get_current_revision
from pages.rounds import RehearsalRound, get_round
from review.castscope import CastScope, find_scope
from review.evidence import ReviewEvidence, collect_review_evidence
from review.receipts import list_round_receipts
from review.requirements import HandoffRequirement, LineRequirement, build_requirements


@dataclass(frozen=True)
class CoverageReport:
    rehearsal: RehearsalRound
    revision: Revision
    pending_lines: tuple[LineRequirement, ...]
    pending_handoffs: tuple[HandoffRequirement, ...]
    evidence: ReviewEvidence
    caster: CastScope | None = None

    def document(self):
        return {'round': self.rehearsal.round_id, 'script': self.revision.script,
                'revision': self.revision.revision,
                'pending_lines': [line.document() for line in self.pending_lines],
                'pending_handoffs': [handoff.document() for handoff in self.pending_handoffs],
                'effective_requests': [receipt.request_id for receipt, _ in self.evidence.effective]}


def calculate_coverage(db, round_id):
    rehearsal = get_round(db, round_id)
    scope = find_scope(db, round_id)
    if scope is None:
        return _plain_coverage(db, rehearsal)
    return _cast_coverage(db, rehearsal, scope)


def _plain_coverage(db, rehearsal):
    revision = get_current_revision(db, rehearsal.script)
    requirements = build_requirements(revision)
    evidence = collect_review_evidence(db, revision, list_round_receipts(db, rehearsal.round_id))
    pending_lines = tuple(line for line in requirements.lines if line.key not in evidence.line_keys)
    pending_handoffs = tuple(handoff for handoff in requirements.handoffs
                             if handoff.key not in evidence.handoff_keys)
    return CoverageReport(rehearsal, revision, pending_lines, pending_handoffs, evidence)


def _cast_coverage(db, rehearsal, scope):
    revision = scope.revision
    requirements = build_requirements(revision)
    evidence = collect_review_evidence(db, revision, list_round_receipts(db, rehearsal.round_id))
    cleared = set(scope.line_identities) if scope.reconciled else set()
    pending_lines = tuple(line for line in requirements.lines
                          if line.key not in cleared and line.key not in evidence.line_keys)
    pending_handoffs = tuple(
        handoff for handoff in requirements.handoffs
        if (handoff.key == scope.handoff and not scope.reconciled)
        or (handoff.key != scope.handoff and handoff.key not in evidence.handoff_keys))
    return CoverageReport(rehearsal, revision, pending_lines, pending_handoffs, evidence, scope)


def get_round_coverage(db, round_id):
    with transaction(db, write=False):
        return calculate_coverage(db, round_id)
