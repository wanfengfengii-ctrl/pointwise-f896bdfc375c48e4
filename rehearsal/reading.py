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


def _rest_rows(arrangement: CurrentArrangement,
               occupied_voices: set[int]) -> list[RehearsalRow]:
    if arrangement.common_stop is None:
        # Legacy behaviour: only voices without any phrase get one long rest.
        rows = []
        for voice in arrangement.voices:
            if voice.id not in occupied_voices:
                if arrangement.total_beats:
                    rows.append(RehearsalRow(voice.id, 1, arrangement.total_beats + 1))
                else:
                    rows.append(RehearsalRow(voice.id, None, None))
        return rows
    by_voice: dict[int, list] = {}
    for slot in arrangement.placements:
        by_voice.setdefault(slot.voice_id, []).append(slot.span)
    rows = []
    for voice in arrangement.voices:
        cursor = 1
        for span in sorted(by_voice.get(voice.id, ()), key=lambda item: item.start):
            if span.start > cursor:
                rows.append(RehearsalRow(voice.id, cursor, span.start))
            if span.stop > cursor:
                cursor = span.stop
        if cursor < arrangement.common_stop:
            rows.append(RehearsalRow(voice.id, cursor, arrangement.common_stop))
    return rows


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
    rows.extend(_rest_rows(arrangement, occupied))
    positions = {voice.id: voice.position for voice in arrangement.voices}
    rows.sort(key=lambda row: (row.start if row.start is not None else 1,
                               positions[row.voice_id]))
    return RehearsalScore(arrangement.piece, arrangement.voices, tuple(rows))
