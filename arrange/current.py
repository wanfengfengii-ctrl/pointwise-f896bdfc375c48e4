from dataclasses import dataclass, replace
from sqlite3 import Connection

from arrange.beats import BeatSpan, arrangement_length
from arrange.placement import (Placement, build_recorded_placements, load_common_stop,
                               load_occurrence_positions, load_slot_overrides)
from score.phrases import list_piece_occurrences
from score.pieces import Piece, get_piece
from score.voices import Voice, list_voices


@dataclass(frozen=True)
class CurrentArrangement:
    piece: Piece
    voices: tuple[Voice, ...]
    placements: tuple[Placement, ...]
    total_beats: int
    # Exclusive upper bound shared by every voice. None means the piece has
    # never adopted an unequal length exchange and keeps legacy rest rules.
    common_stop: int | None = None

    def find_occurrence(self, occurrence_id: int) -> Placement | None:
        return next((slot for slot in self.placements if slot.occurrence.id == occurrence_id), None)

    def find_slot(self, voice_id: int, start_beat: int) -> Placement | None:
        return next((slot for slot in self.placements
                     if slot.voice_id == voice_id and slot.span.start == start_beat), None)


def _read_positioned_arrangement(db: Connection, piece: Piece,
                                 voices: tuple[Voice, ...],
                                 common_stop: int) -> CurrentArrangement:
    stored = load_occurrence_positions(db, piece.id)
    occurrences = {item.id: item for item in list_piece_occurrences(db, piece.id)}
    placements = []
    for occurrence_id, (voice_id, start_beat) in stored.items():
        occurrence = occurrences[occurrence_id]
        placements.append(Placement(occurrence, voice_id,
                                   BeatSpan(start_beat, start_beat + occurrence.beat_length)))
    positions = {voice.id: voice.position for voice in voices}
    placements.sort(key=lambda slot: (slot.span.start, positions[slot.voice_id]))
    return CurrentArrangement(piece, voices, tuple(placements), common_stop - 1, common_stop)


def read_current_arrangement(db: Connection, piece_id: int) -> CurrentArrangement:
    piece = get_piece(db, piece_id)
    voices = list_voices(db, piece_id)
    common_stop = load_common_stop(db, piece_id)
    if common_stop is not None:
        return _read_positioned_arrangement(db, piece, voices, common_stop)
    recorded = build_recorded_placements(db, voices)
    originals = {slot.occurrence.id: slot.occurrence for slot in recorded}
    overrides = load_slot_overrides(db, piece_id)
    positions = {voice.id: voice.position for voice in voices}
    placements = []
    for slot in recorded:
        replacement = overrides.get((slot.voice_id, slot.span.start))
        placements.append(slot if replacement is None else replace(slot, occurrence=originals[replacement]))
    placements.sort(key=lambda slot: (slot.span.start, positions[slot.voice_id]))
    return CurrentArrangement(piece, voices, tuple(placements),
                              arrangement_length(slot.span for slot in placements))
