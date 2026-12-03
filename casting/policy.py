import os

POLICIES = ('race', 'pause')
DEFAULT_POLICY = 'race'


def configured_policy():
    value = os.environ.get('CAST_POLICY', DEFAULT_POLICY)
    if value not in POLICIES:
        raise RuntimeError('CAST_POLICY must be race or pause')
    return value


def ensure_policy_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cast_setting (
        name TEXT PRIMARY KEY, value TEXT NOT NULL
    )''')


def initialize_policy(db):
    ensure_policy_schema(db)
    db.execute('INSERT OR IGNORE INTO cast_setting VALUES (?, ?)',
               ('policy', configured_policy()))


def read_policy(db):
    ensure_policy_schema(db)
    row = db.execute("SELECT value FROM cast_setting WHERE name = 'policy'").fetchone()
    return DEFAULT_POLICY if row is None else row[0]
