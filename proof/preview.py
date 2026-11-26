from sqlite3 import Connection

from arrange.current import CurrentArrangement, read_current_arrangement
from arrange.exchange import can_undo
from arrange.revisions import list_active_revisions
from proof.actions import ActionFeedback
from proof.pages import render_proof_page
from rehearsal.reading import build_rehearsal_score


class ProofLookupError(LookupError):
    pass


def preview_score(db: Connection, piece_id: int, voice_id: int | None = None,
                  feedback: ActionFeedback | None = None,
                  arrangement: CurrentArrangement | None = None) -> str:
    try:
        if arrangement is None:
            arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise ProofLookupError(str(error)) from error
    if voice_id is not None and all(voice.id != voice_id for voice in arrangement.voices):
        raise ProofLookupError('这个乐章没有所选声部。')
    score = build_rehearsal_score(db, arrangement)
    revisions = tuple(revision for revision in list_active_revisions(db, piece_id)
                      if can_undo(arrangement, revision))
    return render_proof_page(score, voice_id, revisions, feedback)
