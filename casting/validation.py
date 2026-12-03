from catalog.scenes import identifier, positive_integer
from catalog.store import Problem


def require_fields(value, names, *, optional=()):
    expected = set(names) | set(optional)
    if not isinstance(value, dict) or set(value) - expected or set(names) - set(value):
        raise Problem(400, 'invalid_request', 'expected fields: ' + ', '.join(names))
    return value


def require_identifier(value):
    try:
        return identifier(value)
    except ValueError as error:
        raise Problem(400, 'invalid_request', str(error)) from error


def require_page(value):
    try:
        return positive_integer(value)
    except ValueError as error:
        raise Problem(400, 'invalid_request', str(error)) from error


def require_actor(value):
    return require_identifier(value)


def require_positions(value):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(400, 'invalid_positions', 'positions must name two ordered page positions')
    try:
        first, second = (positive_integer(position) for position in value)
    except ValueError as error:
        raise Problem(400, 'invalid_positions', str(error)) from error
    if second != first + 1:
        raise Problem(400, 'invalid_positions', 'positions must be adjacent in page order')
    return first, second
