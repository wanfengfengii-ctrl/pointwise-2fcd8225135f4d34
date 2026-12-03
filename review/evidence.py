from dataclasses import dataclass
from itertools import pairwise

from edition.revisions import Revision
from review.applicability import ApplicabilityResult, assess_selection
from review.receipts import ReviewReceipt
from review.requirements import HandoffRequirement, LineRequirement


@dataclass(frozen=True)
class ReviewEvidence:
    line_keys: frozenset[str]
    handoff_keys: frozenset[tuple[str, str]]
    effective: tuple[tuple[ReviewReceipt, ApplicabilityResult], ...]


def collect_review_evidence(db, revision: Revision, receipts):
    lines = set()
    handoffs = set()
    effective = []
    for receipt in receipts:
        if not receipt.applicable:
            continue
        assessment = assess_selection(db, receipt.source, revision)
        if not assessment.applicable:
            continue
        effective.append((receipt, assessment))
        lines.update(LineRequirement(line).key for line in assessment.positions)
        handoffs.update(HandoffRequirement(first, second).key
                        for first, second in pairwise(assessment.positions)
                        if first.occurrence.role != second.occurrence.role)
    return ReviewEvidence(frozenset(lines), frozenset(handoffs), tuple(effective))
