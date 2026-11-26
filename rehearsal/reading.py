from dataclasses import dataclass
from sqlite3 import Connection

from arrange.current import CurrentArrangement
from rehearsal.marks import list_active_marks
from rehearsal.pronunciation import PronunciationTarget
from score.pieces import Piece
from score.voices import Voice


@dataclass(frozen=True)
class RehearsalRow:
    voice_id: int
    start: int | None
    stop: int | None
    occurrence_id: int | None = None
    original_voice_id: int | None = None
    recorded_order: int | None = None
    lyrics: str | None = None
    pronunciation: str | None = None
    breath: str | None = None


@dataclass(frozen=True)
class RehearsalScore:
    piece: Piece
    voices: tuple[Voice, ...]
    rows: tuple[RehearsalRow, ...]

    def rows_for_voice(self, voice_id: int | None) -> tuple[RehearsalRow, ...]:
        if voice_id is None:
            return self.rows
        return tuple(row for row in self.rows if row.voice_id == voice_id)


def build_rehearsal_score(db: Connection, arrangement: CurrentArrangement) -> RehearsalScore:
    pronunciation = {}
    breaths = {}
    for mark in list_active_marks(db, arrangement.piece.id):
        if isinstance(mark.target, PronunciationTarget):
            pronunciation[mark.target.occurrence_id] = mark.content
        else:
            breaths[mark.target.voice_id, mark.target.start_beat] = mark.content
    rows = []
    occupied = set()
    for slot in arrangement.placements:
        occurrence = slot.occurrence
        occupied.add(slot.voice_id)
        rows.append(RehearsalRow(
            slot.voice_id, slot.span.start, slot.span.stop, occurrence.id,
            occurrence.original_voice_id, occurrence.recorded_order, occurrence.lyrics,
            pronunciation.get(occurrence.id), breaths.get((slot.voice_id, slot.span.start)),
        ))
    for voice in arrangement.voices:
        if voice.id not in occupied:
            if arrangement.total_beats:
                rows.append(RehearsalRow(voice.id, 1, arrangement.total_beats + 1))
            else:
                rows.append(RehearsalRow(voice.id, None, None))
    positions = {voice.id: voice.position for voice in arrangement.voices}
    rows.sort(key=lambda row: (row.start or 1, positions[row.voice_id]))
    return RehearsalScore(arrangement.piece, arrangement.voices, tuple(rows))
