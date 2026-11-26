from dataclasses import dataclass
from sqlite3 import Connection

from arrange.current import read_current_arrangement


@dataclass(frozen=True)
class BreathTarget:
    piece_id: int
    voice_id: int
    start_beat: int


def resolve_breath_target(db: Connection, piece_id: int, voice_id: int,
                          start_beat: int) -> BreathTarget:
    arrangement = read_current_arrangement(db, piece_id)
    slot = arrangement.find_slot(voice_id, start_beat)
    if slot is None:
        raise LookupError('这个声部拍位没有可标换气的唱句起拍。')
    return BreathTarget(piece_id, slot.voice_id, slot.span.start)
