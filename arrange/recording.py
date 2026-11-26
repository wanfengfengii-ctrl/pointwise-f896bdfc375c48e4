from sqlite3 import Connection

from arrange.beats import BeatSpan
from arrange.current import read_current_arrangement
from arrange.placement import Placement, write_common_stop, write_occurrence_positions
from score.phrases import Occurrence, register_occurrence


def register_next_phrase(db: Connection, piece_id: int, voice_id: int,
                          lyrics: str, beat_length: int) -> Occurrence:
    arrangement = read_current_arrangement(db, piece_id)
    voice_stops = [slot.span.stop for slot in arrangement.placements
                   if slot.voice_id == voice_id]
    # Empty voices start at beat 1; otherwise continue after the last actual
    # arranged phrase. On legacy pieces this equals recorded accumulation.
    start_beat = max(voice_stops, default=1)
    occurrence = register_occurrence(db, piece_id, voice_id, lyrics, beat_length)
    if arrangement.common_stop is not None:
        stop_beat = start_beat + beat_length
        placement = Placement(occurrence, voice_id, BeatSpan(start_beat, stop_beat))
        write_occurrence_positions(db, piece_id, [placement])
        write_common_stop(db, piece_id, max(arrangement.common_stop, stop_beat))
    return occurrence
