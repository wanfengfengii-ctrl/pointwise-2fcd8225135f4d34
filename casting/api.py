"""Route table for the standby-cast endpoints on both sides."""

from urllib.parse import unquote

from catalog.store import Problem
from casting import office, site
from casting.validation import require_fields, require_identifier


def _parts(path):
    return [unquote(part, errors='strict') for part in path.removeprefix('/').split('/')]


def post(db, path, request, link):
    parts = _parts(path)
    match parts:
        case ['casts']:
            return office.register(db, request, link)
        case ['casts', cast, 'replace']:
            require_fields(request, ('request_id',))
            return office.replace(db, require_identifier(cast),
                                  require_identifier(request['request_id']), link)
        case ['casts', cast, 'reconcile']:
            require_fields(request, ('request_id', 'cue_id', 'reply_id'))
            return office.reconcile(db, require_identifier(cast),
                                    require_identifier(request['request_id']),
                                    require_identifier(request['cue_id']),
                                    require_identifier(request['reply_id']), link)
        case ['site-installs']:
            return site.install(db, request)
        case ['site-casts', cast, 'cue']:
            require_fields(request, ('request_id', 'actor'))
            return site.record_cue(db, require_identifier(cast),
                                   require_identifier(request['request_id']),
                                   require_identifier(request['actor']))
        case ['site-casts', cast, 'reply']:
            require_fields(request, ('request_id', 'actor', 'cue_id'))
            return site.record_reply(db, require_identifier(cast),
                                     require_identifier(request['request_id']),
                                     require_identifier(request['actor']),
                                     require_identifier(request['cue_id']))
        case ['site-casts', cast, 'reconcile']:
            require_fields(request, ('request_id', 'cue_id', 'reply_id'))
            return site.accept_reconcile(db, require_identifier(cast),
                                         require_identifier(request['request_id']),
                                         require_identifier(request['cue_id']),
                                         require_identifier(request['reply_id']))
        case ['site-casts', cast, 'replace']:
            require_fields(request, ('request_id',))
            return site.replace(db, require_identifier(cast),
                                require_identifier(request['request_id']))
        case _:
            raise Problem(404, 'unknown_route', 'route was not found')


def get(db, path):
    parts = _parts(path)
    match parts:
        case ['casts', cast]:
            return office.inspect(db, require_identifier(cast))
        case ['site-casts', cast]:
            return site.state(db, require_identifier(cast))
        case _:
            raise Problem(404, 'unknown_route', 'route was not found')
