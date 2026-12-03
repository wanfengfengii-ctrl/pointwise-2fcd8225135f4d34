from dataclasses import dataclass

from catalog.store import Problem


@dataclass(frozen=True)
class RehearsalRound:
    round_id: str
    script: str


def ensure_round_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS rehearsal_round (
        round_id TEXT PRIMARY KEY, script TEXT NOT NULL REFERENCES script(script)
    )''')


def _find_round(db, round_id):
    row = db.execute('SELECT script FROM rehearsal_round WHERE round_id = ?', (round_id,)).fetchone()
    return None if row is None else RehearsalRound(round_id, row[0])


def get_round(db, round_id):
    rehearsal = _find_round(db, round_id)
    if rehearsal is None:
        raise Problem(404, 'unknown_round', 'rehearsal round was not found')
    return rehearsal


def get_or_open_round(db, round_id, script):
    rehearsal = _find_round(db, round_id)
    if rehearsal is not None:
        if rehearsal.script != script:
            raise Problem(409, 'round_script_conflict', 'round belongs to another script')
        return rehearsal
    db.execute('INSERT INTO rehearsal_round VALUES (?, ?)', (round_id, script))
    return RehearsalRound(round_id, script)
