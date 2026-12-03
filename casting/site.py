"""The rehearsal-site half of a standby-cast ticket.

The site trusts only its own installed copy and its own action log, so it keeps
recording cues and replies while the office is down.
"""

import json

from catalog.scenes import identifier
from catalog.store import Problem, transaction
from casting.result import Pending
from casting.store import (CastSource, Ticket, find_site_action, find_site_ticket,
                           load_site_reconcile, load_site_replacement, load_site_ticket,
                           save_site_action, save_site_reconcile, save_site_replacement,
                           save_site_request, save_site_ticket, set_paused, site_actions,
                           site_request)


def initialize(db):
    from casting.policy import initialize_policy
    from casting.store import ensure_site_schema

    ensure_site_schema(db)
    initialize_policy(db)


# ------------------------------------------------------------------ install

def install(db, document):
    """Install the office-issued ticket; repeating the same details is a no-op."""
    try:
        cast = identifier(document['cast'])
        source = CastSource.from_document(document['source'])
        policy = document['policy']
        cue_actor = identifier(document['cue_actor'])
        original_actor = identifier(document['original_actor'])
        standby_actor = identifier(document['standby_actor'])
    except (KeyError, TypeError, ValueError) as error:
        raise Problem(400, 'invalid_request', 'incomplete cast ticket') from error
    if policy not in ('race', 'pause'):
        raise Problem(400, 'invalid_request', 'unknown cast policy')
    expected = (cast, policy, cue_actor, original_actor, standby_actor,
                source.round_id, source.page, source.script, source.revision,
                source.scene, source.positions)
    with transaction(db):
        found = find_site_ticket(db, cast)
        if found is not None:
            stored = found[0]
            actual = (stored.cast, stored.policy, stored.cue_actor, stored.original_actor,
                      stored.standby_actor, stored.source.round_id, stored.source.page,
                      stored.source.script, stored.source.revision, stored.source.scene,
                      stored.source.positions)
            if actual != expected:
                raise Problem(409, 'cast_conflict', 'the ticket was installed with other details')
            return stored.cast_document()
        ticket = Ticket(cast, None, source, cue_actor, original_actor, standby_actor, policy, True)
        save_site_ticket(db, ticket)
        return ticket.cast_document()


# -------------------------------------------------------------------- state

def state(db, cast):
    ticket, paused = load_site_ticket(db, cast)
    replacement = load_site_replacement(db, cast)
    actions = site_actions(db, cast)
    return {'cast': ticket.cast, 'policy': ticket.policy, 'source': ticket.source.document(),
            'paused': paused,
            'replaced': bool(replacement and replacement['status'] == 'replaced'),
            'cue': actions.get('cue'), 'reply': actions.get('reply')}


# ----------------------------------------------------------- request replay

def _plain(parameters):
    return json.loads(json.dumps(parameters, sort_keys=True, ensure_ascii=False))


def _begin(db, request_id, cast, action, parameters):
    """Return a finished result to replay, or None when the caller must compute."""
    previous = site_request(db, request_id)
    if previous is None:
        return None
    if previous['cast'] != cast or previous['action'] != action:
        raise Problem(409, 'cast_conflict', 'request number is already used for another action')
    if previous['parameters'] != _plain(parameters):
        raise Problem(409, 'cast_conflict', 'request number is already used with other parameters')
    if previous['status'] == 'done':
        return previous['result']
    return None


def _finish(db, request_id, cast, action, parameters, result):
    save_site_request(db, request_id, cast, action, _plain(parameters), 'done', result)
    return result


def _wait(db, request_id, cast, action, parameters):
    save_site_request(db, request_id, cast, action, _plain(parameters), 'pending', None)
    return Pending({'cast': cast, 'status': 'pending'})


def _unknown(db, request_id, cast):
    found = find_site_action(db, request_id)
    if found is not None and found['cast'] != cast:
        raise Problem(409, 'cast_conflict', 'the referenced record belongs to another ticket')
    return found


# ------------------------------------------------------------------- record

def record_cue(db, cast, request_id, actor):
    parameters = {'actor': actor}
    with transaction(db):
        replayed = _begin(db, request_id, cast, 'cue', parameters)
        if replayed is not None:
            return replayed
        ticket, _paused = load_site_ticket(db, cast)
        actions = site_actions(db, cast)
        if 'cue' in actions:
            raise Problem(409, 'cue_exists', 'the cue was already spoken')
        if 'reply' in actions:
            raise Problem(409, 'cue_exists', 'the first reply was already recorded')
        if actor != ticket.cue_actor:
            raise Problem(409, 'ineligible_actor', 'only the cue actor may speak the cue')
        document = {'request_id': request_id, 'cast': cast,
                    'source': ticket.source.at(ticket.source.positions[0]).document(),
                    'actor': actor}
        save_site_action(db, cast, 'cue', request_id, document)
        return _finish(db, request_id, cast, 'cue', parameters, document)


def record_reply(db, cast, request_id, actor, cue_id):
    parameters = {'actor': actor, 'cue_id': cue_id}
    with transaction(db):
        replayed = _begin(db, request_id, cast, 'reply', parameters)
        if replayed is not None:
            return replayed
        ticket, paused = load_site_ticket(db, cast)
        actions = site_actions(db, cast)
        cue = actions.get('cue')
        if 'reply' in actions:
            raise Problem(409, 'reply_exists', 'the first reply was already recorded')
        if cue is None:
            if _unknown(db, cue_id, cast) is not None:
                raise Problem(409, 'cast_conflict', 'the cue does not pair with this ticket')
            raise Problem(404, 'unknown_cue', 'cue was not found')
        if cue['request_id'] != cue_id:
            if _unknown(db, cue_id, cast) is not None:
                raise Problem(409, 'cast_conflict', 'the reply does not pair with that cue')
            raise Problem(404, 'unknown_cue', 'cue was not found')
        replacement = load_site_replacement(db, cast)
        if replacement is not None and replacement['status'] == 'replaced':
            if actor != ticket.standby_actor:
                raise Problem(409, 'ineligible_actor', 'only the standby actor may reply now')
        elif actor == ticket.original_actor:
            if ticket.policy == 'pause' and paused:
                return _wait(db, request_id, cast, 'reply', parameters)
        elif actor == ticket.standby_actor:
            if ticket.policy == 'pause' and paused:
                return _wait(db, request_id, cast, 'reply', parameters)
            raise Problem(409, 'ineligible_actor', 'the standby actor has not taken over')
        else:
            raise Problem(409, 'ineligible_actor', 'the actor is not cast in this ticket')
        document = {'request_id': request_id, 'cast': cast,
                    'source': ticket.source.at(ticket.source.positions[1]).document(),
                    'actor': actor, 'cue_id': cue_id}
        save_site_action(db, cast, 'reply', request_id, document)
        return _finish(db, request_id, cast, 'reply', parameters, document)


def replace(db, cast, request_id):
    """Hand the reply slot to the standby once the cue is spoken and no first reply exists.

    Under the pause policy the site first confirms the pause (202); retrying the
    same request can then complete the handover.
    """
    parameters = {}
    with transaction(db):
        replayed = _begin(db, request_id, cast, 'replace', parameters)
        if replayed is not None:
            return replayed
        ticket, paused = load_site_ticket(db, cast)
        replacement = load_site_replacement(db, cast)
        if replacement is not None and replacement['request_id'] == request_id:
            if replacement['status'] == 'replaced':
                return _finish(db, request_id, cast, 'replace', parameters,
                               {'cast': cast, 'actor': replacement['actor']})
        actions = site_actions(db, cast)
        if 'reply' in actions:
            save_site_replacement(db, cast, request_id, 'refused', None)
            raise Problem(409, 'replacement_refused', 'the original actor already replied')
        if 'cue' not in actions:
            return _wait(db, request_id, cast, 'replace', parameters)
        if ticket.policy == 'pause' and not paused:
            set_paused(db, cast, True)
            return _wait(db, request_id, cast, 'replace', parameters)
        save_site_replacement(db, cast, request_id, 'replaced', ticket.standby_actor)
        set_paused(db, cast, False)
        return _finish(db, request_id, cast, 'replace', parameters,
                       {'cast': cast, 'actor': ticket.standby_actor})


# --------------------------------------------------------------- reconcile

def accept_reconcile(db, cast, request_id, cue_id, reply_id):
    """Verify a pair against the site's own records and pin it for coverage.

    Idempotent: repeating the same request number and pair replays the same pin.
    """
    parameters = {'cue_id': cue_id, 'reply_id': reply_id}
    with transaction(db):
        replayed = _begin(db, request_id, cast, 'reconcile', parameters)
        if replayed is not None:
            return replayed
        load_site_ticket(db, cast)
        actions = site_actions(db, cast)
        cue = actions.get('cue')
        reply = actions.get('reply')
        if cue is None or cue['request_id'] != cue_id:
            if _unknown(db, cue_id, cast) is not None:
                raise Problem(409, 'cast_conflict', 'the cue does not pair with this ticket')
            raise Problem(404, 'unknown_cue', 'cue was not found')
        if reply is None:
            return Pending({'cast': cast, 'status': 'pending'})
        if reply['request_id'] != reply_id or reply['cue_id'] != cue_id:
            if _unknown(db, reply_id, cast) is not None:
                raise Problem(409, 'cast_conflict', 'the reply does not pair with that cue')
            raise Problem(404, 'unknown_reply', 'reply was not found')
        settled = load_site_reconcile(db, cast)
        if settled is not None and (settled['cue']['request_id'],
                                    settled['reply']['request_id']) != (cue_id, reply_id):
            raise Problem(409, 'cast_conflict', 'the ticket was already reconciled with another pair')
        document = {'cast': cast, 'cue': cue, 'reply': reply}
        save_site_reconcile(db, cast, cue, reply)
        return _finish(db, request_id, cast, 'reconcile', parameters, document)
