import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from sqlite3 import Connection

from rehearsal.reading import RehearsalRow, RehearsalScore
from score.voices import Voice


@dataclass(frozen=True)
class PrintSnapshot:
    piece_id: int
    title: str
    voice_id: int | None
    voices: tuple[Voice, ...]
    rows: tuple[RehearsalRow, ...]


@dataclass(frozen=True)
class StoredScore:
    number: int
    snapshot: PrintSnapshot
    html: str


def install_snapshot_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS issued_scores (
            number INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            voice_id INTEGER,
            snapshot_json TEXT NOT NULL,
            html TEXT NOT NULL,
            FOREIGN KEY (piece_id, voice_id) REFERENCES voices(piece_id, id)
        )
    ''')


def freeze_score(score: RehearsalScore, voice_id: int | None) -> PrintSnapshot:
    voices = tuple(voice for voice in score.voices if voice_id is None or voice.id == voice_id)
    return PrintSnapshot(score.piece.id, score.piece.title, voice_id, voices,
                         score.rows_for_voice(voice_id))


def store_snapshot(db: Connection, snapshot: PrintSnapshot,
                   render: Callable[[PrintSnapshot, int], str]) -> StoredScore:
    # The caller holds the write transaction while assigning the number and freezing the result.
    number, = db.execute('SELECT coalesce(max(number), 0) + 1 FROM issued_scores').fetchone()
    html = render(snapshot, number)
    document = json.dumps(asdict(snapshot), ensure_ascii=False, separators=(',', ':'))
    db.execute('''
        INSERT INTO issued_scores (number, piece_id, voice_id, snapshot_json, html)
        VALUES (?, ?, ?, ?, ?)
    ''', (number, snapshot.piece_id, snapshot.voice_id, document, html))
    return StoredScore(number, snapshot, html)


def load_snapshot(db: Connection, number: int) -> StoredScore | None:
    stored = db.execute('SELECT snapshot_json, html FROM issued_scores WHERE number = ?',
                        (number,)).fetchone()
    if stored is None:
        return None
    document, html = stored
    payload = json.loads(document)
    payload['voices'] = tuple(Voice(**voice) for voice in payload['voices'])
    payload['rows'] = tuple(RehearsalRow(**row) for row in payload['rows'])
    return StoredScore(number, PrintSnapshot(**payload), html)
