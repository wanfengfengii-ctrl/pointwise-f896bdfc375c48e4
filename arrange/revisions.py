import json
from dataclasses import dataclass
from sqlite3 import Connection

from arrange.placement import Placement


@dataclass(frozen=True)
class Endpoint:
    occurrence_id: int
    voice_id: int
    start_beat: int


@dataclass(frozen=True)
class ExchangeRevision:
    id: int
    piece_id: int
    before: tuple[Endpoint, ...]
    after: tuple[Endpoint, ...]
    reverted: bool
    kind: str = 'equal'


def install_revision_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS exchanges (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            before_json TEXT NOT NULL,
            after_json TEXT NOT NULL,
            reverted INTEGER NOT NULL DEFAULT 0 CHECK (reverted IN (0, 1)),
            kind TEXT NOT NULL DEFAULT 'equal'
        )
    ''')
    # Databases created before unequal length exchanges lack the kind column.
    columns = {row[1] for row in db.execute('PRAGMA table_info(exchanges)')}
    if 'kind' not in columns:
        db.execute("ALTER TABLE exchanges ADD COLUMN kind TEXT NOT NULL DEFAULT 'equal'")


def _endpoints(slots: tuple[Placement, ...]) -> tuple[Endpoint, ...]:
    return tuple(Endpoint(slot.occurrence.id, slot.voice_id, slot.span.start) for slot in slots)


def _encode(endpoints: tuple[Endpoint, ...]) -> str:
    return json.dumps([[end.occurrence_id, end.voice_id, end.start_beat] for end in endpoints])


def _read(row: tuple) -> ExchangeRevision:
    revision_id, piece_id, before, after, reverted, kind = row
    return ExchangeRevision(revision_id, piece_id,
                            tuple(Endpoint(*item) for item in json.loads(before)),
                            tuple(Endpoint(*item) for item in json.loads(after)),
                            bool(reverted), kind)


def record_exchange(db: Connection, piece_id: int, before: tuple[Placement, ...],
                    after: tuple[Placement, ...], *, kind: str = 'equal') -> ExchangeRevision:
    previous = _endpoints(before)
    current = _endpoints(after)
    cursor = db.execute('''
        INSERT INTO exchanges (piece_id, before_json, after_json, kind) VALUES (?, ?, ?, ?)
    ''', (piece_id, _encode(previous), _encode(current), kind))
    return ExchangeRevision(cursor.lastrowid, piece_id, previous, current, False, kind)


def get_revision(db: Connection, piece_id: int, revision_id: int) -> ExchangeRevision:
    row = db.execute('''
        SELECT id, piece_id, before_json, after_json, reverted, kind FROM exchanges
        WHERE piece_id = ? AND id = ?
    ''', (piece_id, revision_id)).fetchone()
    if row is None:
        raise LookupError('这个乐章没有该换位号。')
    return _read(row)


def list_active_revisions(db: Connection, piece_id: int) -> tuple[ExchangeRevision, ...]:
    rows = db.execute('''
        SELECT id, piece_id, before_json, after_json, reverted, kind FROM exchanges
        WHERE piece_id = ? AND reverted = 0 ORDER BY id
    ''', (piece_id,))
    return tuple(_read(row) for row in rows)


def mark_revision_reverted(db: Connection, piece_id: int, revision_id: int) -> None:
    db.execute('UPDATE exchanges SET reverted = 1 WHERE piece_id = ? AND id = ?',
               (piece_id, revision_id))
