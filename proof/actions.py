from collections.abc import Mapping
from dataclasses import dataclass
from sqlite3 import Connection

from arrange.current import CurrentArrangement
from arrange.exchange import (LengthConflict, ExchangeRejected, LandingRef,
                              exchange_lengths, exchange_occurrences, undo_exchange)
from proof.targets import (InvalidFormTarget, decode_mark_target, form_number,
                          parse_length_ref)
from rehearsal.marks import MarkRejected, accept_mark


@dataclass(frozen=True)
class ActionFeedback:
    ok: bool
    message: str
    identifier: int | None = None
    arrangement: CurrentArrangement | None = None
    error_status: int = 422


def submit_exchange(db: Connection, piece_id: int, fields: Mapping[str, str]) -> ActionFeedback:
    try:
        left = form_number(fields, 'left')
        right = form_number(fields, 'right')
        revision, arrangement = exchange_occurrences(db, piece_id, left, right)
    except (ExchangeRejected, InvalidFormTarget) as error:
        return ActionFeedback(False, str(error))
    return ActionFeedback(True, f'换位 {revision.id} 已生效。', revision.id, arrangement)


def submit_length_exchange(db: Connection, piece_id: int,
                           fields: Mapping[str, str]) -> ActionFeedback:
    try:
        left = parse_length_ref(fields.get('left', ''))
        right = parse_length_ref(fields.get('right', ''))
        revision, arrangement = exchange_lengths(
            db, piece_id,
            LandingRef(left.occurrence_id, left.voice_id, left.start_beat),
            LandingRef(right.occurrence_id, right.voice_id, right.start_beat))
    except LengthConflict as error:
        return ActionFeedback(False, str(error), error_status=409)
    except (ExchangeRejected, InvalidFormTarget, LookupError) as error:
        return ActionFeedback(False, str(error))
    return ActionFeedback(True, f'换位 {revision.id} 已生效。', revision.id, arrangement)


def submit_undo(db: Connection, piece_id: int, fields: Mapping[str, str]) -> ActionFeedback:
    try:
        revision_id = form_number(fields, 'revision')
        arrangement = undo_exchange(db, piece_id, revision_id)
    except LengthConflict as error:
        return ActionFeedback(False, str(error), error_status=409)
    except (ExchangeRejected, InvalidFormTarget) as error:
        return ActionFeedback(False, str(error))
    return ActionFeedback(True, f'换位 {revision_id} 已撤销。', revision_id, arrangement)


def submit_mark(db: Connection, fields: Mapping[str, str]) -> ActionFeedback:
    try:
        target = decode_mark_target(fields)
        mark = accept_mark(db, target, fields.get('content', ''))
    except (InvalidFormTarget, MarkRejected) as error:
        return ActionFeedback(False, str(error))
    return ActionFeedback(True, f'记号 {mark.id} 已登记。', mark.id)
