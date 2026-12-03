from catalog.store import Problem, load_role_ids, record_initial_roles, roles_initialized


INITIAL_ROLES = ('甲', '乙', '丙')


def initialize_roles(db):
    if not roles_initialized(db):
        record_initial_roles(db, INITIAL_ROLES)


def require_registered_roles(db, roles):
    missing = sorted(set(roles) - load_role_ids(db))
    if missing:
        raise Problem(400, 'unknown_role', 'unregistered roles: ' + ', '.join(missing))
