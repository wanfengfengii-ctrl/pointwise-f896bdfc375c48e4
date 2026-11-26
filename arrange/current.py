from dataclasses import dataclass, replace
from sqlite3 import Connection

from arrange.beats import arrangement_length
from arrange.placement import Placement, build_recorded_placements, load_slot_overrides
from score.pieces import Piece, get_piece
from score.voices import Voice, list_voices


@dataclass(frozen=True)
class CurrentArrangement:
    piece: Piece
    voices: tuple[Voice, ...]
    placements: tuple[Placement, ...]
    total_beats: int

    def find_occurrence(self, occurrence_id: int) -> Placement | None:
        return next((slot for slot in self.placements if slot.occurrence.id == occurrence_id), None)

    def find_slot(self, voice_id: int, start_beat: int) -> Placement | None:
        return next((slot for slot in self.placements
                     if slot.voice_id == voice_id and slot.span.start == start_beat), None)


def read_current_arrangement(db: Connection, piece_id: int) -> CurrentArrangement:
    piece = get_piece(db, piece_id)
    voices = list_voices(db, piece_id)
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
