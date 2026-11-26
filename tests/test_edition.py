import json
import sqlite3
from contextlib import closing

from tests.http_fixture import Row, WebCase


class EditionTests(WebCase):
    def test_updated_marks_and_old_copy(self):
        song = self.chorus()
        form = self.proof(song.piece).forms[f'pronunciation-{song.x}']
        self.status(self.submit(form, content='原发音 <轻>'), 200)
        original = self.proof(song.piece).rows
        first = self.issue(song.piece)
        self.assertEqual(first.document().rows, original)
        self.assertIn(b'&lt;', first.body)
        self.status(self.submit(form, content='新发音'), 200)
        updated = self.proof(song.piece).rows
        second = self.issue(song.piece)
        self.assertEqual(second.document().rows, updated)
        self.assertNotEqual(first.number('X-Score-Number'), second.number('X-Score-Number'))
        self.assertEqual(next(row.pronunciation for row in updated if row.occurrence == song.x), '新发音')
        self.assertEqual(self.status(self.pickup(first.number('X-Score-Number')), 200).body, first.body)
        self.assertEqual(self.status(self.pickup(second.number('X-Score-Number')), 200).body, second.body)
        self.assertEqual(self.fetch('SELECT content, active FROM marks ORDER BY id'),
                         [('原发音 <轻>', 0), ('新发音', 1)])

    def test_scoped_editions_after_exchange(self):
        song = self.chorus()
        self.exchange(song.piece, song.x, song.y)
        for occurrence, text in ((song.x, '乙版发音'), (song.y, '甲版发音')):
            form = self.proof(song.piece).forms[f'pronunciation-{occurrence}']
            self.status(self.submit(form, content=text), 200)
        current = self.proof(song.piece, song.a).rows
        only_a = self.issue(song.piece, song.a)
        self.assertEqual(only_a.document().rows, current)
        self.assertEqual([(row.voice, row.occurrence, row.pronunciation) for row in current],
                         [(song.a, song.lead_a, ''), (song.a, song.y, '甲版发音')])
        self.assertNotIn('乙版发音'.encode(), only_a.body)
        self.assertEqual(self.status(self.pickup(only_a.number('X-Score-Number')), 200).body, only_a.body)
        rest = self.issue(song.piece, song.c)
        self.assertEqual(rest.document().rows, [Row(song.c, 1, 4, None, None, None, '休止', '', '')])
        for reply, voice in [(only_a, song.a), (rest, song.c)]:
            stored, = self.fetch('SELECT snapshot_json FROM issued_scores WHERE number = ?',
                                 (reply.number('X-Score-Number'),))
            snapshot = json.loads(stored[0])
            self.assertEqual(snapshot['voice_id'], voice)
            self.assertEqual({row['voice_id'] for row in snapshot['rows']}, {voice})

    def test_rest_only_and_unknown_scope_cannot_issue(self):
        song = self.chorus()
        self.issue(song.piece)
        empty = self.create_piece('未录入')
        voice = self.add_voice(empty, '甲')
        rest = self.proof(empty, voice)
        self.assertEqual(rest.rows, [Row(voice, None, None, None, None, None, '休止', '', '')])
        self.reject(self.submit(rest.forms['issue']))
        self.reject(self.submit(self.proof(empty).forms['issue']))
        self.reject(self.request('/issue', self.proof(song.piece).forms['issue'].fields | {'scope': voice}))
        self.assertEqual(self.fetch('SELECT number FROM issued_scores'), [(1,)])

    def test_unknown_pickup_leaves_no_record(self):
        song = self.chorus()
        signed = self.issue(song.piece)
        number = signed.number('X-Score-Number')
        self.status(self.pickup(number), 200)
        self.reject(self.pickup(number + 50), 404)
        self.assertEqual(self.fetch('SELECT number FROM pickups ORDER BY id'), [(number,)])

    def test_failed_storage_keeps_issued_scores(self):
        song = self.chorus()
        first = self.issue(song.piece)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('''
                CREATE TRIGGER reject_issue BEFORE INSERT ON issued_scores
                BEGIN SELECT RAISE(ABORT, 'issued score storage unavailable'); END
            ''')
        self.reject(self.submit(self.proof(song.piece).forms['issue']), 500)
        self.assertEqual(self.fetch('SELECT number FROM issued_scores'), [(first.number('X-Score-Number'),)])
        self.assertEqual(self.status(self.pickup(first.number('X-Score-Number')), 200).body, first.body)
