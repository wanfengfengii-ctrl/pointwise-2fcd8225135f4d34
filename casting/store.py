import json

from catalog.store import Problem


# ---------------------------------------------------------------- documents

class CastSource:
    __slots__ = ('round_id', 'page', 'script', 'revision', 'scene', 'positions')

    def __init__(self, round_id, page, script, revision, scene, positions):
        self.round_id = round_id
        self.page = page
        self.script = script
        self.revision = revision
        self.scene = scene
        self.positions = tuple(positions)

    @classmethod
    def from_document(cls, document):
        return cls(document['round'], document['page'], document['script'],
                   document['revision'], document['scene'], document['positions'])

    def document(self):
        return {'round': self.round_id, 'page': self.page, 'script': self.script,
                'revision': self.revision, 'scene': self.scene,
                'positions': list(self.positions)}

    def at(self, position):
        return CastSource(self.round_id, self.page, self.script, self.revision,
                          self.scene, (position,))


class Ticket:
    __slots__ = ('cast', 'request_id', 'source', 'cue_actor', 'original_actor',
                 'standby_actor', 'policy', 'installed')

    def __init__(self, cast, request_id, source, cue_actor, original_actor,
                 standby_actor, policy, installed=False):
        self.cast = cast
        self.request_id = request_id
        self.source = source
        self.cue_actor = cue_actor
        self.original_actor = original_actor
        self.standby_actor = standby_actor
        self.policy = policy
        self.installed = installed

    def cast_document(self):
        return {'cast': self.cast, 'policy': self.policy, 'source': self.source.document()}

    def install_document(self):
        return {'cast': self.cast, 'policy': self.policy, 'source': self.source.document(),
                'cue_actor': self.cue_actor, 'original_actor': self.original_actor,
                'standby_actor': self.standby_actor}


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


# ------------------------------------------------------------------ schemas

def ensure_office_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cast_sequence (
        name TEXT PRIMARY KEY, value INTEGER NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS cast_ticket (
        cast_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
        round_id TEXT NOT NULL UNIQUE, page INTEGER NOT NULL, source TEXT NOT NULL,
        cue_actor TEXT NOT NULL, original_actor TEXT NOT NULL, standby_actor TEXT NOT NULL,
        policy TEXT NOT NULL, installed INTEGER NOT NULL DEFAULT 0
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS cast_request (
        request_id TEXT PRIMARY KEY, cast_id TEXT NOT NULL, kind TEXT NOT NULL,
        parameters TEXT NOT NULL, status TEXT NOT NULL, result TEXT
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS cast_replacement (
        cast_id TEXT PRIMARY KEY REFERENCES cast_ticket(cast_id),
        request_id TEXT NOT NULL, status TEXT NOT NULL, actor TEXT
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS cast_reconcile (
        cast_id TEXT PRIMARY KEY REFERENCES cast_ticket(cast_id),
        cue TEXT NOT NULL, reply TEXT NOT NULL
    )''')


def ensure_site_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS site_cast (
        cast_id TEXT PRIMARY KEY, policy TEXT NOT NULL, round_id TEXT NOT NULL,
        source TEXT NOT NULL, cue_actor TEXT NOT NULL, original_actor TEXT NOT NULL,
        standby_actor TEXT NOT NULL, paused INTEGER NOT NULL DEFAULT 0
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS site_cast_by_round ON site_cast(round_id)')
    db.execute('''CREATE TABLE IF NOT EXISTS site_request (
        request_id TEXT PRIMARY KEY, cast_id TEXT NOT NULL, action TEXT NOT NULL,
        parameters TEXT NOT NULL, status TEXT NOT NULL, result TEXT
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS site_action (
        cast_id TEXT NOT NULL REFERENCES site_cast(cast_id), action TEXT NOT NULL,
        request_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL,
        PRIMARY KEY (cast_id, action)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS site_replacement (
        cast_id TEXT PRIMARY KEY REFERENCES site_cast(cast_id),
        request_id TEXT NOT NULL, status TEXT NOT NULL, actor TEXT
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS site_reconcile (
        cast_id TEXT PRIMARY KEY REFERENCES site_cast(cast_id),
        cue TEXT NOT NULL, reply TEXT NOT NULL
    )''')


# ------------------------------------------------------------------ tickets

def next_cast_id(db):
    row = db.execute("SELECT value FROM cast_sequence WHERE name = 'cast'").fetchone()
    value = (0 if row is None else row[0]) + 1
    db.execute('''INSERT INTO cast_sequence(name, value) VALUES ('cast', ?)
        ON CONFLICT(name) DO UPDATE SET value = excluded.value''', (value,))
    return str(value)


_OFFICE_COLUMNS = ('cast_id, request_id, page, source, cue_actor, original_actor, '
                   'standby_actor, policy, installed')


def _office_ticket(row):
    cast, request_id, page, source, cue, original, standby, policy, installed = row
    return Ticket(cast, request_id, CastSource.from_document(json.loads(source)),
                  cue, original, standby, policy, bool(installed))


def load_office_ticket(db, cast):
    row = db.execute(f'SELECT {_OFFICE_COLUMNS} FROM cast_ticket WHERE cast_id = ?',
                     (cast,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_cast', 'cast ticket was not found')
    return _office_ticket(row)


def find_ticket_by_request(db, request_id):
    row = db.execute(f'SELECT {_OFFICE_COLUMNS} FROM cast_ticket WHERE request_id = ?',
                     (request_id,)).fetchone()
    return None if row is None else _office_ticket(row)


def load_round_ticket(db, round_id):
    row = db.execute(f'SELECT {_OFFICE_COLUMNS} FROM cast_ticket WHERE round_id = ?',
                     (round_id,)).fetchone()
    return None if row is None else _office_ticket(row)


def save_office_ticket(db, ticket):
    db.execute('''INSERT INTO cast_ticket(cast_id, request_id, round_id, page, source,
            cue_actor, original_actor, standby_actor, policy, installed)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
               (ticket.cast, ticket.request_id, ticket.source.round_id, ticket.source.page,
                _encode(ticket.source.document()), ticket.cue_actor, ticket.original_actor,
                ticket.standby_actor, ticket.policy, int(ticket.installed)))


def mark_installed(db, cast):
    db.execute('UPDATE cast_ticket SET installed = 1 WHERE cast_id = ?', (cast,))


# ---------------------------------------------------------------- requests

def _request(row):
    return {'cast': row[0], 'kind': row[1], 'parameters': json.loads(row[2]),
            'status': row[3], 'result': None if row[4] is None else json.loads(row[4])}


def office_request(db, request_id):
    row = db.execute('''SELECT cast_id, kind, parameters, status, result FROM cast_request
        WHERE request_id = ?''', (request_id,)).fetchone()
    return None if row is None else _request(row)


def save_office_request(db, request_id, cast, kind, parameters, status, result):
    db.execute('''INSERT INTO cast_request(request_id, cast_id, kind, parameters, status, result)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(request_id) DO UPDATE SET status = excluded.status, result = excluded.result''',
               (request_id, cast, kind, _encode(parameters), status,
                None if result is None else _encode(result)))


def _site_request(row):
    return {'cast': row[0], 'action': row[1], 'parameters': json.loads(row[2]),
            'status': row[3], 'result': None if row[4] is None else json.loads(row[4])}


def site_request(db, request_id):
    row = db.execute('''SELECT cast_id, action, parameters, status, result FROM site_request
        WHERE request_id = ?''', (request_id,)).fetchone()
    return None if row is None else _site_request(row)


def save_site_request(db, request_id, cast, action, parameters, status, result):
    db.execute('''INSERT INTO site_request(request_id, cast_id, action, parameters, status, result)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(request_id) DO UPDATE SET status = excluded.status, result = excluded.result''',
               (request_id, cast, action, _encode(parameters), status,
                None if result is None else _encode(result)))


# ------------------------------------------------------------ office state

def load_replacement(db, cast):
    row = db.execute('SELECT request_id, status, actor FROM cast_replacement WHERE cast_id = ?',
                     (cast,)).fetchone()
    return ({'status': 'none', 'request_id': None, 'actor': None} if row is None
            else {'status': row[1], 'request_id': row[0], 'actor': row[2]})


def save_replacement(db, cast, request_id, status, actor=None):
    db.execute('''INSERT INTO cast_replacement(cast_id, request_id, status, actor)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cast_id) DO UPDATE SET request_id = excluded.request_id,
            status = excluded.status, actor = excluded.actor''',
               (cast, request_id, status, actor))


def load_reconcile(db, cast):
    row = db.execute('SELECT cue, reply FROM cast_reconcile WHERE cast_id = ?', (cast,)).fetchone()
    return None if row is None else {'cue': json.loads(row[0]), 'reply': json.loads(row[1])}


def save_reconcile(db, cast, cue, reply):
    db.execute('''INSERT INTO cast_reconcile(cast_id, cue, reply) VALUES (?, ?, ?)
        ON CONFLICT(cast_id) DO UPDATE SET cue = excluded.cue, reply = excluded.reply''',
               (cast, _encode(cue), _encode(reply)))


# -------------------------------------------------------------- site state

def _site_ticket(row):
    cast, policy, _round, source, cue, original, standby, paused = row
    return Ticket(cast, None, CastSource.from_document(json.loads(source)),
                  cue, original, standby, policy, True), bool(paused)


_SITE_COLUMNS = ('cast_id, policy, round_id, source, cue_actor, original_actor, '
                 'standby_actor, paused')


def find_site_ticket(db, cast):
    row = db.execute(f'SELECT {_SITE_COLUMNS} FROM site_cast WHERE cast_id = ?',
                     (cast,)).fetchone()
    return None if row is None else _site_ticket(row)


def load_site_ticket(db, cast):
    found = find_site_ticket(db, cast)
    if found is None:
        raise Problem(404, 'unknown_cast', 'cast ticket was not found')
    return found


def save_site_ticket(db, ticket):
    db.execute('''INSERT INTO site_cast(cast_id, policy, round_id, source, cue_actor,
            original_actor, standby_actor, paused) VALUES (?, ?, ?, ?, ?, ?, ?, 0)''',
               (ticket.cast, ticket.policy, ticket.source.round_id,
                _encode(ticket.source.document()), ticket.cue_actor,
                ticket.original_actor, ticket.standby_actor))


def set_paused(db, cast, paused):
    db.execute('UPDATE site_cast SET paused = ? WHERE cast_id = ?', (int(paused), cast))


def site_actions(db, cast):
    rows = db.execute('SELECT action, payload FROM site_action WHERE cast_id = ?', (cast,))
    return {action: json.loads(payload) for action, payload in rows}


def find_site_action(db, request_id):
    row = db.execute('SELECT cast_id, action, payload FROM site_action WHERE request_id = ?',
                     (request_id,)).fetchone()
    return None if row is None else {'cast': row[0], 'action': row[1], 'payload': json.loads(row[2])}


def save_site_action(db, cast, action, request_id, payload):
    db.execute('INSERT INTO site_action(cast_id, action, request_id, payload) VALUES (?, ?, ?, ?)',
               (cast, action, request_id, _encode(payload)))


def load_site_replacement(db, cast):
    row = db.execute('SELECT request_id, status, actor FROM site_replacement WHERE cast_id = ?',
                     (cast,)).fetchone()
    return None if row is None else {'request_id': row[0], 'status': row[1], 'actor': row[2]}


def save_site_replacement(db, cast, request_id, status, actor):
    db.execute('''INSERT INTO site_replacement(cast_id, request_id, status, actor)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cast_id) DO UPDATE SET request_id = excluded.request_id,
            status = excluded.status, actor = excluded.actor''',
               (cast, request_id, status, actor))


def find_ticket_by_round(db, round_id):
    office = load_round_ticket(db, round_id)
    if office is not None:
        return office
    row = db.execute(f'SELECT {_SITE_COLUMNS} FROM site_cast WHERE round_id = ?',
                     (round_id,)).fetchone()
    return None if row is None else _site_ticket(row)[0]


def find_reconcile(db, cast):
    office = load_reconcile(db, cast)
    if office is not None:
        return office
    return load_site_reconcile(db, cast)


def load_site_reconcile(db, cast):
    row = db.execute('SELECT cue, reply FROM site_reconcile WHERE cast_id = ?', (cast,)).fetchone()
    return None if row is None else {'cue': json.loads(row[0]), 'reply': json.loads(row[1])}


def save_site_reconcile(db, cast, cue, reply):
    db.execute('''INSERT INTO site_reconcile(cast_id, cue, reply) VALUES (?, ?, ?)
        ON CONFLICT(cast_id) DO UPDATE SET cue = excluded.cue, reply = excluded.reply''',
               (cast, _encode(cue), _encode(reply)))
