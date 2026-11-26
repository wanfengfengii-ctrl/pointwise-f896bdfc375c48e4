from dataclasses import replace
from sqlite3 import Connection

from arrange.current import CurrentArrangement, read_current_arrangement
from arrange.placement import write_slot_overrides
from arrange.revisions import ExchangeRevision, get_revision, mark_revision_reverted, record_exchange


class ExchangeRejected(ValueError):
    pass


def exchange_occurrences(db: Connection, piece_id: int, left_id: int,
                         right_id: int) -> tuple[ExchangeRevision, CurrentArrangement]:
    try:
        arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise ExchangeRejected(str(error)) from error
    left = arrangement.find_occurrence(left_id)
    right = arrangement.find_occurrence(right_id)
    if left is None or right is None or left_id == right_id:
        raise ExchangeRejected('请选择本乐章的两次不同唱句。')
    if left.occurrence.beat_length != right.occurrence.beat_length:
        raise ExchangeRejected('只有等长唱句可以换位。')
    after = (replace(left, occurrence=right.occurrence), replace(right, occurrence=left.occurrence))
    write_slot_overrides(db, piece_id, after)
    revision = record_exchange(db, piece_id, (left, right), after)
    return revision, read_current_arrangement(db, piece_id)


def can_undo(arrangement: CurrentArrangement, revision: ExchangeRevision) -> bool:
    if revision.reverted or revision.piece_id != arrangement.piece.id:
        return False
    for endpoint in revision.after:
        slot = arrangement.find_occurrence(endpoint.occurrence_id)
        if slot is None or (slot.voice_id, slot.span.start) != (endpoint.voice_id, endpoint.start_beat):
            return False
    return True


def undo_exchange(db: Connection, piece_id: int, revision_id: int) -> CurrentArrangement:
    try:
        revision = get_revision(db, piece_id, revision_id)
        arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise ExchangeRejected(str(error)) from error
    if not can_undo(arrangement, revision):
        raise ExchangeRejected('该换位已撤销或当前两端已经变动。')
    restored = []
    for endpoint in revision.before:
        occurrence = arrangement.find_occurrence(endpoint.occurrence_id).occurrence
        slot = arrangement.find_slot(endpoint.voice_id, endpoint.start_beat)
        restored.append(replace(slot, occurrence=occurrence))
    write_slot_overrides(db, piece_id, restored)
    mark_revision_reverted(db, piece_id, revision_id)
    return read_current_arrangement(db, piece_id)
