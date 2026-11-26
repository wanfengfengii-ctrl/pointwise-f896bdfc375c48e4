from dataclasses import dataclass
from sqlite3 import Connection

from arrange.current import read_current_arrangement
from edition.printout import render_printout
from edition.readiness import IssueRejected, check_issue_scope
from edition.snapshot import PrintSnapshot, freeze_score, store_snapshot
from rehearsal.reading import build_rehearsal_score


@dataclass(frozen=True)
class IssuedScore:
    number: int
    snapshot: PrintSnapshot
    html: str


def issue_score(db: Connection, piece_id: int, voice_id: int | None = None) -> IssuedScore:
    try:
        arrangement = read_current_arrangement(db, piece_id)
    except LookupError as error:
        raise IssueRejected(str(error)) from error
    scope = check_issue_scope(arrangement, voice_id)
    score = build_rehearsal_score(db, arrangement)
    snapshot = freeze_score(score, scope)
    stored = store_snapshot(db, snapshot, render_printout)
    return IssuedScore(stored.number, snapshot, stored.html)
