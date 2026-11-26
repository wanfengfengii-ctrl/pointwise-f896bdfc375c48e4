import json
from pathlib import Path
from sqlite3 import Connection

from score.phrases import register_occurrence
from score.pieces import create_piece
from score.voices import add_voice


DEFAULT_SAMPLE = Path(__file__).resolve().parent.parent / 'samples' / 'song.json'


def install_sample_schema(db: Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS sample_batches (
            batch TEXT PRIMARY KEY,
            piece_id INTEGER NOT NULL REFERENCES pieces(id)
        )
    ''')


def initialize_samples(db: Connection, path: Path = DEFAULT_SAMPLE) -> int:
    sample = json.loads(path.read_text(encoding='utf-8'))
    batch = sample['batch']
    existing = db.execute('SELECT piece_id FROM sample_batches WHERE batch = ?', (batch,)).fetchone()
    if existing is not None:
        return existing[0]
    piece = create_piece(db, sample['title'])
    for entry in sample['voices']:
        voice = add_voice(db, piece.id, entry['name'])
        for phrase in entry['phrases']:
            register_occurrence(db, piece.id, voice.id, phrase['lyrics'], phrase['beats'])
    db.execute('INSERT INTO sample_batches (batch, piece_id) VALUES (?, ?)', (batch, piece.id))
    return piece.id
