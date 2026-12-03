"""Back-office handling of standby-cast tickets.

The office keeps the authoritative ticket and asks the site (over the HTTP link
passed in) to install it and to hand the reply slot to the standby actor.  Every
processing request is stored under its number, so a re-sent identical request
replays the confirmed outcome instead of acting twice.
"""

import json

from catalog.store import Problem, transaction
from casting.link import LinkDown
from casting.policy import read_policy
from casting.result import Pending
from casting.store import (CastSource, Ticket, load_office_ticket, load_reconcile,
                           load_replacement, load_round_ticket, next_cast_id,
                           office_request, save_office_request, save_office_ticket,
                           save_reconcile, save_replacement)
from casting.validation import (require_fields, require_identifier, require_page,
                                require_positions)


def initialize(db):
    from casting.policy import initialize_policy
    from casting.store import ensure_office_schema

    ensure_office_schema(db)
    initialize_policy(db)


def _plain(parameters):
    return json.loads(json.dumps(parameters, sort_keys=True, ensure_ascii=False))


# ------------------------------------------------------------------- /casts

def register(db, request, link):
    require_fields(request, ('request_id', 'round', 'positions', 'cue_actor',
                             'original_actor', 'standby_actor'), optional=('page',))
    request_id = require_identifier(request['request_id'])
    round_id = require_identifier(request['round'])
    page_id = None if 'page' not in request else require_page(request['page'])
    positions = require_positions(request['positions'])
    cue_actor = require_identifier(request['cue_actor'])
    original_actor = require_identifier(request['original_actor'])
    standby_actor = require_identifier(request['standby_actor'])
    if len({cue_actor, original_actor, standby_actor}) != 3:
        raise Problem(400, 'invalid_actors', 'cue, original and standby actors must differ')
    parameters = {'round': round_id, 'page': page_id, 'positions': list(positions),
                  'cue_actor': cue_actor, 'original_actor': original_actor,
                  'standby_actor': standby_actor}

    with transaction(db):
        previous = office_request(db, request_id)
        if previous is not None:
            if previous['kind'] != 'cast' or previous['parameters'] != _plain(parameters):
                raise Problem(409, 'cast_conflict', 'request number already has other details')
            if previous['status'] == 'done':
                return previous['result']
            ticket = load_office_ticket(db, previous['cast'])
        else:
            if load_round_ticket(db, round_id) is not None:
                raise Problem(409, 'cast_conflict', 'round already has a cast ticket')
            page_id = page_id if page_id is not None else _round_page(db, round_id, link)
            parameters['page'] = page_id
            ticket = _new_ticket(db, round_id, page_id, positions, cue_actor,
                                 original_actor, standby_actor, request_id, link)
            save_office_request(db, request_id, ticket.cast, 'cast', parameters, 'pending', None)
        installed = ticket.installed

    if installed:
        document = ticket.cast_document()
    else:
        try:
            document = link.install(ticket.install_document())
        except LinkDown:
            return Pending({'cast': ticket.cast, 'status': 'pending'})
        with transaction(db):
            from casting.store import mark_installed

            mark_installed(db, ticket.cast)
    with transaction(db):
        save_office_request(db, request_id, ticket.cast, 'cast', parameters, 'done', document)
    return document


def _new_ticket(db, round_id, page_id, positions, cue_actor, original_actor, standby_actor,
                request_id, link):
    from records.retrieve import find_round_book

    if find_round_book(db, round_id) is not None:
        raise Problem(409, 'round_closed', 'round already has a signed rehearsal book')
    page = _page(db, page_id, link)
    if page['round'] != round_id:
        raise Problem(409, 'cast_conflict', 'page belongs to another round')
    if positions[-1] > len(page['lines']):
        raise Problem(400, 'invalid_positions', 'positions fall outside the page')
    first, second = (page['lines'][position - 1] for position in positions)
    if first['role'] == second['role']:
        raise Problem(400, 'invalid_positions', 'the two page positions share one role')
    ticket = Ticket(next_cast_id(db), request_id,
                    CastSource(round_id, page_id, page['script'], page['revision'],
                               page['scene'], positions),
                    cue_actor, original_actor, standby_actor, read_policy(db))
    save_office_ticket(db, ticket)
    return ticket


def _round_page(db, round_id, link):
    from pages.lookup import list_round_pages

    pages = list_round_pages(db, round_id)
    if pages:
        return pages[0].page
    raise Problem(404, 'unknown_page', 'the round has no issued page')


def _page(db, page_id, link):
    from pages.lookup import get_issued_page
    from catalog.store import Problem as _Problem

    try:
        return get_issued_page(db, page_id).document()
    except _Problem as local:
        if local.status != 404:
            raise
    try:
        return link.page(page_id)
    except LinkDown as error:
        raise Problem(404, 'unknown_page', 'issued page was not found') from error


# -------------------------------------------------------------------- /get

def inspect(db, cast):
    ticket = load_office_ticket(db, cast)
    replacement = load_replacement(db, cast)
    reconciled = load_reconcile(db, cast)
    return {'cast': ticket.cast, 'policy': ticket.policy, 'source': ticket.source.document(),
            'installed': ticket.installed, 'replacement': replacement['status'],
            'cue': None if reconciled is None else reconciled['cue'],
            'reply': None if reconciled is None else reconciled['reply']}


# ---------------------------------------------------------------- /replace

def replace(db, cast, request_id, link):
    request_id = require_identifier(request_id)
    parameters = {}
    with transaction(db):
        ticket = load_office_ticket(db, cast)
        previous = office_request(db, request_id)
        if previous is not None:
            if (previous['kind'] != 'replace' or previous['cast'] != cast
                    or previous['parameters'] != _plain(parameters)):
                raise Problem(409, 'cast_conflict', 'request number already has another action')
            if previous['status'] == 'done':
                return previous['result']
            if previous['status'] == 'refused':
                raise Problem(409, 'replacement_refused', 'the original actor already replied')
        else:
            save_office_request(db, request_id, cast, 'replace', parameters, 'pending', None)
        standby = ticket.standby_actor

    try:
        outcome = link.replace(cast, request_id)
    except LinkDown:
        _mark_replace(db, cast, request_id, 'pending', None)
        return Pending({'cast': cast, 'status': 'pending'})
    except Problem as refusal:
        with transaction(db):
            save_replacement(db, cast, request_id, 'refused', None)
            save_office_request(db, request_id, cast, 'replace', parameters, 'refused', None)
        raise refusal

    if isinstance(outcome, Pending):
        _mark_replace(db, cast, request_id, 'pending', None)
        return outcome
    document = {'cast': cast, 'actor': outcome.get('actor', standby)}
    with transaction(db):
        save_replacement(db, cast, request_id, 'replaced', document['actor'])
        save_office_request(db, request_id, cast, 'replace', parameters, 'done', document)
    return document


def _mark_replace(db, cast, request_id, status, actor):
    with transaction(db):
        save_replacement(db, cast, request_id, status, actor)


# -------------------------------------------------------------- /reconcile

def reconcile(db, cast, request_id, cue_id, reply_id, link):
    request_id = require_identifier(request_id)
    cue_id = require_identifier(cue_id)
    reply_id = require_identifier(reply_id)
    parameters = {'cue_id': cue_id, 'reply_id': reply_id}
    with transaction(db):
        load_office_ticket(db, cast)
        previous = office_request(db, request_id)
        if previous is not None:
            if (previous['kind'] != 'reconcile' or previous['cast'] != cast
                    or previous['parameters'] != _plain(parameters)):
                raise Problem(409, 'cast_conflict', 'request number already has another action')
            if previous['status'] == 'done':
                return previous['result']
        else:
            save_office_request(db, request_id, cast, 'reconcile', parameters, 'pending', None)
        settled = load_reconcile(db, cast)
        if settled is not None and (settled['cue']['request_id'],
                                    settled['reply']['request_id']) != (cue_id, reply_id):
            raise Problem(409, 'cast_conflict', 'the ticket was already reconciled otherwise')

    try:
        outcome = link.reconcile(cast, request_id, cue_id, reply_id)
    except LinkDown:
        return Pending({'cast': cast, 'status': 'pending'})

    if isinstance(outcome, Pending):
        return outcome
    document = {'cast': cast, 'cue': outcome['cue'], 'reply': outcome['reply']}
    with transaction(db):
        save_reconcile(db, cast, outcome['cue'], outcome['reply'])
        save_office_request(db, request_id, cast, 'reconcile', parameters, 'done', document)
    return document
