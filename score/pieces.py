from dataclasses import dataclass
from sqlite3 import Connection


@dataclass(frozen=True)
class Piece:
    id: int
    title: str


def install_piece_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS pieces (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL CHECK (length(title) > 0)
        )
    ''')


def create_piece(db: Connection, title: str) -> Piece:
    if not isinstance(title, str) or not title.strip():
        raise ValueError('乐章标题不能为空。')
    cursor = db.execute('INSERT INTO pieces (title) VALUES (?)', (title,))
    return Piece(cursor.lastrowid, title)


def get_piece(db: Connection, piece_id: int) -> Piece:
    row = db.execute('SELECT id, title FROM pieces WHERE id = ?', (piece_id,)).fetchone()
    if row is None:
        raise LookupError('找不到这个乐章。')
    return Piece(*row)


def list_pieces(db: Connection) -> tuple[Piece, ...]:
    return tuple(Piece(*row) for row in db.execute('SELECT id, title FROM pieces ORDER BY id'))
