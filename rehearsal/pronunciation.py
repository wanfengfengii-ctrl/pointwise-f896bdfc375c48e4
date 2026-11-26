from dataclasses import dataclass
from sqlite3 import Connection

from score.phrases import get_occurrence


@dataclass(frozen=True)
class PronunciationTarget:
    piece_id: int
    occurrence_id: int


def resolve_pronunciation_target(db: Connection, piece_id: int,
                                 occurrence_id: int) -> PronunciationTarget:
    occurrence = get_occurrence(db, piece_id, occurrence_id)
    return PronunciationTarget(occurrence.piece_id, occurrence.id)
