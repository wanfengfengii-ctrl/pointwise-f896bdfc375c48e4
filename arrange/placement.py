from collections.abc import Iterable
from dataclasses import dataclass
from sqlite3 import Connection

from arrange.beats import BeatSpan, accumulate_spans
from score.phrases import Occurrence, list_recorded_occurrences
from score.voices import Voice


@dataclass(frozen=True)
class Placement:
    occurrence: Occurrence
    voice_id: int
    span: BeatSpan


def install_placement_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS slot_overrides (
            piece_id INTEGER NOT NULL,
            voice_id INTEGER NOT NULL,
            start_beat TEXT NOT NULL,
            occurrence_id INTEGER NOT NULL,
            PRIMARY KEY (piece_id, voice_id, start_beat),
            FOREIGN KEY (piece_id, voice_id) REFERENCES voices(piece_id, id),
            FOREIGN KEY (piece_id, occurrence_id) REFERENCES occurrences(piece_id, id)
        )
    ''')
    # Unequal length exchanges make sounding starts independent of recorded
    # accumulation, so adopted pieces keep an explicit position per occurrence.
    db.execute('''
        CREATE TABLE IF NOT EXISTS occurrence_positions (
            piece_id INTEGER NOT NULL,
            occurrence_id INTEGER NOT NULL,
            voice_id INTEGER NOT NULL,
            start_beat TEXT NOT NULL,
            PRIMARY KEY (piece_id, occurrence_id),
            FOREIGN KEY (piece_id, occurrence_id) REFERENCES occurrences(piece_id, id),
            FOREIGN KEY (piece_id, voice_id) REFERENCES voices(piece_id, id)
        )
    ''')
    # Presence of a row marks a piece as adopted by unequal length exchange.
    # common_stop is the exclusive upper bound shared by every voice.
    db.execute('''
        CREATE TABLE IF NOT EXISTS piece_layout (
            piece_id INTEGER PRIMARY KEY REFERENCES pieces(id),
            common_stop TEXT NOT NULL
        )
    ''')


def build_recorded_placements(db: Connection, voices: Iterable[Voice]) -> tuple[Placement, ...]:
    placements = []
    for voice in voices:
        occurrences = list_recorded_occurrences(db, voice.id)
        spans = accumulate_spans(occurrence.beat_length for occurrence in occurrences)
        for occurrence, span in zip(occurrences, spans, strict=True):
            placements.append(Placement(occurrence, voice.id, span))
    return tuple(placements)


def load_slot_overrides(db: Connection, piece_id: int) -> dict[tuple[int, int], int]:
    rows = db.execute('''
        SELECT voice_id, start_beat, occurrence_id FROM slot_overrides WHERE piece_id = ?
    ''', (piece_id,))
    return {(voice, int(beat)): occurrence for voice, beat, occurrence in rows}


def write_slot_overrides(db: Connection, piece_id: int, placements: Iterable[Placement]) -> None:
    # Cumulative starts can exceed the range of a single SQLite integer duration.
    db.executemany('''
        INSERT INTO slot_overrides (piece_id, voice_id, start_beat, occurrence_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (piece_id, voice_id, start_beat)
        DO UPDATE SET occurrence_id = excluded.occurrence_id
    ''', ((piece_id, slot.voice_id, str(slot.span.start), slot.occurrence.id)
          for slot in placements))


def load_common_stop(db: Connection, piece_id: int) -> int | None:
    row = db.execute('SELECT common_stop FROM piece_layout WHERE piece_id = ?',
                     (piece_id,)).fetchone()
    return None if row is None else int(row[0])


def write_common_stop(db: Connection, piece_id: int, common_stop: int) -> None:
    db.execute('''
        INSERT INTO piece_layout (piece_id, common_stop) VALUES (?, ?)
        ON CONFLICT (piece_id) DO UPDATE SET common_stop = excluded.common_stop
    ''', (piece_id, str(common_stop)))


def load_occurrence_positions(db: Connection,
                              piece_id: int) -> dict[int, tuple[int, int]]:
    rows = db.execute('''
        SELECT occurrence_id, voice_id, start_beat FROM occurrence_positions
        WHERE piece_id = ?
    ''', (piece_id,))
    return {occurrence_id: (voice_id, int(start_beat))
            for occurrence_id, voice_id, start_beat in rows}


def write_occurrence_positions(db: Connection, piece_id: int,
                               placements: Iterable[Placement]) -> None:
    db.executemany('''
        INSERT INTO occurrence_positions (piece_id, occurrence_id, voice_id, start_beat)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (piece_id, occurrence_id)
        DO UPDATE SET voice_id = excluded.voice_id, start_beat = excluded.start_beat
    ''', ((piece_id, slot.occurrence.id, slot.voice_id, str(slot.span.start))
          for slot in placements))
