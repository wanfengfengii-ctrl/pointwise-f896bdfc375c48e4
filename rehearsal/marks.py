from dataclasses import dataclass
from sqlite3 import Connection

from rehearsal.breaths import BreathTarget, resolve_breath_target
from rehearsal.pronunciation import PronunciationTarget, resolve_pronunciation_target


class MarkRejected(ValueError):
    pass


@dataclass(frozen=True)
class Mark:
    id: int
    target: PronunciationTarget | BreathTarget
    content: str


def install_mark_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS marks (
            id INTEGER PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id),
            kind TEXT NOT NULL,
            occurrence_id INTEGER,
            voice_id INTEGER,
            start_beat TEXT,
            content TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            CHECK ((kind = 'pronunciation' AND occurrence_id IS NOT NULL
                    AND voice_id IS NULL AND start_beat IS NULL)
                OR (kind = 'breath' AND occurrence_id IS NULL
                    AND voice_id IS NOT NULL AND start_beat IS NOT NULL)),
            FOREIGN KEY (piece_id, occurrence_id) REFERENCES occurrences(piece_id, id),
            FOREIGN KEY (piece_id, voice_id) REFERENCES voices(piece_id, id)
        )
    ''')
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS current_pronunciation
        ON marks (piece_id, occurrence_id) WHERE active = 1 AND kind = 'pronunciation'
    ''')
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS current_breath
        ON marks (piece_id, voice_id, start_beat) WHERE active = 1 AND kind = 'breath'
    ''')


def accept_mark(db: Connection, target: PronunciationTarget | BreathTarget, content: str) -> Mark:
    if not isinstance(content, str) or not content.strip() or '\x00' in content:
        raise MarkRejected('记号内容须为有效的非空文本。')
    try:
        if isinstance(target, PronunciationTarget):
            target = resolve_pronunciation_target(db, target.piece_id, target.occurrence_id)
            attributes = ('pronunciation', target.occurrence_id, None, None)
        elif isinstance(target, BreathTarget):
            target = resolve_breath_target(db, target.piece_id, target.voice_id, target.start_beat)
            attributes = ('breath', None, target.voice_id, str(target.start_beat))
        else:
            raise MarkRejected('记号的办理目标无效。')
    except LookupError as error:
        raise MarkRejected(str(error)) from error
    identity = (target.piece_id, *attributes)
    db.execute('''
        UPDATE marks SET active = 0
        WHERE piece_id = ? AND kind = ? AND occurrence_id IS ? AND voice_id IS ?
          AND start_beat IS ? AND active = 1
    ''', identity)
    cursor = db.execute('''
        INSERT INTO marks (piece_id, kind, occurrence_id, voice_id, start_beat, content)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (*identity, content))
    return Mark(cursor.lastrowid, target, content)


def list_active_marks(db: Connection, piece_id: int) -> tuple[Mark, ...]:
    rows = db.execute('''
        SELECT id, kind, occurrence_id, voice_id, start_beat, content FROM marks
        WHERE piece_id = ? AND active = 1 ORDER BY id
    ''', (piece_id,))
    marks = []
    for mark_id, kind, occurrence_id, voice_id, start, content in rows:
        if kind == 'pronunciation':
            target = PronunciationTarget(piece_id, occurrence_id)
        else:
            target = BreathTarget(piece_id, voice_id, int(start))
        marks.append(Mark(mark_id, target, content))
    return tuple(marks)
