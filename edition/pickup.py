from sqlite3 import Connection

from edition.snapshot import StoredScore, load_snapshot


class ScoreNotFound(LookupError):
    pass


def install_pickup_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS pickups (
            id INTEGER PRIMARY KEY,
            number INTEGER NOT NULL REFERENCES issued_scores(number)
        )
    ''')


def pickup_score(db: Connection, number: int) -> StoredScore:
    stored = load_snapshot(db, number)
    if stored is None:
        raise ScoreNotFound('找不到这个已签谱号。')
    db.execute('INSERT INTO pickups (number) VALUES (?)', (number,))
    return stored
