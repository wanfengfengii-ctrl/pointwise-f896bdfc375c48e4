from dataclasses import dataclass
from sqlite3 import Connection

from score.notation import validate_beat_length, validate_lyrics
from score.voices import get_voice


@dataclass(frozen=True)
class Occurrence:
    id: int
    piece_id: int
    original_voice_id: int
    recorded_order: int
    lyrics: str
    beat_length: int


def install_occurrence_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS occurrences (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL,
            original_voice_id INTEGER NOT NULL,
            recorded_order INTEGER NOT NULL CHECK (recorded_order > 0),
            lyrics TEXT NOT NULL CHECK (length(lyrics) > 0),
            beat_length INTEGER NOT NULL CHECK (beat_length > 0),
            FOREIGN KEY (piece_id, original_voice_id) REFERENCES voices(piece_id, id),
            UNIQUE (original_voice_id, recorded_order),
            UNIQUE (piece_id, id)
        )
    ''')


def register_occurrence(db: Connection, piece_id: int, voice_id: int,
                        lyrics: str, beat_length: int) -> Occurrence:
    get_voice(db, piece_id, voice_id)
    validate_lyrics(lyrics)
    validate_beat_length(beat_length)
    order, = db.execute('''
        SELECT coalesce(max(recorded_order), 0) + 1 FROM occurrences
        WHERE original_voice_id = ?
    ''', (voice_id,)).fetchone()
    cursor = db.execute('''
        INSERT INTO occurrences (piece_id, original_voice_id, recorded_order, lyrics, beat_length)
        VALUES (?, ?, ?, ?, ?)
    ''', (piece_id, voice_id, order, lyrics, beat_length))
    return Occurrence(cursor.lastrowid, piece_id, voice_id, order, lyrics, beat_length)


def get_occurrence(db: Connection, piece_id: int, occurrence_id: int) -> Occurrence:
    row = db.execute('''
        SELECT id, piece_id, original_voice_id, recorded_order, lyrics, beat_length
        FROM occurrences WHERE piece_id = ? AND id = ?
    ''', (piece_id, occurrence_id)).fetchone()
    if row is None:
        raise LookupError('这个乐章没有所选唱句。')
    return Occurrence(*row)


def list_recorded_occurrences(db: Connection, voice_id: int) -> tuple[Occurrence, ...]:
    rows = db.execute('''
        SELECT id, piece_id, original_voice_id, recorded_order, lyrics, beat_length
        FROM occurrences WHERE original_voice_id = ? ORDER BY recorded_order
    ''', (voice_id,))
    return tuple(Occurrence(*row) for row in rows)


def list_piece_occurrences(db: Connection, piece_id: int) -> tuple[Occurrence, ...]:
    rows = db.execute('''
        SELECT id, piece_id, original_voice_id, recorded_order, lyrics, beat_length
        FROM occurrences WHERE piece_id = ? ORDER BY id
    ''', (piece_id,))
    return tuple(Occurrence(*row) for row in rows)
