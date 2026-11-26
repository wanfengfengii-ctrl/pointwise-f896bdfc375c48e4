from dataclasses import dataclass, replace
from sqlite3 import Connection

from arrange.beats import BeatSpan
from arrange.current import CurrentArrangement, read_current_arrangement
from arrange.placement import (Placement, write_occurrence_positions, write_slot_overrides,
                               write_common_stop)
from arrange.revisions import (ExchangeRevision, get_revision, mark_revision_reverted,
                               record_exchange)
from score.phrases import get_occurrence


class ExchangeRejected(ValueError):
    pass


class LengthConflict(ExchangeRejected):
    """The page selection no longer matches the working score (HTTP 409)."""


@dataclass(frozen=True)
class LandingRef:
    occurrence_id: int
    voice_id: int
    start_beat: int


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
    if arrangement.common_stop is not None:
        # Adopted pieces read explicit occurrence positions, not slot overrides.
        write_occurrence_positions(db, piece_id, after)
    revision = record_exchange(db, piece_id, (left, right), after)
    return revision, read_current_arrangement(db, piece_id)


def _has_overlap(placements: list[Placement] | tuple[Placement, ...]) -> bool:
    by_voice: dict[int, list[Placement]] = {}
    for slot in placements:
        by_voice.setdefault(slot.voice_id, []).append(slot)
    for slots in by_voice.values():
        slots.sort(key=lambda slot: slot.span.start)
        for previous, current in zip(slots, slots[1:]):
            # Half-open intervals: touching end-to-start is allowed.
            if current.span.start < previous.span.stop:
                return True
    return False


def exchange_lengths(db: Connection, piece_id: int, left_ref: LandingRef,
                     right_ref: LandingRef) -> tuple[ExchangeRevision, CurrentArrangement]:
    if left_ref.occurrence_id == right_ref.occurrence_id:
        raise ExchangeRejected('请选择本乐章的两次不同唱句。')
    try:
        left_occurrence = get_occurrence(db, piece_id, left_ref.occurrence_id)
        right_occurrence = get_occurrence(db, piece_id, right_ref.occurrence_id)
        arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise ExchangeRejected('请选择本乐章的两次不同唱句。') from error
    left = arrangement.find_occurrence(left_occurrence.id)
    right = arrangement.find_occurrence(right_occurrence.id)
    if left is None or right is None:
        raise LengthConflict('当前校样已找不到所选唱句的落点，请按新校样重选。')
    if ((left.voice_id, left.span.start) != (left_ref.voice_id, left_ref.start_beat)
            or (right.voice_id, right.span.start) != (right_ref.voice_id, right_ref.start_beat)):
        raise LengthConflict('页面所见的声部或起拍已经变动，请按当前校样重选。')
    if left.voice_id == right.voice_id:
        raise ExchangeRejected('异长换句须选择不同声部的唱句。')
    if left.occurrence.beat_length == right.occurrence.beat_length:
        raise ExchangeRejected('等长唱句请使用普通交换。')

    if arrangement.common_stop is not None:
        boundary = arrangement.common_stop
    else:
        boundary = max(slot.span.stop for slot in arrangement.placements)

    # Each phrase keeps its own length and lands on the other endpoint's
    # voice and original start beat.
    moved_left = Placement(
        left.occurrence, right.voice_id,
        BeatSpan(right.span.start, right.span.start + left.occurrence.beat_length))
    moved_right = Placement(
        right.occurrence, left.voice_id,
        BeatSpan(left.span.start, left.span.start + right.occurrence.beat_length))
    if moved_left.span.stop > boundary or moved_right.span.stop > boundary:
        raise LengthConflict('换入唱句会超出共同结束拍，请按当前校样重选。')

    kept = tuple(slot for slot in arrangement.placements
                 if slot.occurrence.id not in (left.occurrence.id, right.occurrence.id))
    candidate = [*kept, moved_left, moved_right]
    if _has_overlap(candidate):
        raise LengthConflict('换入唱句会压住该声部的其他唱句，请按当前校样重选。')

    # Validation is complete; only now adopt the explicit position layout.
    write_occurrence_positions(db, piece_id, candidate)
    write_common_stop(db, piece_id, boundary)
    revision = record_exchange(db, piece_id, (left, right), (moved_left, moved_right),
                               kind='length')
    return revision, read_current_arrangement(db, piece_id)


def can_undo(arrangement: CurrentArrangement, revision: ExchangeRevision) -> bool:
    if revision.reverted or revision.piece_id != arrangement.piece.id:
        return False
    for endpoint in revision.after:
        slot = arrangement.find_occurrence(endpoint.occurrence_id)
        if slot is None or (slot.voice_id, slot.span.start) != (endpoint.voice_id, endpoint.start_beat):
            return False
    return True


def _undo_length(db: Connection, piece_id: int, revision: ExchangeRevision,
                 arrangement: CurrentArrangement) -> CurrentArrangement:
    if revision.reverted:
        raise LengthConflict('该异长换位已撤销。')
    if not can_undo(arrangement, revision):
        raise LengthConflict('异长换位的落点已经变动，不能撤销。')
    restored = []
    for endpoint in revision.before:
        occurrence = get_occurrence(db, piece_id, endpoint.occurrence_id)
        restored.append(Placement(
            occurrence, endpoint.voice_id,
            BeatSpan(endpoint.start_beat, endpoint.start_beat + occurrence.beat_length)))
    moved_ids = {endpoint.occurrence_id for endpoint in revision.after}
    kept = [slot for slot in arrangement.placements if slot.occurrence.id not in moved_ids]
    if _has_overlap([*kept, *restored]):
        raise LengthConflict('原区间已被续录唱句或其他唱句占用，无法撤销该异长换位。')
    write_occurrence_positions(db, piece_id, restored)
    write_slot_overrides(db, piece_id, restored)
    mark_revision_reverted(db, piece_id, revision.id)
    return read_current_arrangement(db, piece_id)


def undo_exchange(db: Connection, piece_id: int, revision_id: int) -> CurrentArrangement:
    try:
        revision = get_revision(db, piece_id, revision_id)
        arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise ExchangeRejected(str(error)) from error
    if revision.kind == 'length':
        return _undo_length(db, piece_id, revision, arrangement)
    if not can_undo(arrangement, revision):
        raise ExchangeRejected('该换位已撤销或当前两端已经变动。')
    if arrangement.common_stop is not None:
        restored = []
        for endpoint in revision.before:
            occurrence = get_occurrence(db, piece_id, endpoint.occurrence_id)
            restored.append(Placement(
                occurrence, endpoint.voice_id,
                BeatSpan(endpoint.start_beat, endpoint.start_beat + occurrence.beat_length)))
        write_slot_overrides(db, piece_id, restored)
        write_occurrence_positions(db, piece_id, restored)
    else:
        restored = []
        for endpoint in revision.before:
            occurrence = arrangement.find_occurrence(endpoint.occurrence_id).occurrence
            slot = arrangement.find_slot(endpoint.voice_id, endpoint.start_beat)
            restored.append(replace(slot, occurrence=occurrence))
        write_slot_overrides(db, piece_id, restored)
    mark_revision_reverted(db, piece_id, revision_id)
    return read_current_arrangement(db, piece_id)
