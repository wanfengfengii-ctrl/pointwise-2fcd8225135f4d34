from dataclasses import dataclass

from review.coverage import CoverageReport, calculate_coverage


@dataclass(frozen=True)
class CloseReadiness:
    coverage: CoverageReport

    @property
    def ready(self):
        return not (self.coverage.pending_lines or self.coverage.pending_handoffs)

    def pending_document(self):
        return {'status': 'pending', 'coverage': self.coverage.document()}


def check_readiness(db, round_id):
    return CloseReadiness(calculate_coverage(db, round_id))
