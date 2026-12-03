"""The fixed cast scope a standby ticket pins for its round.

A round with a registered ticket pins its designated pair to the page version
the ticket was registered against; both counts and transitions then come from
that fixed edition rather than the current one.
"""

from dataclasses import dataclass

from catalog.store import Problem
from casting.store import find_reconcile, find_ticket_by_round
from edition.revisions import get_revision


@dataclass(frozen=True)
class CastScope:
    ticket: object
    revision: object
    cue_identity: str
    reply_identity: str
    reconciled: bool
    cue: dict | None
    reply: dict | None

    @property
    def line_identities(self):
        return (self.cue_identity, self.reply_identity)

    @property
    def handoff(self):
        return (self.cue_identity, self.reply_identity)


def find_scope(db, round_id):
    ticket = find_ticket_by_round(db, round_id)
    if ticket is None:
        return None
    return build_scope(db, ticket)


def build_scope(db, ticket):
    revision = get_revision(db, ticket.source.script, ticket.source.revision)
    scene = next((candidate for candidate in revision.scenes
                  if candidate.scene == ticket.source.scene), None)
    if scene is None:
        raise Problem(409, 'cast_conflict', 'the fixed page scene is missing from its revision')
    by_position = {line.position: line for line in scene.lines}
    try:
        cue_line = by_position[ticket.source.positions[0]]
        reply_line = by_position[ticket.source.positions[1]]
    except KeyError as error:
        raise Problem(409, 'cast_conflict', 'the designated page line is missing') from error
    settled = find_reconcile(db, ticket.cast)
    reconciled = settled is not None and _pair_matches(ticket, settled)
    return CastScope(ticket, revision, cue_line.occurrence.identity,
                     reply_line.occurrence.identity, reconciled,
                     settled['cue'] if reconciled else None,
                     settled['reply'] if reconciled else None)


def _pair_matches(ticket, settled):
    cue, reply = settled['cue'], settled['reply']
    expected_cue = ticket.source.at(ticket.source.positions[0]).document()
    expected_reply = ticket.source.at(ticket.source.positions[1]).document()
    return (cue.get('source') == expected_cue and reply.get('source') == expected_reply
            and reply.get('cue_id') == cue.get('request_id')
            and cue.get('cast') == reply.get('cast') == ticket.cast
            and cue.get('actor') == ticket.cue_actor
            and reply.get('actor') in (ticket.original_actor, ticket.standby_actor))
