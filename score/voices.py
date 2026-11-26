from dataclasses import dataclass
from sqlite3 import Connection

from score.pieces import get_piece


@dataclass(frozen=True)
class Voice:
    id: int
    piece_id: int
    name: str
    position: int


def install_voice_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS voices (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            name TEXT NOT NULL CHECK (length(name) > 0),
            position INTEGER NOT NULL CHECK (position > 0),
            UNIQUE (piece_id, position),
            UNIQUE (piece_id, id)
        )
    ''')


def add_voice(db: Connection, piece_id: int, name: str) -> Voice:
    get_piece(db, piece_id)
    if not isinstance(name, str) or not name.strip():
        raise ValueError('声部名称不能为空。')
    position, = db.execute(
        'SELECT coalesce(max(position), 0) + 1 FROM voices WHERE piece_id = ?',
        (piece_id,),
    ).fetchone()
    cursor = db.execute(
        'INSERT INTO voices (piece_id, name, position) VALUES (?, ?, ?)',
        (piece_id, name, position),
    )
    return Voice(cursor.lastrowid, piece_id, name, position)


def get_voice(db: Connection, piece_id: int, voice_id: int) -> Voice:
    row = db.execute(
        'SELECT id, piece_id, name, position FROM voices WHERE piece_id = ? AND id = ?',
        (piece_id, voice_id),
    ).fetchone()
    if row is None:
        raise LookupError('这个乐章没有所选声部。')
    return Voice(*row)


def list_voices(db: Connection, piece_id: int) -> tuple[Voice, ...]:
    rows = db.execute(
        'SELECT id, piece_id, name, position FROM voices WHERE piece_id = ? ORDER BY position',
        (piece_id,),
    )
    return tuple(Voice(*row) for row in rows)
